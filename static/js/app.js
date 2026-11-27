/**
 * Main controller wiring profile state, accessibility controls, interactive simulation, and API calls.
 */

import {
  askChatFollowup,
  fetchAirQuality,
  fetchPresets,
  generatePlan,
} from "./api.js";
import { simulateClientImpact } from "./impactMath.js";
import {
  applyRiskBadge,
  renderAirQualitySnapshot,
  renderChatResponse,
  renderChoiceChecklist,
  renderImpactMetrics,
  renderPlaybookTabs,
  renderPresets,
} from "./render.js";

const STORAGE_KEY = "aeroshield_profile_v1";

const state = {
  currentSnapshot: null,
  currentPlan: null,
  selectedChoiceIds: [],
  communityHouseholds: 100,
};

function announce(message) {
  const region = document.getElementById("live-status");
  if (region) {
    region.textContent = "";
    window.setTimeout(() => {
      region.textContent = message;
    }, 30);
  }
}

function showError(message) {
  const banner = document.getElementById("error-banner");
  if (!message) {
    banner.textContent = "";
    banner.classList.add("hidden");
    return;
  }
  banner.textContent = message;
  banner.classList.remove("hidden");
}

function setLoading(isLoading) {
  const genBtn = document.getElementById("generate-btn");
  const aqBtn = document.getElementById("refresh-aq-btn");
  const loader = document.getElementById("loading-indicator");
  genBtn.disabled = isLoading;
  aqBtn.disabled = isLoading;
  loader.classList.toggle("hidden", !isLoading);
}

function readProfileFromForm() {
  const form = document.getElementById("profile-form");
  const fd = new FormData(form);
  return {
    city: String(fd.get("city") || "New Delhi").trim(),
    household_size: Number(fd.get("household_size") || 4),
    children_count: Number(fd.get("children_count") || 0),
    seniors_count: Number(fd.get("seniors_count") || 0),
    has_respiratory_sensitivity: document.getElementById("respiratory-check").checked,
    commute_mode: String(fd.get("commute_mode") || "car_fuel"),
    daily_commute_km: Number(fd.get("daily_commute_km") || 0),
    heating_mode: String(fd.get("heating_mode") || "gas_heater"),
    cooking_mode: String(fd.get("cooking_mode") || "gas_unvented"),
    purifier_status: String(fd.get("purifier_status") || "none"),
    home_seal_quality: String(fd.get("home_seal_quality") || "average"),
    budget_tier: String(fd.get("budget_tier") || "low_budget"),
    uses_incense_or_candles: document.getElementById("incense-check").checked,
    lifestyle_notes: String(fd.get("lifestyle_notes") || "").trim(),
  };
}

function persistProfile(profile) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(profile));
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

function restoreProfile() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    const map = {
      "city-input": saved.city,
      "household-size": saved.household_size,
      "children-count": saved.children_count,
      "seniors-count": saved.seniors_count,
      "commute-mode": saved.commute_mode,
      "commute-km": saved.daily_commute_km,
      "heating-mode": saved.heating_mode,
      "cooking-mode": saved.cooking_mode,
      "purifier-status": saved.purifier_status,
      "home-seal": saved.home_seal_quality,
      "budget-tier": saved.budget_tier,
      "lifestyle-notes": saved.lifestyle_notes,
    };
    for (const [id, val] of Object.entries(map)) {
      const node = document.getElementById(id);
      if (node && val !== undefined && val !== null && val !== "") {
        node.value = String(val);
      }
    }
    if (typeof saved.has_respiratory_sensitivity === "boolean") {
      document.getElementById("respiratory-check").checked = saved.has_respiratory_sensitivity;
    }
    if (typeof saved.uses_incense_or_candles === "boolean") {
      document.getElementById("incense-check").checked = saved.uses_incense_or_candles;
    }
  } catch {
    // Ignore malformed saved state.
  }
}

