/**
 * Pure deterministic impact & chart scaling helpers shared with frontend unit tests.
 */

export function computeBarPercent(pm25, maxReference = 200) {
  const safeVal = Math.max(0, Number(pm25) || 0);
  const scale = Math.max(50, Number(maxReference) || 200);
  return Math.min(100, Math.round((safeVal / scale) * 100));
}

export function simulateClientImpact({
  baselineIndoorPm25,
  householdSize,
  options,
  selectedIds,
  communityHouseholds,
}) {
  const baseline = Math.max(3, Number(baselineIndoorPm25) || 3);
  const members = Math.max(1, Number(householdSize) || 1);
  const scale = Math.max(1, Number(communityHouseholds) || 1);
  const activeSet = new Set(selectedIds);

  let remainingFraction = 1;
  let weeklyCo2e = 0;
  let weeklyPm25G = 0;

  for (const opt of options) {
    if (activeSet.has(opt.id)) {
      remainingFraction *= 1 - Math.max(0, Math.min(0.95, Number(opt.indoor_pm25_reduction_factor) || 0));
      weeklyCo2e += Number(opt.weekly_co2e_saved_kg) || 0;
      weeklyPm25G += Number(opt.weekly_pm25_avoided_g) || 0;
    }
  }

  const projected = Math.max(3, Number((baseline * remainingFraction).toFixed(1)));
  const reductionPct = Number(Math.max(0, ((baseline - projected) / baseline) * 100).toFixed(1));
  const dailyAvoidedUg = Number((Math.max(0, baseline - projected) * 9.5 * members).toFixed(1));
  const roundedCo2 = Number(weeklyCo2e.toFixed(1));
  const roundedPmG = Number(weeklyPm25G.toFixed(2));

  return {
    baselineIndoorPm25: Number(baseline.toFixed(1)),
    projectedIndoorPm25: projected,
    reductionPct,
    dailyAvoidedUg,
    weeklyCo2e: roundedCo2,
    weeklyPm25G: roundedPmG,
    communityCo2e: Number((roundedCo2 * scale).toFixed(1)),
    communityPm25G: Number((roundedPmG * scale).toFixed(1)),
  };
}

export function getAqiSeverityTone(usAqi) {
  const aqi = Number(usAqi) || 0;
  if (aqi <= 50) return "safe";
  if (aqi <= 150) return "warning";
  return "danger";
}

export function formatHourlySvgPoints(hourlyForecast, width = 760, height = 210, pad = 32) {
  if (!Array.isArray(hourlyForecast) || hourlyForecast.length === 0) {
    return { pointsAttr: "", maxVal: 50, coords: [] };
  }
  const maxVal = Math.max(
    30,
    ...hourlyForecast.map((pt) => Number(pt.pm2_5) || 0)
  );
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const denom = Math.max(1, hourlyForecast.length - 1);

  const coords = hourlyForecast.map((pt, idx) => {
    const x = pad + (idx / denom) * innerW;
    const val = Math.max(0, Number(pt.pm2_5) || 0);
    const y = pad + innerH - (val / maxVal) * innerH;
    return {
      x: Number(x.toFixed(1)),
      y: Number(y.toFixed(1)),
      pm2_5: val,
      hour_label: pt.hour_label || `${String(idx).padStart(2, "0")}:00`,
    };
  });

  const pointsAttr = coords.map((c) => `${c.x},${c.y}`).join(" ");
  return { pointsAttr, maxVal: Math.ceil(maxVal), coords };
}
