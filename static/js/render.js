/**
 * XSS-safe DOM rendering helpers (strictly createElement + textContent; zero innerHTML).
 */

import {
  computeBarPercent,
  formatHourlySvgPoints,
  getAqiSeverityTone,
} from "./impactMath.js";

const SVG_NS = "http://www.w3.org/2000/svg";

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== "") node.textContent = text;
  return node;
}

function svgEl(tag, attrs = {}, text = "") {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, val] of Object.entries(attrs)) {
    node.setAttribute(key, String(val));
  }
  if (text !== "") node.textContent = text;
  return node;
}

export function clearNode(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

export function applyRiskBadge(badgeEl, label, tierText) {
  badgeEl.textContent = `${label}: ${tierText}`;
  badgeEl.className = "badge";
  const lower = String(tierText).toLowerCase();
  if (lower.includes("critical") || lower.includes("severe") || lower.includes("unhealthy")) {
    badgeEl.classList.add("badge-danger");
  } else if (lower.includes("high") || lower.includes("elevated") || lower.includes("moderate")) {
    badgeEl.classList.add("badge-warning");
  } else {
    badgeEl.classList.add("badge-safe");
  }
}

export function renderPresets(container, presets, onSelect) {
  clearNode(container);
  for (const preset of presets) {
    const btn = el("button", "preset-btn", `${preset.city} (~${Math.round(preset.typical_winter_pm25)} µg/m³)`);
    btn.type = "button";
    btn.title = preset.description;
    btn.addEventListener("click", () => onSelect(preset.city));
    container.appendChild(btn);
  }
}

export function renderAirQualitySnapshot(aq) {
  document.getElementById("aq-location-meta").textContent =
    `${aq.city_resolved}${aq.country ? `, ${aq.country}` : ""} • Dominant source: ${aq.dominant_source_hint}`;

  const sourceBadge = document.getElementById("data-source-badge");
  sourceBadge.textContent = aq.data_source === "open-meteo-live"
    ? (aq.cached ? "Live Open-Meteo (Cached)" : "Live Open-Meteo")
    : "Regional Winter Baseline";

  document.getElementById("metric-aqi").textContent = String(aq.us_aqi);
  const aqiCatEl = document.getElementById("metric-aqi-cat");
  aqiCatEl.textContent = `${aq.aqi_category} (EU AQI ${aq.european_aqi})`;
  aqiCatEl.className = `metric-sub badge badge-${getAqiSeverityTone(aq.us_aqi)}`;

  document.getElementById("metric-pm25").textContent = `${aq.pm2_5} µg/m³`;
  document.getElementById("metric-inversion").textContent = aq.inversion_risk;
  document.getElementById("metric-wind").textContent =
    `Wind ${aq.wind_speed_kmh} km/h • ${aq.temperature_c}°C • ${aq.relative_humidity_pct}% RH`;

  const vent = aq.best_ventilation_window;
  document.getElementById("metric-vent-window").textContent = `${vent.start_hour} – ${vent.end_hour}`;
  document.getElementById("metric-vent-min").textContent = `Dips to ~${vent.min_pm2_5} µg/m³`;

  document.getElementById("inversion-explanation").textContent = `Inversion physics: ${aq.inversion_explanation}`;
  document.getElementById("ventilation-guidance").textContent = `Ventilation timing: ${vent.guidance}`;

  renderHourlyChart(
    document.getElementById("chart-container"),
    aq.hourly_forecast,
    vent
  );
  renderHourlyTable(
    document.getElementById("hourly-table-container"),
    aq.hourly_forecast
  );
}

function renderHourlyChart(host, hourlyForecast, ventWindow) {
  clearNode(host);
  const width = 760;
  const height = 210;
  const pad = 34;
  const { pointsAttr, maxVal, coords } = formatHourlySvgPoints(hourlyForecast, width, height, pad);

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-labelledby": "chart-title chart-svg-desc",
  });
  svg.appendChild(svgEl("title", {}, "24-hour PM2.5 pollution curve"));
  svg.appendChild(
    svgEl(
      "desc",
      { id: "chart-svg-desc" },
      `24-hour PM2.5 curve peaking at ${ventWindow.peak_pm2_5} micrograms per cubic meter, with safest ventilation from ${ventWindow.start_hour} to ${ventWindow.end_hour}.`
    )
  );

  // WHO 15 ug/m3 guideline line
  const innerH = height - pad * 2;
  const whoY = pad + innerH - (Math.min(15, maxVal) / maxVal) * innerH;
  svg.appendChild(
    svgEl("line", {
      x1: pad,
      y1: whoY.toFixed(1),
      x2: width - pad,
      y2: whoY.toFixed(1),
      stroke: "#047857",
      "stroke-dasharray": "5 4",
      "stroke-width": "1.5",
    })
  );
  svg.appendChild(
    svgEl(
      "text",
      { x: pad + 4, y: Math.max(14, whoY - 4).toFixed(1), fill: "#047857", "font-size": "11", "font-weight": "700" },
      "WHO 24h Guideline (15 µg/m³)"
    )
  );

  // Highlight safest ventilation window markers
  const ventMatches = coords.filter(
    (c) => c.hour_label === ventWindow.start_hour || c.hour_label === ventWindow.end_hour
  );
  if (ventMatches.length >= 2) {
    const xStart = Math.min(ventMatches[0].x, ventMatches[1].x);
    const xEnd = Math.max(ventMatches[0].x, ventMatches[1].x);
    svg.appendChild(
      svgEl("rect", {
        x: xStart,
        y: pad,
        width: Math.max(18, xEnd - xStart),
        height: innerH,
        fill: "#047857",
        opacity: "0.14",
        rx: "4",
      })
    );
  }

  if (pointsAttr) {
    svg.appendChild(
      svgEl("polyline", {
        fill: "none",
        stroke: "#0f766e",
        "stroke-width": "3",
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        points: pointsAttr,
      })
    );
  }

  coords.forEach((pt, idx) => {
    if (idx % 4 === 0 || idx === coords.length - 1) {
      svg.appendChild(
        svgEl(
          "text",
          { x: pt.x, y: height - 8, "text-anchor": "middle", fill: "currentColor", "font-size": "11" },
          pt.hour_label
        )
      );
    }
    const dot = svgEl("circle", {
      cx: pt.x,
      cy: pt.y,
      r: pt.hour_label === ventWindow.start_hour ? "5" : "3.2",
      fill: pt.hour_label === ventWindow.start_hour ? "#047857" : "#0f766e",
    });
    dot.appendChild(svgEl("title", {}, `${pt.hour_label}: ${pt.pm2_5} µg/m³ PM2.5`));
    svg.appendChild(dot);
  });

  host.appendChild(svg);
}