function recalculateSimulatorView() {
  if (!state.currentPlan) return;
  const profile = readProfileFromForm();
  const sim = simulateClientImpact({
    baselineIndoorPm25: state.currentPlan.impact_breakdown.baseline_indoor_pm2_5,
    householdSize: profile.household_size,
    options: state.currentPlan.interactive_choices,
    selectedIds: state.selectedChoiceIds,
    communityHouseholds: state.communityHouseholds,
  });

  const summary = state.selectedChoiceIds.length > 0
    ? `Selecting ${state.selectedChoiceIds.length} actions cuts estimated indoor PM2.5 from ` +
      `${sim.baselineIndoorPm25} to ${sim.projectedIndoorPm25} µg/m³ (-${sim.reductionPct}%), ` +
      `preventing ${sim.dailyAvoidedUg} µg/day inhaled across your home and saving ${sim.communityCo2e.toLocaleString()} kg CO₂e/week ` +
      `if ${state.communityHouseholds} neighborhood households adopt the same swaps.`
    : `No interventions active — estimated indoor PM2.5 remains ${sim.baselineIndoorPm25} µg/m³. Check options below to test reductions.`;

  renderImpactMetrics(sim, state.communityHouseholds, summary);
}

async function handleGeneratePlan() {
  showError("");
  const profile = readProfileFromForm();
  if (profile.city.length < 2) {
    showError("Please enter a valid city name (at least 2 characters).");
    document.getElementById("city-input").focus();
    return;
  }
  persistProfile(profile);
  setLoading(true);
  announce(`Generating tailored smog action plan for ${profile.city}`);

  try {
    const plan = await generatePlan(profile);
    state.currentPlan = plan;
    state.currentSnapshot = plan.air_quality;
    state.selectedChoiceIds = plan.interactive_choices
      .filter((c) => c.enabled_by_default)
      .map((c) => c.id);

    renderAirQualitySnapshot(plan.air_quality);
    applyRiskBadge(
      document.getElementById("household-risk-badge"),
      "Household Risk",
      plan.household_risk_tier
    );

    const genBadge = document.getElementById("generation-badge");
    genBadge.textContent = plan.generation_mode === "gemini-2.5-flash"
      ? `Gemini 2.5 Flash • ${plan.latency_ms}ms`
      : `Smart Rules Mode • ${plan.latency_ms}ms`;

    document.getElementById("executive-summary").textContent = plan.executive_summary;
    document.getElementById("safety-disclaimer").textContent = plan.safety_disclaimer;

    renderChoiceChecklist(
      document.getElementById("choice-checklist"),
      plan.interactive_choices,
      state.selectedChoiceIds,
      (choiceId, checked) => {
        if (checked && !state.selectedChoiceIds.includes(choiceId)) {
          state.selectedChoiceIds.push(choiceId);
        } else if (!checked) {
          state.selectedChoiceIds = state.selectedChoiceIds.filter((id) => id !== choiceId);
        }
        recalculateSimulatorView();
        announce("Updated direct impact simulation.");
      }
    );

    recalculateSimulatorView();
    renderPlaybookTabs(plan);
    announce(
      `Plan ready for ${plan.air_quality.city_resolved}. US AQI is ${plan.air_quality.us_aqi}, household risk is ${plan.household_risk_tier}.`
    );
  } catch (err) {
    showError(err instanceof Error ? err.message : "Could not generate plan.");
  } finally {
    setLoading(false);
  }
}

async function handleCheckAirOnly() {
  showError("");
  const city = document.getElementById("city-input").value.trim();
  if (city.length < 2) {
    showError("Please enter a valid city name.");
    return;
  }
  setLoading(true);
  try {
    const aq = await fetchAirQuality(city);
    state.currentSnapshot = aq;
    renderAirQualitySnapshot(aq);
    announce(`Updated live air quality for ${aq.city_resolved}: US AQI ${aq.us_aqi}.`);
  } catch (err) {
    showError(err instanceof Error ? err.message : "Could not fetch air quality.");
  } finally {
    setLoading(false);
  }
}

