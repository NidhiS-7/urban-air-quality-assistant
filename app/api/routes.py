"""FastAPI route definitions for AeroShield API endpoints."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.config import Settings, get_settings
from app.models.schemas import (
    AirQualitySnapshot,
    ChatMessageRequest,
    ChatMessageResponse,
    CityPreset,
    HouseholdProfile,
    ImpactSimulationRequest,
    ImpactSimulationResponse,
    TailoredPlanResponse,
)
from app.services.air_quality_engine import AirQualityEngine, get_city_presets
from app.services.gemini_assistant import GeminiAirQualityService, _is_usable_api_key
from app.services.impact_calculator import build_action_options, calculate_impact
from app.services.security import (
    SlidingWindowRateLimiter,
    detect_prompt_injection,
    extract_client_ip,
)

router = APIRouter(prefix="/api", tags=["AeroShield API"])

CITY_QUERY_PATTERN = re.compile(r"^[a-zA-Z0-9\s,.\-()'’]{2,80}$")


def get_aq_engine(request: Request) -> AirQualityEngine:
    return request.app.state.aq_engine


def get_gemini_service(request: Request) -> GeminiAirQualityService:
    return request.app.state.gemini_service


def get_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    return request.app.state.rate_limiter


async def enforce_rate_limit(
    request: Request,
    response: Response,
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> None:
    """Protect AI and upstream endpoints from abuse via sliding-window per-IP rate limiting."""
    client_ip = extract_client_ip(request)
    allowed, retry_after = await limiter.check(client_ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Please pause briefly before sending another request.",
            headers={"Retry-After": str(retry_after)},
        )
    response.headers["X-RateLimit-Policy"] = f"{limiter.max_requests};w={limiter.window_seconds}"


@router.get("/health")
async def health_check(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Render health-check endpoint returning non-sensitive readiness status."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "model": settings.gemini_model,
        "gemini_configured": _is_usable_api_key(settings.gemini_api_key),
    }


@router.get("/presets", response_model=list[CityPreset])
async def list_presets() -> list[CityPreset]:
    """Return curated winter-smog city presets for instant testing."""
    return get_city_presets()


@router.get("/air-quality", response_model=AirQualitySnapshot)
async def fetch_air_quality(
    city: str = Query(default="New Delhi", min_length=2, max_length=80),
    aq_engine: AirQualityEngine = Depends(get_aq_engine),
) -> AirQualitySnapshot:
    """Fetch hyperlocal air quality, hourly curve, and winter thermal inversion status."""
    cleaned_city = " ".join(city.strip().split())
    if not CITY_QUERY_PATTERN.match(cleaned_city):
        raise HTTPException(
            status_code=422,
            detail="City parameter must be 2–80 valid location characters.",
        )
    return await aq_engine.get_snapshot(cleaned_city)


@router.post("/plan", response_model=TailoredPlanResponse, dependencies=[Depends(enforce_rate_limit)])
async def create_tailored_plan(
    profile: HouseholdProfile,
    aq_engine: AirQualityEngine = Depends(get_aq_engine),
    gemini_service: GeminiAirQualityService = Depends(get_gemini_service),
) -> TailoredPlanResponse:
    """Generate a personalized winter smog plan, indoor hacks, and direct choice impact breakdown."""
    if detect_prompt_injection(profile.lifestyle_notes):
        raise HTTPException(
            status_code=400,
            detail="Lifestyle notes appear to contain disallowed script or instruction-override syntax.",
        )
    snapshot = await aq_engine.get_snapshot(profile.city)
    return await gemini_service.generate_plan(profile, snapshot)


@router.post("/impact/simulate", response_model=ImpactSimulationResponse)
async def simulate_impact(req: ImpactSimulationRequest) -> ImpactSimulationResponse:
    """Deterministically recalculate household and community impact for toggled actions."""
    options = build_action_options(req.profile, req.outdoor_pm2_5)
    return calculate_impact(
        profile=req.profile,
        outdoor_pm2_5=req.outdoor_pm2_5,
        options=options,
        selected_ids=req.selected_choice_ids,
        community_households=req.community_households,
    )


@router.post("/chat", response_model=ChatMessageResponse, dependencies=[Depends(enforce_rate_limit)])
async def chat_followup(
    req: ChatMessageRequest,
    aq_engine: AirQualityEngine = Depends(get_aq_engine),
    gemini_service: GeminiAirQualityService = Depends(get_gemini_service),
) -> ChatMessageResponse:
    """Answer contextual follow-up questions tailored to current city AQI and household setup."""
    if detect_prompt_injection(req.question) or detect_prompt_injection(req.profile.lifestyle_notes):
        raise HTTPException(
            status_code=400,
            detail="Input contains disallowed instruction-override or script patterns.",
        )
    snapshot = await aq_engine.get_snapshot(req.profile.city)
    return await gemini_service.answer_followup(req, snapshot)