function renderHourlyTable(container, hourlyForecast) {
  clearNode(container);
  const table = el("table", "data-table");
  const thead = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const label of ["Hour", "PM2.5 (µg/m³)", "PM10 (µg/m³)", "US AQI", "Wind (km/h)"]) {
    headRow.appendChild(el("th", "", label));
  }
  thead.appendChild(headRow);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const pt of hourlyForecast) {
    const tr = document.createElement("tr");
    tr.appendChild(el("td", "", pt.hour_label));
    tr.appendChild(el("td", "", String(pt.pm2_5)));
    tr.appendChild(el("td", "", String(pt.pm10)));
    tr.appendChild(el("td", "", String(pt.us_aqi)));
    tr.appendChild(el("td", "", pt.wind_speed_kmh !== null && pt.wind_speed_kmh !== undefined ? String(pt.wind_speed_kmh) : "--"));
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  container.appendChild(table);
}

export function renderImpactMetrics(metrics, communityHouseholds, summaryText) {
  const maxRef = Math.max(80, metrics.baselineIndoorPm25 * 1.15);
  document.getElementById("impact-baseline-val").textContent = `${metrics.baselineIndoorPm25} µg/m³`;
  document.getElementById("impact-projected-val").textContent = `${metrics.projectedIndoorPm25} µg/m³`;
  const basePct = computeBarPercent(metrics.baselineIndoorPm25, maxRef);
  const projPct = computeBarPercent(metrics.projectedIndoorPm25, maxRef);
  const baseBar = document.getElementById("impact-baseline-bar");
  const projBar = document.getElementById("impact-projected-bar");
  baseBar.value = basePct;
  baseBar.textContent = `${metrics.baselineIndoorPm25} µg/m³`;
  projBar.value = projPct;
  projBar.textContent = `${metrics.projectedIndoorPm25} µg/m³`;

  document.getElementById("kpi-reduction-pct").textContent = `-${metrics.reductionPct}%`;
  document.getElementById("kpi-inhaled-ug").textContent = `${metrics.dailyAvoidedUg} µg/day`;
  document.getElementById("kpi-co2-week").textContent = `${metrics.weeklyCo2e} kg CO₂e`;
  document.getElementById("kpi-community-co2").textContent =
    `${metrics.communityCo2e.toLocaleString()} kg (${communityHouseholds} homes)`;
  document.getElementById("impact-plain-summary").textContent = summaryText;
}