function setupTabs() {
  const tabButtons = Array.from(document.querySelectorAll('[role="tab"]'));
  function activateTab(targetBtn) {
    for (const btn of tabButtons) {
      const selected = btn === targetBtn;
      btn.setAttribute("aria-selected", String(selected));
      btn.tabIndex = selected ? 0 : -1;
      const panel = document.getElementById(btn.getAttribute("aria-controls"));
      if (panel) panel.classList.toggle("hidden", !selected);
    }
  }

  tabButtons.forEach((btn, idx) => {
    btn.addEventListener("click", () => activateTab(btn));
    btn.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabButtons.length;
      if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabButtons.length) % tabButtons.length;
      if (e.key === "Home") nextIdx = 0;
      if (e.key === "End") nextIdx = tabButtons.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        tabButtons[nextIdx].focus();
        activateTab(tabButtons[nextIdx]);
      }
    });
  });
}

function setupAccessibilityToggles() {
  const contrastBtn = document.getElementById("toggle-contrast");
  contrastBtn.addEventListener("click", () => {
    const enabled = document.documentElement.getAttribute("data-theme") === "high-contrast";
    if (enabled) {
      document.documentElement.removeAttribute("data-theme");
      contrastBtn.setAttribute("aria-pressed", "false");
    } else {
      document.documentElement.setAttribute("data-theme", "high-contrast");
      contrastBtn.setAttribute("aria-pressed", "true");
    }
  });

  const textBtn = document.getElementById("toggle-text-size");
  textBtn.addEventListener("click", () => {
    const large = document.documentElement.getAttribute("data-text-scale") === "large";
    if (large) {
      document.documentElement.removeAttribute("data-text-scale");
      textBtn.setAttribute("aria-pressed", "false");
    } else {
      document.documentElement.setAttribute("data-text-scale", "large");
      textBtn.setAttribute("aria-pressed", "true");
    }
  });

  document.getElementById("print-plan-btn").addEventListener("click", () => window.print());

  const tableToggle = document.getElementById("toggle-hourly-table");
  const tableBox = document.getElementById("hourly-table-container");
  tableToggle.addEventListener("click", () => {
    const expanded = tableToggle.getAttribute("aria-expanded") === "true";
    tableToggle.setAttribute("aria-expanded", String(!expanded));
    tableBox.classList.toggle("hidden", expanded);
    tableToggle.textContent = expanded ? "Show Hourly Data Table" : "Hide Hourly Data Table";
  });
}

function setupChatForm() {
  const chatInput = document.getElementById("chat-input");
  const chatForm = document.getElementById("chat-form");
  const chatHost = document.getElementById("chat-response-host");
  const submitBtn = document.getElementById("chat-submit-btn");

  document.querySelectorAll(".chip-btn").forEach((chip) => {
    chip.addEventListener("click", () => {
      chatInput.value = chip.getAttribute("data-question") || "";
      chatInput.focus();
    });
  });

  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError("");
    const question = chatInput.value.trim();
    if (question.length < 3) {
      showError("Please enter a question of at least 3 characters.");
      chatInput.focus();
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "Thinking...";
    try {
      const profile = readProfileFromForm();
      const snap = state.currentSnapshot;
      const summary = snap
        ? `${snap.city_resolved} AQI ${snap.us_aqi}, PM2.5 ${snap.pm2_5}`
        : "";
      const answer = await askChatFollowup({
        question,
        profile,
        air_quality_summary: summary,
      });
      renderChatResponse(chatHost, answer);
      announce("Assistant response ready.");
    } catch (err) {
      showError(err instanceof Error ? err.message : "Could not answer question.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Ask Assistant";
    }
  });
}

async function init() {
  restoreProfile();
  setupTabs();
  setupAccessibilityToggles();
  setupChatForm();

  document.getElementById("profile-form").addEventListener("submit", (e) => {
    e.preventDefault();
    handleGeneratePlan();
  });
  document.getElementById("refresh-aq-btn").addEventListener("click", handleCheckAirOnly);
  document.getElementById("community-scale").addEventListener("change", (e) => {
    state.communityHouseholds = Number(e.target.value || 100);
    recalculateSimulatorView();
  });

  try {
    const presets = await fetchPresets();
    renderPresets(document.getElementById("preset-buttons"), presets, (city) => {
      document.getElementById("city-input").value = city;
      handleGeneratePlan();
    });
  } catch {
    // Non-blocking if presets fail to load.
  }

  await handleGeneratePlan();
}

document.addEventListener("DOMContentLoaded", init);
