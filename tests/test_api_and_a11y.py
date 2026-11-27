"""Integration tests for FastAPI endpoints, Gemini 2.5 Flash synthesis, and HTML accessibility."""

from __future__ import annotations

import json
from pathlib import Path
import re

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _test_settings(gemini_key: str = "") -> Settings:
    return Settings(
        app_name="AeroShield Integration Test",
        app_version="1.0.0",
        app_env="test",
        gemini_api_key=gemini_key,
        gemini_model="gemini-2.5-flash",
        gemini_base_url="https://generativelanguage.googleapis.com/v1beta/models",
        open_meteo_geo_url="https://geocoding-api.open-meteo.com/v1/search",
        open_meteo_aq_url="https://air-quality-api.open-meteo.com/v1/air-quality",
        open_meteo_weather_url="https://api.open-meteo.com/v1/forecast",
        request_timeout_seconds=2.0,
        aq_cache_ttl_seconds=300,
        plan_cache_ttl_seconds=300,
        rate_limit_per_minute=50,
        max_request_body_bytes=65_536,
    )


def test_health_presets_simulate_and_fallback_plan() -> None:
    app = create_app(_test_settings(gemini_key=""))
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["gemini_configured"] is False

        presets = client.get("/api/presets")
        assert presets.status_code == 200
        assert len(presets.json()) >= 6

        plan_res = client.post(
            "/api/plan",
            json={
                "city": "Lahore",
                "household_size": 4,
                "children_count": 1,
                "seniors_count": 1,
                "has_respiratory_sensitivity": True,
                "commute_mode": "car_fuel",
                "daily_commute_km": 16,
                "heating_mode": "gas_heater",
                "cooking_mode": "gas_unvented",
                "purifier_status": "none",
                "home_seal_quality": "drafty",
                "budget_tier": "low_budget",
            },
        )
        assert plan_res.status_code == 200
        plan = plan_res.json()
        assert plan["generation_mode"] == "deterministic-fallback"
        assert plan["household_risk_tier"] == "Critical"
        assert plan["impact_breakdown"]["projected_indoor_pm2_5"] < plan["impact_breakdown"]["baseline_indoor_pm2_5"]
        assert len(plan["daily_routines"]) >= 4
        assert len(plan["indoor_hacks"]) >= 3

        sim_res = client.post(
            "/api/impact/simulate",
            json={
                "profile": {"city": "Lahore", "household_size": 4},
                "outdoor_pm2_5": 180.0,
                "selected_choice_ids": ["seal_drafts", "filtration_upgrade"],
                "community_households": 500,
            },
        )
        assert sim_res.status_code == 200
        assert sim_res.json()["community_households"] == 500
        assert sim_res.json()["indoor_pm2_5_reduction_pct"] > 30.0


def test_gemini_25_flash_integration_with_mocked_transport() -> None:
    fake_gemini_key = "AIzaSyMockedValidKey1234567890"
    observed_headers: dict[str, str] = {}
    gemini_calls = 0

    mock_plan_json = {
        "executive_summary": "Targeted Milan winter inversion protection lowers indoor PM2.5 dramatically.",
        "daily_routines": [
            {
                "time_window": "07:30 – 09:30",
                "title": "Keep bedroom sealed during morning inversion",
                "action": "Keep windows latched and run DIY MERV-13 filter on medium.",
                "why_it_matters": "Morning thermal trap concentrates fine combustion particles.",
                "direct_impact_label": "-35% morning indoor spike",
            }
        ],
        "indoor_hacks": [
            {
                "title": "Corsi-Rosenthal Box-Fan Filter",
                "difficulty": "DIY Budget",
                "steps": ["Tape MERV-13 filter onto 20-inch box fan intake.", "Run continuously in living space."],
                "expected_pm25_reduction_pct": 45,
                "direct_impact_explanation": "Cuts fine indoor particulate load almost in half.",
            }
        ],
        "sustainable_alternatives": [
            {
                "current_habit": "Solo petrol commute",
                "sustainable_swap": "Take Milan Metro 3 days/week",
                "co2e_saved_kg_per_week": 9.2,
                "pm25_avoided_g_per_week": 1.5,
                "direct_impact_explanation": "Prevents street-level exhaust emissions during stagnant hours.",
            }
        ],
        "community_actions": ["Share afternoon airing window with neighbors."],
    }

    mock_chat_json = {
        "answer": "Wait until the 14:00–15:00 dip for brief outdoor errands and wear an FFP2 mask.",
        "key_takeaways": ["Keep intense exercise indoors.", "Seal bedroom windows before 17:00."],
        "direct_impact_note": "Cuts peak inhaled PM2.5 dose by roughly 70%.",
    }

    def transport_handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        url = str(request.url)
        if "generativelanguage.googleapis.com" in url:
            gemini_calls += 1
            observed_headers["x-goog-api-key"] = request.headers.get("x-goog-api-key", "")
            assert "key=" not in url  # Key must stay in header, never query URL.
            payload = mock_chat_json if "user_question" in request.content.decode("utf-8") else mock_plan_json
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
            )
        return httpx.Response(503, json={"error": "force regional fallback for deterministic geo"})

    app = create_app(_test_settings(gemini_key=fake_gemini_key))
    with TestClient(app) as client:
        # Inject mock HTTP client into lifespan-initialized services.
        mock_http = httpx.AsyncClient(
            transport=httpx.MockTransport(transport_handler),
            trust_env=False,
            verify=False,
        )
        app.state.aq_engine._http = mock_http
        app.state.gemini_service._http = mock_http

        first = client.post("/api/plan", json={"city": "Milan", "budget_tier": "low_budget"})
        assert first.status_code == 200
        assert first.json()["generation_mode"] == "gemini-2.5-flash"
        assert first.json()["cached"] is False
        assert observed_headers["x-goog-api-key"] == fake_gemini_key

        # Second identical request must hit plan cache without calling Gemini again.
        second = client.post("/api/plan", json={"city": "Milan", "budget_tier": "low_budget"})
        assert second.status_code == 200
        assert second.json()["cached"] is True
        assert gemini_calls == 1

        chat = client.post(
            "/api/chat",
            json={"question": "Can we walk outside at 5 PM?", "profile": {"city": "Milan"}},
        )
        assert chat.status_code == 200
        assert chat.json()["generation_mode"] == "gemini-2.5-flash"
        assert "FFP2" in chat.json()["answer"]


def test_frontend_accessibility_and_xss_hygiene() -> None:
    html = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert 'href="#main-content"' in html
    assert '<main id="main-content"' in html
    assert 'aria-live="polite"' in html
    assert 'role="tablist"' in html
    assert "<script>" not in html  # Strict CSP: no inline scripts.

    js_files = list((PROJECT_ROOT / "static" / "js").glob("*.js"))
    assert len(js_files) >= 4
    for js_file in js_files:
        content = js_file.read_text(encoding="utf-8")
        assert not re.search(r"\.(innerHTML|outerHTML)\s*=|insertAdjacentHTML", content)
        assert "eval(" not in content


def test_render_entrypoint_exports_and_gunicorn_config() -> None:
    import importlib.util
    from fastapi import FastAPI
    import app as root_pkg

    assert isinstance(root_pkg.app, FastAPI)

    spec = importlib.util.spec_from_file_location("gunicorn_conf", PROJECT_ROOT / "gunicorn.conf.py")
    assert spec is not None and spec.loader is not None
    conf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conf)
    assert conf.worker_class == "uvicorn.workers.UvicornWorker"
    assert conf.bind.startswith("0.0.0.0:")
