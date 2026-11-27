# AeroShield — Urban Air Quality & Winter Smog Assistant

> **Challenge Vertical:** `[Challenge 6] Urban Air Quality Assistant`
> **Target Persona:** Urban families (children, seniors, respiratory-sensitive households) and neighborhood communities navigating severe winter smog and thermal inversions.

AeroShield is a GenAI-powered assistant built with **FastAPI**, **Google Gemini 2.5 Flash**, and **live Open-Meteo hyperlocal air quality & meteorology data**. It delivers tailored **low-emission daily routines**, **budget-matched indoor air quality (IAQ) hacks**, and **sustainable lifestyle & community alternatives**, while quantitatively explaining the **direct health and emissions impact** of every choice.

---

## 1. Chosen Vertical & Problem Statement Alignment

Winter smog in urban basins (such as New Delhi, Lahore, Beijing, Milan, Warsaw, and Salt Lake City) is driven by **cold-air thermal inversions** that cap tailpipe exhaust, residential heating smoke, and cooking aerosols close to street level. Generic AQI numbers (`"AQI 185"`) leave families asking *what to actually do hour by hour* and *whether small household swaps make a measurable difference*.

AeroShield solves this specifically for **families and neighborhood communities** across four core pillars:

1. **Hyperlocal Winter Inversion & Ventilation Timing:** Fetches live PM2.5, PM10, US/EU AQI, NO2, CO, temperature, relative humidity, and wind speed (`Open-Meteo`), classifies thermal inversion stagnation risk, and identifies the exact **lowest-PM2.5 2-hour window** in the next 24 hours for safe cross-ventilation.
2. **Low-Emission Daily Routines:** Generates a chronological morning-to-sleep schedule aligned with diurnal smog spikes, school/work commute modes, and respiratory risk tiers.
3. **Practical Indoor Air Quality Hacks:** Adapts recommendations strictly to budget and home setup — from **zero-cost** clean-air room consolidation, wet mopping, and damp-towel draft sealing to **DIY Corsi-Rosenthal MERV-13 box-fan filters (~$35)** and H13 HEPA optimization.
4. **Sustainable Alternatives & Direct Impact Simulator:** Quantifies *before vs. after* indoor PM2.5 (`µg/m³`), family respiratory dose avoided (`µg/day`), and weekly `CO₂e` / `PM2.5` emissions avoided across **1 family up to 500 neighborhood households**.

---

## 2. Approach and Logic

AeroShield uses a **Hybrid Neuro-Symbolic Architecture** so numbers are never hallucinated by an LLM while natural-language guidance remains hyper-personalized:

1. **Deterministic Environmental & Physics Layer (`app/services/air_quality_engine.py`)**
   - Geocodes any city and fetches air quality + winter meteorology concurrently (`asyncio.gather`).
   - Computes US EPA 2024 PM2.5-to-AQI breakpoints, **Winter Inversion Risk** (`Low` → `Severe Stagnation` based on calm wind `< 6–10 km/h`, cool surface air, and humidity), dominant particulate ratio (`PM2.5 / PM10`), **Best 2-Hour Ventilation Window**, and a **Vulnerability-Adjusted Household Risk Tier** (`Low`, `Elevated`, `High`, `Critical`).
   - Falls back cleanly to curated regional diurnal winter curves if external APIs are temporarily unreachable.

2. **Deterministic Mass-Balance Impact Engine (`app/services/impact_calculator.py`)**
   - Estimates current baseline indoor PM2.5 using building envelope infiltration factors (`drafty: 0.78`, `average: 0.62`, `well_sealed: 0.45`), indoor combustion additions (biomass/gas/electric cooking, wood/gas/electric heating, incense/candles), and active filtration attenuation.
   - Applies multiplicative mitigation factors across toggleable household interventions so projected indoor PM2.5 stays bounded and physically realistic.
   - Computes daily inhaled PM2.5 avoided across all family members and scales weekly `CO₂e` / `PM2.5` emission reductions across community sizes (`1`, `25`, `100`, or `500` households).

3. **GenAI Synthesis Layer (`app/services/gemini_assistant.py`)**
   - Invokes **`gemini-2.5-flash`** via async REST (`x-goog-api-key` header) with `systemInstruction`, `thinkingConfig` (`thinkingBudget: 512` for structured planning, `0` for rapid Q&A), and strict OpenAPI `responseSchema` (`responseMimeType: "application/json"`).
   - Caches plans in a `TTLCache` keyed by SHA-256 hash of `(city, PM2.5 10-µg/m³ bucket, inversion state, household profile)` to eliminate redundant token usage.
   - Automatically degrades to a rich **deterministic advisory generator** if `GEMINI_API_KEY` is absent or upstream rate limits occur, reporting `generation_mode` transparently.

---

## 3. How the Solution Works

