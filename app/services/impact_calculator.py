"""Deterministic indoor air quality & emissions impact calculation engine."""

from __future__ import annotations

from app.models.schemas import (
    ActionOption,
    ChoiceImpactBreakdown,
    HouseholdProfile,
    ImpactSimulationResponse,
)

# Outdoor-to-indoor particulate infiltration fractions by envelope tightness.
INFILTRATION_FACTORS: dict[str, float] = {
    "drafty": 0.78,
    "average": 0.62,
    "well_sealed": 0.45,
}

# Average indoor PM2.5 contribution (ug/m3) from everyday home combustion sources.
COOKING_SOURCE_UGM3: dict[str, float] = {
    "biomass_kerosene": 65.0,
    "gas_unvented": 22.0,
    "gas_hood": 9.0,
    "electric_induction": 2.0,
}

HEATING_SOURCE_UGM3: dict[str, float] = {
    "wood_coal": 45.0,
    "gas_heater": 14.0,
    "electric_heat": 1.0,
    "no_heating": 0.0,
}

PURIFIER_BASELINE_FACTORS: dict[str, float] = {
    "none": 1.0,
    "diy_corsirosenthal": 0.55,
    "hepa_single": 0.48,
    "hepa_multi": 0.32,
}

# Mean indoor inhalation volume per person per day (~16h indoors at rest/light activity).
INDOOR_INHALED_M3_PER_PERSON_DAY = 9.5


def estimate_baseline_indoor_pm25(profile: HouseholdProfile, outdoor_pm2_5: float) -> float:
    """Estimate current indoor PM2.5 (ug/m3) from infiltration, indoor combustion, and filtration."""
    infiltration = INFILTRATION_FACTORS[profile.home_seal_quality]
    cooking = COOKING_SOURCE_UGM3[profile.cooking_mode]
    heating = HEATING_SOURCE_UGM3[profile.heating_mode]
    incense = 18.0 if profile.uses_incense_or_candles else 0.0
    purifier_factor = PURIFIER_BASELINE_FACTORS[profile.purifier_status]

    raw_indoor = (max(0.0, outdoor_pm2_5) * infiltration + cooking + heating + incense) * purifier_factor
    return max(3.0, round(raw_indoor, 1))


