"""Pydantic v2 request and response schemas for AeroShield API endpoints."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

CITY_PATTERN = re.compile(r"^[a-zA-Z0-9\s,.\-()'’]{2,80}$")

CommuteMode = Literal["car_fuel", "two_wheeler", "public_transit", "walk_cycle", "work_from_home"]
HeatingMode = Literal["wood_coal", "gas_heater", "electric_heat", "no_heating"]
CookingMode = Literal["biomass_kerosene", "gas_unvented", "gas_hood", "electric_induction"]
PurifierStatus = Literal["none", "diy_corsirosenthal", "hepa_single", "hepa_multi"]
HomeSealQuality = Literal["drafty", "average", "well_sealed"]
BudgetTier = Literal["zero_cost", "low_budget", "full_upgrade"]


class HouseholdProfile(BaseModel):
    """Family and lifestyle context used to tailor routines and impact calculations."""

    city: str = Field(
        default="New Delhi",
        min_length=2,
        max_length=80,
        description="City or neighborhood name for air quality lookup.",
    )
    household_size: int = Field(default=4, ge=1, le=20)
    children_count: int = Field(default=1, ge=0, le=15)
    seniors_count: int = Field(default=1, ge=0, le=15)
    has_respiratory_sensitivity: bool = Field(
        default=True,
        description="True if anyone has asthma, COPD, bronchitis, pregnancy, or cardiovascular risk.",
    )
    commute_mode: CommuteMode = "car_fuel"
    daily_commute_km: float = Field(default=18.0, ge=0.0, le=200.0)
    heating_mode: HeatingMode = "gas_heater"
    cooking_mode: CookingMode = "gas_unvented"
    purifier_status: PurifierStatus = "none"
    home_seal_quality: HomeSealQuality = "average"
    budget_tier: BudgetTier = "low_budget"
    uses_incense_or_candles: bool = False
    lifestyle_notes: str = Field(
        default="",
        max_length=320,
        description="Optional short lifestyle notes such as school pickup time or balcony laundry.",
    )

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not CITY_PATTERN.match(cleaned):
            raise ValueError(
                "City must be 2-80 characters using letters, numbers, spaces, commas, hyphens, or periods."
            )
        return cleaned

    @field_validator("lifestyle_notes")
    @classmethod
    def clean_notes(cls, value: str) -> str:
        # Remove control chars while preserving normal printable punctuation.
        return "".join(ch for ch in value if ch.isprintable()).strip()


class HourlyForecastPoint(BaseModel):
    """Single hour in the 24-hour hyperlocal air quality and meteorology curve."""

    time: str
    hour_label: str
    pm2_5: float
    pm10: float
    us_aqi: int
    temperature_c: float | None = None
    wind_speed_kmh: float | None = None


class VentilationWindow(BaseModel):
    """Safest short window in the next 24h for cross-ventilation."""

    start_hour: str
    end_hour: str
    min_pm2_5: float
    peak_pm2_5: float
    guidance: str


class AirQualitySnapshot(BaseModel):
    """Live or fallback hyperlocal air quality & winter smog inversion status."""

    city_resolved: str
    country: str
    latitude: float
    longitude: float
    us_aqi: int
    european_aqi: int
    aqi_category: Literal[
        "Good",
        "Moderate",
        "Unhealthy for Sensitive Groups",
        "Unhealthy",
        "Very Unhealthy",
        "Hazardous",
    ]
    pm2_5: float
    pm10: float
    no2: float | None = None
    co: float | None = None
    o3: float | None = None
    temperature_c: float
    relative_humidity_pct: float
    wind_speed_kmh: float
    inversion_risk: Literal["Low", "Moderate", "High", "Severe Stagnation"]
    inversion_explanation: str
    dominant_source_hint: str
    best_ventilation_window: VentilationWindow
    hourly_forecast: list[HourlyForecastPoint]
    data_source: Literal["open-meteo-live", "regional-winter-fallback"]
    cached: bool = False
    observed_at: str


class RoutineSlot(BaseModel):
    """Time-bound daily routine guidance tailored to pollution curve and family profile."""

    time_window: str
    title: str
    action: str
    why_it_matters: str
    direct_impact_label: str


class IndoorHack(BaseModel):
    """Practical indoor air quality intervention tailored to home profile and budget."""

    title: str
    difficulty: Literal["Zero-Cost", "DIY Budget", "Home Upgrade"]
    steps: list[str]
    expected_pm25_reduction_pct: int = Field(ge=0, le=95)
    direct_impact_explanation: str


class SustainableAlternative(BaseModel):
    """Low-emission lifestyle or community alternative with clear quantified impact."""

    current_habit: str
    sustainable_swap: str
    co2e_saved_kg_per_week: float = Field(ge=0.0)
    pm25_avoided_g_per_week: float = Field(ge=0.0)
    direct_impact_explanation: str


class ChoiceImpactBreakdown(BaseModel):
    """Quantified before-vs-after impact of applying the recommended actions."""

    baseline_indoor_pm2_5: float
    projected_indoor_pm2_5: float
    indoor_pm2_5_reduction_pct: float
    who_guideline_pm2_5: float = 15.0
    daily_inhaled_pm25_avoided_ug_family: float
    weekly_co2e_saved_kg: float
    weekly_pm25_emissions_avoided_g: float
    community_100_households_co2e_kg_week: float
    community_100_households_pm25_g_week: float
    plain_language_summary: str


class ActionOption(BaseModel):
    """Interactive toggleable choice in the What-If Impact Simulator."""

    id: str
    label: str
    category: Literal["routine", "indoor", "sustainable"]
    indoor_pm25_reduction_factor: float = Field(ge=0.0, le=0.9)
    weekly_co2e_saved_kg: float = Field(ge=0.0)
    weekly_pm25_avoided_g: float = Field(ge=0.0)
    explanation: str
    enabled_by_default: bool = True


class TailoredPlanResponse(BaseModel):
    """Full structured response returned by the GenAI Urban Air Quality Assistant."""

    household_risk_tier: Literal["Low", "Elevated", "High", "Critical"]
    executive_summary: str
    air_quality: AirQualitySnapshot
    daily_routines: list[RoutineSlot]
    indoor_hacks: list[IndoorHack]
    sustainable_alternatives: list[SustainableAlternative]
    community_actions: list[str]
    impact_breakdown: ChoiceImpactBreakdown
    interactive_choices: list[ActionOption]
    safety_disclaimer: str
    generation_mode: Literal["gemini-2.5-flash", "deterministic-fallback"]
    cached: bool = False
    latency_ms: int = 0


class ImpactSimulationRequest(BaseModel):
    """Request payload for interactive What-If impact recalculation."""

    profile: HouseholdProfile
    outdoor_pm2_5: float = Field(ge=0.0, le=1500.0)
    selected_choice_ids: list[str] = Field(default_factory=list, max_length=20)
    community_households: int = Field(default=100, ge=1, le=100_000)


class ImpactSimulationResponse(BaseModel):
    """Updated impact metrics reflecting user-selected actions and community scale."""

    baseline_indoor_pm2_5: float
    projected_indoor_pm2_5: float
    indoor_pm2_5_reduction_pct: float
    daily_inhaled_pm25_avoided_ug_family: float
    weekly_co2e_saved_kg: float
    weekly_pm25_emissions_avoided_g: float
    community_households: int
    community_co2e_saved_kg_week: float
    community_pm25_avoided_g_week: float
    plain_language_summary: str


class ChatMessageRequest(BaseModel):
    """Contextual follow-up question from the user about their air quality plan."""

    question: str = Field(min_length=3, max_length=400)
    profile: HouseholdProfile
    air_quality_summary: str = Field(default="", max_length=600)

    @field_validator("question", "air_quality_summary")
    @classmethod
    def strip_control_chars(cls, value: str) -> str:
        return "".join(ch for ch in value if ch.isprintable()).strip()


class ChatMessageResponse(BaseModel):
    """Assistant response to a contextual family or community question."""

    answer: str
    key_takeaways: list[str]
    direct_impact_note: str
    generation_mode: Literal["gemini-2.5-flash", "deterministic-fallback"]
    safety_disclaimer: str
    latency_ms: int = 0


class CityPreset(BaseModel):
    """Pre-configured winter-smog city profile for quick one-click testing."""

    id: str
    city: str
    country: str
    description: str
    typical_winter_pm25: float