```text
User Profile & City
       │
       ├──► AirQualityEngine (Open-Meteo Geo + AQ + Weather in parallel, 10m TTL Cache)
       │         └─► Inversion Risk + 24h Curve + Best Ventilation Window
       │
       ├──► ImpactCalculator (Infiltration + Combustion + Commute Math)
       │         └─► Baseline vs. Projected Indoor PM2.5 + Family µg/day + Community CO2e
       │
       └──► GeminiAirQualityService (Gemini 2.5 Flash Structured JSON, 15m TTL Cache)
                 └─► Routines + IAQ Hacks + Sustainable Swaps + Contextual Q&A
```

### Key API Endpoints

- `GET /` — Accessible web interface (`static/index.html`)
- `GET /api/health` — Render health check (`status`, `model`, `gemini_configured`)
- `GET /api/presets` — Curated winter-smog test cities
- `GET /api/air-quality?city=...` — Live air quality, inversion risk, and 24-hour curve
- `POST /api/plan` — Complete personalized plan + quantified impact breakdown
- `POST /api/impact/simulate` — Instant deterministic What-If recalculation
- `POST /api/chat` — Context-aware follow-up assistant

---

## 4. Assumptions Made

1. **Indoor Exposure Model:** Baseline indoor PM2.5 estimates use steady-state residential infiltration coefficients (`0.45–0.78`) plus representative indoor source increments (gas cooking without hood `+22 µg/m³`, biomass `+65 µg/m³`, solid-fuel indoor heating `+45 µg/m³`). Actual concentrations vary with room volume and air exchange rates.
2. **Respiratory Dose Calculation:** Daily inhaled PM2.5 avoided assumes ~16 hours indoors at light/resting ventilation (~`9.5 m³/day` per household member).
3. **Commute Emission Factors:** Fuel car savings assume `0.192 kg CO₂e/km` and `0.032 g PM2.5/km` across 3 shifted commute days/week; actual vehicle fleets vary by engine standard.
4. **Medical Scope:** Guidance aligns with environmental exposure science and WHO `15 µg/m³` 24-hour PM2.5 guidelines; it does **not** diagnose or treat medical conditions.
5. **Offline Resilience:** When Open-Meteo is unreachable, AeroShield uses representative winter diurnal curves rather than failing.

---

## 5. Evaluation Parameter Alignment

- **Code Quality:** Layered FastAPI architecture (`config`, `models`, `services`, `api`), strict Pydantic v2 schemas, complete type hints, modular ES6 frontend (`impactMath.js`, `api.js`, `render.js`, `app.js`), zero duplicated math.
- **Security:** `GEMINI_API_KEY` sent strictly via `x-goog-api-key` header (never URLs or logs), secret scrubbing, heuristic prompt-injection & XSS detection, XML data delimiters (`<user_question>`, `<lifestyle_notes>`), per-IP sliding-window rate limiter (`429` + `Retry-After`), 64 KB body-size limit (`413`), strict CSP (`default-src 'self'`, zero inline scripts, zero `innerHTML`), and production OpenAPI docs disabled.
- **Efficiency:** Async connection pooling (`httpx.AsyncClient`), concurrent Open-Meteo calls via `asyncio.gather`, 2-tier `TTLCache` (10m AQ + 15m Gemini plan), zero frontend build bloat (< 200 KB repo size, far under the 10 MB limit).
- **Testing:** Automated backend `pytest` suite (`tests/test_impact_calculator.py`, `tests/test_air_quality_engine.py`, `tests/test_security.py`, `tests/test_api_and_a11y.py`) + Node.js frontend unit tests (`tests/frontend.test.mjs`).
- **Accessibility:** WCAG 2.2 AA/AAA-ready semantic HTML5, skip-to-content link, `aria-live="polite"` announcements, arrow-key accessible tabs, explicit `<label>` + `<fieldset>` groups, native `<progress>` meters, SVG `<title>`/`<desc>` + toggleable hourly data table, High-Contrast & Larger Text toggles, `prefers-reduced-motion`, and print stylesheet.

---

## 6. Local Setup & Render Deployment

### Run Locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Add your Gemini 2.5 Flash API key inside .env: GEMINI_API_KEY=...

python run.py
# Open http://localhost:8000
```

### Run Automated Tests

```bash
pytest -v
node --test tests/frontend.test.mjs
```

### Deploy on Render (One-Click Blueprint or Web Service)

1. Push this repository (single `main` branch, public, `< 10 MB`) to GitHub.
2. On [Render](https://render.com), click **New → Blueprint** (uses `render.yaml`) or **New → Web Service**:
   - **Runtime:** Python (`PYTHON_VERSION=3.12.8`)
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (Render's default `gunicorn app:app` is also supported automatically via `gunicorn.conf.py` + `app/__init__.py`)
   - **Health Check Path:** `/api/health`
3. Add Environment Variable:
   - `GEMINI_API_KEY` = your Gemini 2.5 Flash API key
   - `GEMINI_MODEL` = `gemini-2.5-flash`
   - `APP_ENV` = `production`
4. Deploy — Render automatically routes traffic to `$PORT` and marks `/api/health` healthy.