def build_action_options(profile: HouseholdProfile, outdoor_pm2_5: float) -> list[ActionOption]:
    """Generate personalized, toggleable actions tailored to home, commute, and budget."""
    options: list[ActionOption] = []

    seal_factor = 0.28 if profile.home_seal_quality == "drafty" else (
        0.18 if profile.home_seal_quality == "average" else 0.08
    )
    options.append(
        ActionOption(
            id="seal_drafts",
            label="Seal window & door gaps during smog peaks",
            category="indoor",
            indoor_pm25_reduction_factor=seal_factor,
            weekly_co2e_saved_kg=1.4,
            weekly_pm25_avoided_g=0.0,
            explanation=(
                "Weatherstripping or rolled damp door-sweeps block cold smoggy air from seeping indoors, "
                "reducing indoor PM2.5 infiltration and lowering winter heating waste."
            ),
            enabled_by_default=True,
        )
    )

    options.append(
        ActionOption(
            id="timed_ventilation",
            label="Ventilate only in the lowest-PM2.5 afternoon window",
            category="routine",
            indoor_pm25_reduction_factor=0.16 if outdoor_pm2_5 >= 35.0 else 0.08,
            weekly_co2e_saved_kg=0.0,
            weekly_pm25_avoided_g=0.0,
            explanation=(
                "Timing a 15-minute cross-breeze for the mid-afternoon solar mixing dip prevents trapping "
                "morning or evening thermal-inversion spikes inside living spaces."
            ),
            enabled_by_default=True,
        )
    )

    if profile.purifier_status == "none":
        if profile.budget_tier == "zero_cost":
            options.append(
                ActionOption(
                    id="filtration_upgrade",
                    label="Create a single closed 'Clean-Air Room' + damp-cloth dust trapping",
                    category="indoor",
                    indoor_pm25_reduction_factor=0.22,
                    weekly_co2e_saved_kg=0.0,
                    weekly_pm25_avoided_g=0.0,
                    explanation=(
                        "Consolidating sensitive family members into one low-leakage room with wet mopping "
                        "cuts dust resuspension without spending money on hardware."
                    ),
                    enabled_by_default=True,
                )
            )
        elif profile.budget_tier == "low_budget":
            options.append(
                ActionOption(
                    id="filtration_upgrade",
                    label="Build a DIY Corsi-Rosenthal box-fan MERV-13 filter (~$35)",
                    category="indoor",
                    indoor_pm25_reduction_factor=0.45,
                    weekly_co2e_saved_kg=0.0,
                    weekly_pm25_avoided_g=0.0,
                    explanation=(
                        "Taping a MERV-13 furnace filter to a 20-inch box fan delivers Clean Air Delivery Rate "
                        "comparable to commercial HEPA units at a fraction of the price."
                    ),
                    enabled_by_default=True,
                )
            )
        else:
            options.append(
                ActionOption(
                    id="filtration_upgrade",
                    label="Run true-HEPA H13 purifiers continuously in bedrooms",
                    category="indoor",
                    indoor_pm25_reduction_factor=0.55,
                    weekly_co2e_saved_kg=0.0,
                    weekly_pm25_avoided_g=0.0,
                    explanation=(
                        "True H13 HEPA filtration captures 99.95% of 0.3-micron particulates during 8-hour sleep "
                        "periods when respiratory recovery is most critical."
                    ),
                    enabled_by_default=True,
                )
            )
    else:
        options.append(
            ActionOption(
                id="filtration_upgrade",
                label="Keep existing purifier on continuous medium & replace pre-filter",
                category="indoor",
                indoor_pm25_reduction_factor=0.24,
                weekly_co2e_saved_kg=0.0,
                weekly_pm25_avoided_g=0.0,
                explanation=(
                    "Continuous medium fan speeds maintain steady CADR turnover and prevent nighttime PM2.5 rebound."
                ),
                enabled_by_default=True,
            )
        )

    cook_factor = 0.26 if profile.cooking_mode in {"biomass_kerosene", "gas_unvented"} else 0.10
    cook_co2 = 6.2 if profile.cooking_mode == "biomass_kerosene" else (
        2.4 if profile.cooking_mode == "gas_unvented" else 0.6
    )
    cook_pm = 14.0 if profile.cooking_mode == "biomass_kerosene" else (
        2.1 if profile.cooking_mode == "gas_unvented" else 0.5
    )
    options.append(
        ActionOption(
            id="clean_cooking_wet_mop",
            label="Lid-on/electric kettle cooking + wet mop instead of dry sweeping",
            category="indoor",
            indoor_pm25_reduction_factor=cook_factor,
            weekly_co2e_saved_kg=cook_co2,
            weekly_pm25_avoided_g=cook_pm,
            explanation=(
                "Using electric kettles/induction, covering pots, and wet mopping cuts cooking PM2.5/NO2 bursts "
                "and stops settled soot from kicking back into breathing zones."
            ),
            enabled_by_default=True,
        )
    )

    if profile.uses_incense_or_candles or profile.heating_mode == "wood_coal":
        is_solid_heat = profile.heating_mode == "wood_coal"
        options.append(
            ActionOption(
                id="no_indoor_smoke",
                label="Pause indoor wood/coal burning, candles & incense on smog days",
                category="sustainable",
                indoor_pm25_reduction_factor=0.32 if is_solid_heat else 0.20,
                weekly_co2e_saved_kg=14.5 if is_solid_heat else 0.9,
                weekly_pm25_avoided_g=28.0 if is_solid_heat else 3.8,
                explanation=(
                    "Indoor combustion releases ultrafine PM2.5 directly into stagnant winter rooms, often "
                    "pushing indoor pollution higher than street-side air."
                ),
                enabled_by_default=True,
            )
        )

    if profile.commute_mode in {"car_fuel", "two_wheeler"} and profile.daily_commute_km > 0:
        km_week = profile.daily_commute_km * 5.0 * 0.6  # Shifting 3 of 5 commute days
        co2_per_km = 0.192 if profile.commute_mode == "car_fuel" else 0.088
        pm_g_per_km = 0.032 if profile.commute_mode == "car_fuel" else 0.022
        options.append(
            ActionOption(
                id="low_emission_commute",
                label="Shift 3 commute days/week to metro, bus, or carpool + zero idling",
                category="sustainable",
                indoor_pm25_reduction_factor=0.04,
                weekly_co2e_saved_kg=round(km_week * co2_per_km, 1),
                weekly_pm25_avoided_g=round(km_week * pm_g_per_km, 2),
                explanation=(
                    f"Replacing 60% of solo {profile.daily_commute_km:.0f} km/day fuel trips removes tailpipe "
                    "NOx and PM2.5 directly inside your neighborhood's stagnant winter inversion layer."
                ),
                enabled_by_default=True,
            )
        )
    else:
        options.append(
            ActionOption(
                id="community_anti_idling",
                label="Join school/apartment anti-idling & bulk-errand trip chaining",
                category="sustainable",
                indoor_pm25_reduction_factor=0.03,
                weekly_co2e_saved_kg=2.2,
                weekly_pm25_avoided_g=0.45,
                explanation=(
                    "Chaining neighborhood errands and eliminating cold-engine idling near schools cuts "
                    "concentrated micro-plumes where children wait outdoors."
                ),
                enabled_by_default=True,
            )
        )

    return options


