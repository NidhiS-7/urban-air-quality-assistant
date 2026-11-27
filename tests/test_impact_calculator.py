"""Unit tests for deterministic indoor air quality & emissions impact calculations."""

from __future__ import annotations

from app.models.schemas import HouseholdProfile
from app.services.impact_calculator import (
    build_action_options,
    calculate_impact,
    estimate_baseline_indoor_pm25,
)


def test_baseline_indoor_higher_for_drafty_biomass_than_sealed_hepa() -> None:
    high_exposure_profile = HouseholdProfile(
        home_seal_quality="drafty",
        cooking_mode="biomass_kerosene",
        heating_mode="wood_coal",
        purifier_status="none",
        uses_incense_or_candles=True,
    )
    protected_profile = HouseholdProfile(
        home_seal_quality="well_sealed",
        cooking_mode="electric_induction",
        heating_mode="electric_heat",
        purifier_status="hepa_multi",
        uses_incense_or_candles=False,
    )

    high_val = estimate_baseline_indoor_pm25(high_exposure_profile, outdoor_pm2_5=150.0)
    low_val = estimate_baseline_indoor_pm25(protected_profile, outdoor_pm2_5=150.0)
    assert high_val > 220.0
    assert low_val < 35.0
    assert high_val > low_val


def test_action_options_tailored_to_budget_and_commute() -> None:
    diy_car = HouseholdProfile(
        purifier_status="none",
        budget_tier="low_budget",
        commute_mode="car_fuel",
        daily_commute_km=20.0,
    )
    diy_opts = {opt.id: opt for opt in build_action_options(diy_car, outdoor_pm2_5=120.0)}
    assert "Corsi-Rosenthal" in diy_opts["filtration_upgrade"].label
    assert "low_emission_commute" in diy_opts
    assert diy_opts["low_emission_commute"].weekly_co2e_saved_kg > 5.0

    zero_wfh = HouseholdProfile(
        purifier_status="none",
        budget_tier="zero_cost",
        commute_mode="work_from_home",
        daily_commute_km=0.0,
    )
    zero_opts = {opt.id: opt for opt in build_action_options(zero_wfh, outdoor_pm2_5=120.0)}
    assert "filtration_upgrade" in zero_opts
    assert "community_anti_idling" in zero_opts


def test_calculate_impact_zero_vs_all_selected_and_community_scaling() -> None:
    profile = HouseholdProfile(
        household_size=5,
        commute_mode="car_fuel",
        daily_commute_km=20.0,
        cooking_mode="gas_unvented",
        purifier_status="none",
        budget_tier="low_budget",
    )
    options = build_action_options(profile, outdoor_pm2_5=140.0)

    none_sim = calculate_impact(
        profile=profile,
        outdoor_pm2_5=140.0,
        options=options,
        selected_ids=[],
        community_households=100,
    )
    assert none_sim.projected_indoor_pm2_5 == none_sim.baseline_indoor_pm2_5
    assert none_sim.indoor_pm2_5_reduction_pct == 0.0
    assert none_sim.daily_inhaled_pm25_avoided_ug_family == 0.0
    assert none_sim.weekly_co2e_saved_kg == 0.0

    all_sim = calculate_impact(
        profile=profile,
        outdoor_pm2_5=140.0,
        options=options,
        selected_ids=[opt.id for opt in options],
        community_households=250,
    )
    assert all_sim.projected_indoor_pm2_5 < all_sim.baseline_indoor_pm2_5
    assert all_sim.projected_indoor_pm2_5 >= 3.0
    assert all_sim.indoor_pm2_5_reduction_pct > 50.0
    assert all_sim.daily_inhaled_pm25_avoided_ug_family > 100.0
    assert all_sim.community_co2e_saved_kg_week == round(all_sim.weekly_co2e_saved_kg * 250, 1)