export function renderChoiceChecklist(container, options, selectedIds, onToggle) {
  clearNode(container);
  const selectedSet = new Set(selectedIds);
  for (const opt of options) {
    const row = el("label", "choice-item");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = selectedSet.has(opt.id);
    checkbox.value = opt.id;
    checkbox.addEventListener("change", () => onToggle(opt.id, checkbox.checked));

    const body = el("div");
    const title = el("strong", "", opt.label);
    const meta = el(
      "span",
      "choice-meta",
      `Indoor drop: ~${Math.round(opt.indoor_pm25_reduction_factor * 100)}% • ` +
      `Saves ${opt.weekly_co2e_saved_kg} kg CO₂e/wk — ${opt.explanation}`
    );
    body.appendChild(title);
    body.appendChild(meta);
    row.appendChild(checkbox);
    row.appendChild(body);
    container.appendChild(row);
  }
}

export function renderPlaybookTabs(plan) {
  const routinesPanel = document.getElementById("panel-routines");
  clearNode(routinesPanel);
  const routineGrid = el("div", "cards-grid");
  for (const slot of plan.daily_routines) {
    const card = el("article", "action-card");
    card.appendChild(el("span", "action-time", slot.time_window));
    card.appendChild(el("h3", "", slot.title));
    card.appendChild(el("p", "", slot.action));
    card.appendChild(el("p", "muted", `Why: ${slot.why_it_matters}`));
    card.appendChild(el("span", "action-impact-pill", `Impact: ${slot.direct_impact_label}`));
    routineGrid.appendChild(card);
  }
  routinesPanel.appendChild(routineGrid);

  const indoorPanel = document.getElementById("panel-indoor");
  clearNode(indoorPanel);
  const indoorGrid = el("div", "cards-grid");
  for (const hack of plan.indoor_hacks) {
    const card = el("article", "action-card");
    const top = el("div", "action-card-top");
    top.appendChild(el("h3", "", hack.title));
    top.appendChild(el("span", "badge badge-neutral", hack.difficulty));
    card.appendChild(top);

    const ol = el("ol", "step-list");
    for (const step of hack.steps) {
      ol.appendChild(el("li", "", step));
    }
    card.appendChild(ol);
    card.appendChild(
      el(
        "span",
        "action-impact-pill",
        `-${hack.expected_pm25_reduction_pct}% PM2.5 • ${hack.direct_impact_explanation}`
      )
    );
    indoorGrid.appendChild(card);
  }
  indoorPanel.appendChild(indoorGrid);

  const sustPanel = document.getElementById("panel-sustainable");
  clearNode(sustPanel);
  const sustGrid = el("div", "cards-grid");
  for (const alt of plan.sustainable_alternatives) {
    const card = el("article", "action-card");
    card.appendChild(el("span", "action-time", `Replace: ${alt.current_habit}`));
    card.appendChild(el("h3", "", alt.sustainable_swap));
    card.appendChild(el("p", "", alt.direct_impact_explanation));
    card.appendChild(
      el(
        "span",
        "action-impact-pill",
        `Saves ${alt.co2e_saved_kg_per_week} kg CO₂e & ${alt.pm25_avoided_g_per_week} g PM2.5 / week`
      )
    );
    sustGrid.appendChild(card);
  }
  sustPanel.appendChild(sustGrid);

  const commBox = el("div", "community-block");
  commBox.appendChild(el("h3", "", "Community & Neighborhood Multiplier Actions"));
  const ul = el("ul", "step-list");
  for (const item of plan.community_actions) {
    ul.appendChild(el("li", "", item));
  }
  commBox.appendChild(ul);
  sustPanel.appendChild(commBox);
}

export function renderChatResponse(container, data) {
  clearNode(container);
  container.classList.remove("hidden");
  container.appendChild(el("h3", "", `Assistant Guidance (${data.generation_mode})`));
  container.appendChild(el("p", "", data.answer));

  const ul = el("ul", "step-list");
  for (const item of data.key_takeaways) {
    ul.appendChild(el("li", "", item));
  }
  container.appendChild(ul);
  container.appendChild(el("p", "action-impact-pill", `Direct impact: ${data.direct_impact_note}`));
}