def calculate_impact(
    profile: HouseholdProfile,
    outdoor_pm2_5: float,
    options: list[ActionOption],
    selected_ids: list[str] | None = None,
    community_households: int = 100,
) -> ImpactSimulationResponse:
    """Compute exact before-vs-after indoor PM2.5, inhaled dose avoided, and community CO2e/PM2.5 impact."""
    baseline = estimate_baseline_indoor_pm25(profile, outdoor_pm2_5)
    active_ids = set(selected_ids) if selected_ids is not None else {
        opt.id for opt in options if opt.enabled_by_default
    }

    remaining_fraction = 1.0
    weekly_co2e = 0.0
    weekly_pm25_g = 0.0
    for opt in options:
        if opt.id in active_ids:
            remaining_fraction *= (1.0 - opt.indoor_pm25_reduction_factor)
            weekly_co2e += opt.weekly_co2e_saved_kg
            weekly_pm25_g += opt.weekly_pm25_avoided_g

    projected = max(3.0, round(baseline * remaining_fraction, 1))
    if baseline > 0:
        reduction_pct = round(max(0.0, ((baseline - projected) / baseline) * 100.0), 1)
    else:
        reduction_pct = 0.0

    avoided_ug = round(
        max(0.0, (baseline - projected) * INDOOR_INHALED_M3_PER_PERSON_DAY * profile.household_size),
        1,
    )
    weekly_co2e = round(weekly_co2e, 1)
    weekly_pm25_g = round(weekly_pm25_g, 2)

    comm_co2e = round(weekly_co2e * community_households, 1)
    comm_pm25 = round(weekly_pm25_g * community_households, 1)

    if active_ids:
        summary = (
            f"Applying {len(active_ids)} selected actions lowers estimated indoor PM2.5 from "
            f"{baseline:.1f} to {projected:.1f} µg/m³ (-{reduction_pct:.0f}%), shielding your family of "
            f"{profile.household_size} from {avoided_ug:.0f} µg/day of inhaled particulates while cutting "
            f"{weekly_co2e:.1f} kg CO₂e/week ({comm_co2e:,.0f} kg CO₂e/week across {community_households} households)."
        )
    else:
        summary = (
            f"No protective actions selected yet — indoor PM2.5 remains near {baseline:.1f} µg/m³. "
            "Enable interventions above to compare exposure and emissions savings."
        )

    return ImpactSimulationResponse(
        baseline_indoor_pm2_5=baseline,
        projected_indoor_pm2_5=projected,
        indoor_pm2_5_reduction_pct=reduction_pct,
        daily_inhaled_pm25_avoided_ug_family=avoided_ug,
        weekly_co2e_saved_kg=weekly_co2e,
        weekly_pm25_emissions_avoided_g=weekly_pm25_g,
        community_households=community_households,
        community_co2e_saved_kg_week=comm_co2e,
        community_pm25_avoided_g_week=comm_pm25,
        plain_language_summary=summary,
    )


def to_plan_impact_breakdown(sim: ImpactSimulationResponse) -> ChoiceImpactBreakdown:
    """Adapt simulation metrics into the 100-household summary embedded inside TailoredPlanResponse."""
    return ChoiceImpactBreakdown(
        baseline_indoor_pm2_5=sim.baseline_indoor_pm2_5,
        projected_indoor_pm2_5=sim.projected_indoor_pm2_5,
        indoor_pm2_5_reduction_pct=sim.indoor_pm2_5_reduction_pct,
        daily_inhaled_pm25_avoided_ug_family=sim.daily_inhaled_pm25_avoided_ug_family,
        weekly_co2e_saved_kg=sim.weekly_co2e_saved_kg,
        weekly_pm25_emissions_avoided_g=sim.weekly_pm25_emissions_avoided_g,
        community_100_households_co2e_kg_week=round(sim.weekly_co2e_saved_kg * 100, 1),
        community_100_households_pm25_g_week=round(sim.weekly_pm25_emissions_avoided_g * 100, 1),
        plain_language_summary=sim.plain_language_summary,
    )
