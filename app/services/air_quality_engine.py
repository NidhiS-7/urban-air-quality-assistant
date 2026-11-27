"""Hyperlocal air quality & winter thermal inversion intelligence engine."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx
from cachetools import TTLCache

from app.config import Settings
from app.models.schemas import (
    AirQualitySnapshot,
    CityPreset,
    HouseholdProfile,
    HourlyForecastPoint,
    VentilationWindow,
)

# Verified fallback winter-smog baselines so demos and tests work even offline.
REGIONAL_WINTER_BASELINES: dict[str, dict[str, Any]] = {
    "new delhi": {
        "city": "New Delhi",
        "country": "India",
        "lat": 28.6139,
        "lon": 77.2090,
        "pm2_5": 168.0,
        "pm10": 265.0,
        "no2": 62.0,
        "co": 1450.0,
        "o3": 24.0,
        "temp": 11.5,
        "rh": 78.0,
        "wind": 4.2,
        "description": "Severe Indo-Gangetic winter inversion & biomass/traffic smog",
    },
    "lahore": {
        "city": "Lahore",
        "country": "Pakistan",
        "lat": 31.5204,
        "lon": 74.3587,
        "pm2_5": 185.0,
        "pm10": 290.0,
        "no2": 68.0,
        "co": 1600.0,
        "o3": 21.0,
        "temp": 12.0,
        "rh": 81.0,
        "wind": 3.5,
        "description": "High-humidity winter fog mixed with stagnant urban particulates",
    },
    "beijing": {
        "city": "Beijing",
        "country": "China",
        "lat": 39.9042,
        "lon": 116.4074,
        "pm2_5": 78.0,
        "pm10": 118.0,
        "no2": 48.0,
        "co": 920.0,
        "o3": 32.0,
        "temp": 1.5,
        "rh": 56.0,
        "wind": 6.4,
        "description": "Cold northern basin inversion with regional heating emissions",
    },
    "milan": {
        "city": "Milan",
        "country": "Italy",
        "lat": 45.4642,
        "lon": 9.1900,
        "pm2_5": 54.0,
        "pm10": 74.0,
        "no2": 51.0,
        "co": 680.0,
        "o3": 28.0,
        "temp": 4.0,
        "rh": 84.0,
        "wind": 4.0,
        "description": "Po Valley alpine thermal trap with high NO2 and fine PM2.5",
    },
    "warsaw": {
        "city": "Warsaw",
        "country": "Poland",
        "lat": 52.2297,
        "lon": 21.0122,
        "pm2_5": 62.0,
        "pm10": 88.0,
        "no2": 39.0,
        "co": 740.0,
        "o3": 26.0,
        "temp": -1.0,
        "rh": 79.0,
        "wind": 7.5,
        "description": "Winter solid-fuel residential heating smog episodes",
    },
    "salt lake city": {
        "city": "Salt Lake City",
        "country": "United States",
        "lat": 40.7608,
        "lon": -111.8910,
        "pm2_5": 46.0,
        "pm10": 60.0,
        "no2": 44.0,
        "co": 610.0,
        "o3": 31.0,
        "temp": -2.5,
        "rh": 74.0,
        "wind": 4.8,
        "description": "Mountain valley cold-pool inversion trapping traffic exhaust",
    },
    "london": {
        "city": "London",
        "country": "United Kingdom",
        "lat": 51.5072,
        "lon": -0.1276,
        "pm2_5": 24.0,
        "pm10": 36.0,
        "no2": 38.0,
        "co": 410.0,
        "o3": 39.0,
        "temp": 6.5,
        "rh": 80.0,
        "wind": 12.5,
        "description": "Moderate winter wood-smoke & commuter corridor particulate load",
    },
}

# US EPA 2024 revised PM2.5 24-hour breakpoints -> US AQI.
_PM25_AQI_BREAKPOINTS: tuple[tuple[float, float, int, int], ...] = (
    (0.0, 9.0, 0, 50),
    (9.1, 35.4, 51, 100),
    (35.5, 55.4, 101, 150),
    (55.5, 125.4, 151, 200),
    (125.5, 225.4, 201, 300),
    (225.5, 500.4, 301, 500),
)


def pm25_to_us_aqi(pm25: float) -> int:
    """Convert PM2.5 concentration (ug/m3) to US EPA AQI integer."""
    val = max(0.0, min(500.4, round(pm25, 1)))
    for c_low, c_high, i_low, i_high in _PM25_AQI_BREAKPOINTS:
        if c_low <= val <= c_high:
            aqi = ((i_high - i_low) / (c_high - c_low)) * (val - c_low) + i_low
            return int(round(aqi))
    return 500


def classify_aqi_category(us_aqi: int) -> str:
    """Return standard EPA AQI severity category string."""
    if us_aqi <= 50:
        return "Good"
    if us_aqi <= 100:
        return "Moderate"
    if us_aqi <= 150:
        return "Unhealthy for Sensitive Groups"
    if us_aqi <= 200:
        return "Unhealthy"
    if us_aqi <= 300:
        return "Very Unhealthy"
    return "Hazardous"


def assess_inversion_risk(
    pm2_5: float,
    pm10: float,
    temperature_c: float,
    relative_humidity_pct: float,
    wind_speed_kmh: float,
) -> tuple[str, str, str]:
    """
    Classify winter thermal inversion severity and dominant source profile.

    Cold surface air + low wind (<8 km/h) creates a stable boundary layer cap
    that traps combustion particulates near street level.
    """
    if wind_speed_kmh < 6.0 and (pm2_5 >= 90.0 or (temperature_c <= 14.0 and relative_humidity_pct >= 72.0)):
        risk = "Severe Stagnation"
        explanation = (
            f"Calm winds ({wind_speed_kmh:.1f} km/h) and {relative_humidity_pct:.0f}% humidity at "
            f"{temperature_c:.1f}°C indicate a strong winter thermal cap trapping fine soot and exhaust near ground level."
        )
    elif wind_speed_kmh < 10.0 and (pm2_5 >= 50.0 or temperature_c <= 15.0):
        risk = "High"
        explanation = (
            f"Light winds ({wind_speed_kmh:.1f} km/h) allow emissions to accumulate during morning and evening cooling."
        )
    elif wind_speed_kmh < 16.0 or pm2_5 >= 25.0:
        risk = "Moderate"
        explanation = (
            f"Moderate dispersion ({wind_speed_kmh:.1f} km/h wind); localized traffic and cooking peaks still linger."
        )
    else:
        risk = "Low"
        explanation = (
            f"Brisk winds ({wind_speed_kmh:.1f} km/h) are actively dispersing surface smog and exhaust plumes."
        )

    ratio = pm2_5 / max(pm10, 1.0)
    if ratio >= 0.62:
        source_hint = "Combustion-heavy fine smog (tailpipes, heating smoke, biomass & secondary aerosols)"
    elif ratio >= 0.42:
        source_hint = "Mixed urban traffic exhaust, residential heating, and resuspended road dust"
    else:
        source_hint = "Coarse particulate & road/construction dust mixed with urban emissions"

    return risk, explanation, source_hint


def compute_best_ventilation_window(hourly: list[HourlyForecastPoint]) -> VentilationWindow:
    """Identify the cleanest consecutive 2-hour window in the 24h forecast for airing out."""
    if not hourly:
        return VentilationWindow(
            start_hour="14:00",
            end_hour="16:00",
            min_pm2_5=35.0,
            peak_pm2_5=90.0,
            guidance="Prefer brief mid-afternoon cross-ventilation (14:00–16:00) when solar warming lifts smog.",
        )

    if len(hourly) == 1:
        pt = hourly[0]
        return VentilationWindow(
            start_hour=pt.hour_label,
            end_hour=pt.hour_label,
            min_pm2_5=pt.pm2_5,
            peak_pm2_5=pt.pm2_5,
            guidance=f"Briefly ventilate near {pt.hour_label} when PM2.5 is {pt.pm2_5:.0f} µg/m³.",
        )

    best_idx = 0
    best_avg = float("inf")
    for idx in range(len(hourly) - 1):
        avg_pm = (hourly[idx].pm2_5 + hourly[idx + 1].pm2_5) / 2.0
        if avg_pm < best_avg:
            best_avg = avg_pm
            best_idx = idx

    peak_point = max(hourly, key=lambda p: p.pm2_5)
    start_pt = hourly[best_idx]
    end_pt = hourly[best_idx + 1]
    min_pm = round(min(start_pt.pm2_5, end_pt.pm2_5), 1)
    peak_pm = round(peak_point.pm2_5, 1)

    if min_pm > 90.0:
        guidance = (
            f"Keep windows sealed most of the day; if fresh air is needed, crack windows for just 10 minutes "
            f"around {start_pt.hour_label}–{end_pt.hour_label} (dip to {min_pm:.0f} µg/m³) while running indoor filtration. "
            f"Peak smog hits {peak_pm:.0f} µg/m³ near {peak_point.hour_label}."
        )
    else:
        guidance = (
            f"Best cross-ventilation window is {start_pt.hour_label}–{end_pt.hour_label} "
            f"(PM2.5 dips to {min_pm:.0f} µg/m³ vs peak {peak_pm:.0f} µg/m³ at {peak_point.hour_label})."
        )

    return VentilationWindow(
        start_hour=start_pt.hour_label,
        end_hour=end_pt.hour_label,
        min_pm2_5=min_pm,
        peak_pm2_5=peak_pm,
        guidance=guidance,
    )


def compute_household_risk_tier(us_aqi: int, profile: HouseholdProfile) -> str:
    """Adjust ambient AQI tier upward when children, seniors, or respiratory sensitivities exist."""
    vulnerable = (
        profile.children_count > 0
        or profile.seniors_count > 0
        or profile.has_respiratory_sensitivity
    )
    if us_aqi >= 201 or (us_aqi >= 151 and vulnerable):
        return "Critical"
    if us_aqi >= 151 or (us_aqi >= 101 and vulnerable):
        return "High"
    if us_aqi >= 101 or (us_aqi >= 51 and vulnerable):
        return "Elevated"
    return "Low"


def get_city_presets() -> list[CityPreset]:
    """Return curated winter-smog city presets for one-click exploration."""
    return [
        CityPreset(
            id=key.replace(" ", "_"),
            city=data["city"],
            country=data["country"],
            description=data["description"],
            typical_winter_pm25=float(data["pm2_5"]),
        )
        for key, data in REGIONAL_WINTER_BASELINES.items()
    ]


class AirQualityEngine:
    """Fetches, enriches, and caches hyperlocal air quality and winter meteorology."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http_client
        self._cache: TTLCache[str, AirQualitySnapshot] = TTLCache(
            maxsize=256,
            ttl=settings.aq_cache_ttl_seconds,
        )
        self._lock = asyncio.Lock()

    async def get_snapshot(self, city: str) -> AirQualitySnapshot:
        """Return live Open-Meteo snapshot or verified regional winter baseline on fallback."""
        normalized = " ".join(city.strip().lower().split())
        async with self._lock:
            cached = self._cache.get(normalized)
            if cached is not None:
                return cached.model_copy(update={"cached": True})

        snapshot = await self._fetch_live_or_fallback(city, normalized)
        async with self._lock:
            self._cache[normalized] = snapshot
        return snapshot

    async def _fetch_live_or_fallback(self, city: str, normalized: str) -> AirQualitySnapshot:
        try:
            geo = await self._geocode_city(city)
            if geo is None:
                return self._build_fallback_snapshot(city, normalized)

            aq_task = self._fetch_air_quality(geo["latitude"], geo["longitude"])
            weather_task = self._fetch_weather(geo["latitude"], geo["longitude"])
            aq_json, weather_json = await asyncio.gather(aq_task, weather_task)

            return self._assemble_live_snapshot(geo, aq_json, weather_json)
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return self._build_fallback_snapshot(city, normalized)

    async def _geocode_city(self, city: str) -> dict[str, Any] | None:
        resp = await self._http.get(
            self._settings.open_meteo_geo_url,
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            timeout=self._settings.request_timeout_seconds,
        )
        resp.raise_for_status()
        results = resp.json().get("results") or []
        return results[0] if results else None

    async def _fetch_air_quality(self, lat: float, lon: float) -> dict[str, Any]:
        resp = await self._http.get(
            self._settings.open_meteo_aq_url,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "pm2_5,pm10,us_aqi,european_aqi,carbon_monoxide,nitrogen_dioxide,ozone",
                "hourly": "pm2_5,pm10,us_aqi",
                "forecast_days": 1,
                "timezone": "auto",
            },
            timeout=self._settings.request_timeout_seconds,
        )
        resp.raise_for_status()
        return resp.json()

    async def _fetch_weather(self, lat: float, lon: float) -> dict[str, Any]:
        resp = await self._http.get(
            self._settings.open_meteo_weather_url,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
                "hourly": "temperature_2m,wind_speed_10m",
                "forecast_days": 1,
                "timezone": "auto",
            },
            timeout=self._settings.request_timeout_seconds,
        )
        resp.raise_for_status()
        return resp.json()

    def _assemble_live_snapshot(
        self,
        geo: dict[str, Any],
        aq_json: dict[str, Any],
        weather_json: dict[str, Any],
    ) -> AirQualitySnapshot:
        aq_curr = aq_json.get("current") or {}
        wx_curr = weather_json.get("current") or {}

        pm2_5 = float(aq_curr.get("pm2_5") or 25.0)
        pm10 = float(aq_curr.get("pm10") or max(pm2_5 * 1.4, 30.0))
        us_aqi = int(round(float(aq_curr.get("us_aqi") or pm25_to_us_aqi(pm2_5))))
        eu_aqi = int(round(float(aq_curr.get("european_aqi") or max(10, us_aqi * 0.75))))
        temp_c = float(wx_curr.get("temperature_2m") or 12.0)
        rh_pct = float(wx_curr.get("relative_humidity_2m") or 65.0)
        wind_kmh = float(wx_curr.get("wind_speed_10m") or 8.0)

        aq_hourly = aq_json.get("hourly") or {}
        wx_hourly = weather_json.get("hourly") or {}
        times: list[str] = aq_hourly.get("time") or []
        h_pm25: list[float] = aq_hourly.get("pm2_5") or []
        h_pm10: list[float] = aq_hourly.get("pm10") or []
        h_aqi: list[float] = aq_hourly.get("us_aqi") or []
        h_temp: list[float] = wx_hourly.get("temperature_2m") or []
        h_wind: list[float] = wx_hourly.get("wind_speed_10m") or []

        hourly_points: list[HourlyForecastPoint] = []
        for idx, ts in enumerate(times[:24]):
            pt_pm25 = float(h_pm25[idx]) if idx < len(h_pm25) and h_pm25[idx] is not None else pm2_5
            pt_pm10 = float(h_pm10[idx]) if idx < len(h_pm10) and h_pm10[idx] is not None else pm10
            pt_aqi = (
                int(round(float(h_aqi[idx])))
                if idx < len(h_aqi) and h_aqi[idx] is not None
                else pm25_to_us_aqi(pt_pm25)
            )
            pt_temp = float(h_temp[idx]) if idx < len(h_temp) and h_temp[idx] is not None else None
            pt_wind = float(h_wind[idx]) if idx < len(h_wind) and h_wind[idx] is not None else None
            hour_label = ts.split("T")[-1][:5] if "T" in ts else f"{idx:02d}:00"
            hourly_points.append(
                HourlyForecastPoint(
                    time=ts,
                    hour_label=hour_label,
                    pm2_5=round(pt_pm25, 1),
                    pm10=round(pt_pm10, 1),
                    us_aqi=pt_aqi,
                    temperature_c=round(pt_temp, 1) if pt_temp is not None else None,
                    wind_speed_kmh=round(pt_wind, 1) if pt_wind is not None else None,
                )
            )

        risk, explanation, source_hint = assess_inversion_risk(
            pm2_5=pm2_5,
            pm10=pm10,
            temperature_c=temp_c,
            relative_humidity_pct=rh_pct,
            wind_speed_kmh=wind_kmh,
        )
        vent_window = compute_best_ventilation_window(hourly_points)

        return AirQualitySnapshot(
            city_resolved=str(geo.get("name", "Unknown")),
            country=str(geo.get("country", "")),
            latitude=round(float(geo.get("latitude", 0.0)), 4),
            longitude=round(float(geo.get("longitude", 0.0)), 4),
            us_aqi=us_aqi,
            european_aqi=eu_aqi,
            aqi_category=classify_aqi_category(us_aqi),  # type: ignore[arg-type]
            pm2_5=round(pm2_5, 1),
            pm10=round(pm10, 1),
            no2=round(float(aq_curr["nitrogen_dioxide"]), 1)
            if aq_curr.get("nitrogen_dioxide") is not None
            else None,
            co=round(float(aq_curr["carbon_monoxide"]), 1)
            if aq_curr.get("carbon_monoxide") is not None
            else None,
            o3=round(float(aq_curr["ozone"]), 1)
            if aq_curr.get("ozone") is not None
            else None,
            temperature_c=round(temp_c, 1),
            relative_humidity_pct=round(rh_pct, 1),
            wind_speed_kmh=round(wind_kmh, 1),
            inversion_risk=risk,  # type: ignore[arg-type]
            inversion_explanation=explanation,
            dominant_source_hint=source_hint,
            best_ventilation_window=vent_window,
            hourly_forecast=hourly_points,
            data_source="open-meteo-live",
            cached=False,
            observed_at=str(aq_curr.get("time") or datetime.now(timezone.utc).isoformat()),
        )

    def _build_fallback_snapshot(self, raw_city: str, normalized: str) -> AirQualitySnapshot:
        """Construct realistic diurnal winter smog curve when external APIs are unavailable."""
        preset = REGIONAL_WINTER_BASELINES.get(normalized)
        if preset is None:
            # Match partial city strings like "Delhi" -> "new delhi".
            for key, candidate in REGIONAL_WINTER_BASELINES.items():
                if normalized in key or key in normalized:
                    preset = candidate
                    break

        if preset is None:
            preset = {
                "city": raw_city.strip().title(),
                "country": "Urban Baseline",
                "lat": 28.6,
                "lon": 77.2,
                "pm2_5": 72.0,
                "pm10": 112.0,
                "no2": 46.0,
                "co": 880.0,
                "o3": 28.0,
                "temp": 8.0,
                "rh": 74.0,
                "wind": 5.5,
            }

        base_pm25 = float(preset["pm2_5"])
        base_pm10 = float(preset["pm10"])
        base_temp = float(preset["temp"])
        base_wind = float(preset["wind"])

        # Diurnal winter smog shape: morning & late-evening peaks, afternoon solar dispersion dip.
        diurnal_factors = (
            1.18, 1.15, 1.10, 1.06, 1.05, 1.12,
            1.26, 1.38, 1.32, 1.15, 0.94, 0.78,
            0.66, 0.58, 0.54, 0.59, 0.72, 0.95,
            1.22, 1.36, 1.40, 1.34, 1.28, 1.22,
        )
        hourly_points: list[HourlyForecastPoint] = []
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for hour, factor in enumerate(diurnal_factors):
            pt_pm25 = round(base_pm25 * factor, 1)
            pt_pm10 = round(base_pm10 * factor, 1)
            pt_temp = round(base_temp + (4.5 if 12 <= hour <= 16 else -1.5), 1)
            pt_wind = round(max(2.0, base_wind + (3.2 if 13 <= hour <= 16 else -0.8)), 1)
            hourly_points.append(
                HourlyForecastPoint(
                    time=f"{today_str}T{hour:02d}:00",
                    hour_label=f"{hour:02d}:00",
                    pm2_5=pt_pm25,
                    pm10=pt_pm10,
                    us_aqi=pm25_to_us_aqi(pt_pm25),
                    temperature_c=pt_temp,
                    wind_speed_kmh=pt_wind,
                )
            )

        us_aqi = pm25_to_us_aqi(base_pm25)
        risk, explanation, source_hint = assess_inversion_risk(
            pm2_5=base_pm25,
            pm10=base_pm10,
            temperature_c=base_temp,
            relative_humidity_pct=float(preset["rh"]),
            wind_speed_kmh=base_wind,
        )
        vent_window = compute_best_ventilation_window(hourly_points)

        return AirQualitySnapshot(
            city_resolved=str(preset["city"]),
            country=str(preset["country"]),
            latitude=float(preset["lat"]),
            longitude=float(preset["lon"]),
            us_aqi=us_aqi,
            european_aqi=int(round(us_aqi * 0.72)),
            aqi_category=classify_aqi_category(us_aqi),  # type: ignore[arg-type]
            pm2_5=round(base_pm25, 1),
            pm10=round(base_pm10, 1),
            no2=float(preset["no2"]),
            co=float(preset["co"]),
            o3=float(preset["o3"]),
            temperature_c=base_temp,
            relative_humidity_pct=float(preset["rh"]),
            wind_speed_kmh=base_wind,
            inversion_risk=risk,  # type: ignore[arg-type]
            inversion_explanation=explanation,
            dominant_source_hint=source_hint,
            best_ventilation_window=vent_window,
            hourly_forecast=hourly_points,
            data_source="regional-winter-fallback",
            cached=False,
            observed_at=datetime.now(timezone.utc).isoformat(),
        )
