"""Tests for hyperlocal air quality fetching, inversion physics, caching, and fallback."""

from __future__ import annotations

import asyncio
import json

import httpx

from app.config import Settings
from app.models.schemas import HouseholdProfile, HourlyForecastPoint
from app.services.air_quality_engine import (
    AirQualityEngine,
    assess_inversion_risk,
    classify_aqi_category,
    compute_best_ventilation_window,
    compute_household_risk_tier,
    pm25_to_us_aqi,
)


def _test_settings() -> Settings:
    return Settings(
        app_name="AeroShield Test",
        app_version="1.0.0",
        app_env="test",
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        gemini_base_url="https://generativelanguage.googleapis.com/v1beta/models",
        open_meteo_geo_url="https://geocoding-api.open-meteo.com/v1/search",
        open_meteo_aq_url="https://air-quality-api.open-meteo.com/v1/air-quality",
        open_meteo_weather_url="https://api.open-meteo.com/v1/forecast",
        request_timeout_seconds=5.0,
        aq_cache_ttl_seconds=300,
        plan_cache_ttl_seconds=300,
        rate_limit_per_minute=30,
        max_request_body_bytes=65_536,
    )


def test_aqi_breakpoints_and_categories() -> None:
    assert pm25_to_us_aqi(5.0) <= 50
    assert classify_aqi_category(42) == "Good"
    assert classify_aqi_category(120) == "Unhealthy for Sensitive Groups"
    assert classify_aqi_category(225) == "Very Unhealthy"
    assert classify_aqi_category(350) == "Hazardous"


def test_inversion_risk_and_household_vulnerability() -> None:
    risk, explanation, source = assess_inversion_risk(
        pm2_5=145.0,
        pm10=210.0,
        temperature_c=9.0,
        relative_humidity_pct=82.0,
        wind_speed_kmh=3.2,
    )
    assert risk == "Severe Stagnation"
    assert "3.2 km/h" in explanation
    assert "Combustion-heavy" in source

    low_risk, _, _ = assess_inversion_risk(
        pm2_5=14.0,
        pm10=28.0,
        temperature_c=16.0,
        relative_humidity_pct=50.0,
        wind_speed_kmh=22.0,
    )
    assert low_risk == "Low"

    sensitive_family = HouseholdProfile(children_count=1, has_respiratory_sensitivity=True)
    healthy_adult = HouseholdProfile(children_count=0, seniors_count=0, has_respiratory_sensitivity=False)
    assert compute_household_risk_tier(130, sensitive_family) == "High"
    assert compute_household_risk_tier(130, healthy_adult) == "Elevated"


def test_best_ventilation_window_picks_lowest_consecutive_hours() -> None:
    points = [
        HourlyForecastPoint(time="2026-11-28T08:00", hour_label="08:00", pm2_5=160.0, pm10=220.0, us_aqi=210),
        HourlyForecastPoint(time="2026-11-28T13:00", hour_label="13:00", pm2_5=48.0, pm10=70.0, us_aqi=132),
        HourlyForecastPoint(time="2026-11-28T14:00", hour_label="14:00", pm2_5=42.0, pm10=64.0, us_aqi=117),
        HourlyForecastPoint(time="2026-11-28T21:00", hour_label="21:00", pm2_5=195.0, pm10=260.0, us_aqi=245),
    ]
    window = compute_best_ventilation_window(points)
    assert window.start_hour == "13:00"
    assert window.end_hour == "14:00"
    assert window.min_pm2_5 == 42.0
    assert window.peak_pm2_5 == 195.0


def test_live_open_meteo_fetch_and_cache_hit() -> None:
    call_counts = {"geo": 0, "aq": 0, "wx": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "geocoding-api" in url:
            call_counts["geo"] += 1
            return httpx.Response(
                200,
                json={"results": [{"name": "Milan", "country": "Italy", "latitude": 45.46, "longitude": 9.19}]},
            )
        if "air-quality-api" in url:
            call_counts["aq"] += 1
            return httpx.Response(
                200,
                json={
                    "current": {
                        "time": "2026-11-28T09:00",
                        "pm2_5": 68.0,
                        "pm10": 95.0,
                        "us_aqi": 157,
                        "european_aqi": 82,
                        "carbon_monoxide": 740.0,
                        "nitrogen_dioxide": 54.0,
                        "ozone": 22.0,
                    },
                    "hourly": {
                        "time": ["2026-11-28T08:00", "2026-11-28T14:00", "2026-11-28T15:00"],
                        "pm2_5": [95.0, 38.0, 40.0],
                        "pm10": [125.0, 56.0, 58.0],
                        "us_aqi": [171, 107, 112],
                    },
                },
            )
        call_counts["wx"] += 1
        return httpx.Response(
            200,
            json={
                "current": {"temperature_2m": 4.2, "relative_humidity_2m": 85.0, "wind_speed_10m": 3.5},
                "hourly": {"time": ["2026-11-28T08:00", "2026-11-28T14:00", "2026-11-28T15:00"], "temperature_2m": [3.0, 8.0, 7.5], "wind_speed_10m": [2.5, 6.0, 5.5]},
            },
        )

    async def run() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport, trust_env=False, verify=False) as client:
            engine = AirQualityEngine(_test_settings(), client)
            first = await engine.get_snapshot("Milan")
            second = await engine.get_snapshot("  milan  ")

            assert first.data_source == "open-meteo-live"
            assert first.cached is False
            assert first.city_resolved == "Milan"
            assert first.best_ventilation_window.start_hour == "14:00"
            assert second.cached is True
            assert call_counts == {"geo": 1, "aq": 1, "wx": 1}

    asyncio.run(run())


def test_offline_fallback_when_upstream_fails() -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, content=json.dumps({"error": "unavailable"}))

    async def run() -> None:
        transport = httpx.MockTransport(failing_handler)
        async with httpx.AsyncClient(transport=transport, trust_env=False, verify=False) as client:
            engine = AirQualityEngine(_test_settings(), client)
            snap = await engine.get_snapshot("New Delhi")
            assert snap.data_source == "regional-winter-fallback"
            assert snap.city_resolved == "New Delhi"
            assert len(snap.hourly_forecast) == 24
            assert snap.pm2_5 > 100.0

    asyncio.run(run())
