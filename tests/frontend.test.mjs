import test from "node:test";
import assert from "node:assert/strict";

import {
  computeBarPercent,
  formatHourlySvgPoints,
  getAqiSeverityTone,
  simulateClientImpact,
} from "../static/js/impactMath.js";

test("computeBarPercent clamps values between 0 and 100", () => {
  assert.equal(computeBarPercent(0, 200), 0);
  assert.equal(computeBarPercent(100, 200), 50);
  assert.equal(computeBarPercent(450, 200), 100);
});

test("simulateClientImpact matches multiplicative indoor reduction & community scale", () => {
  const options = [
    {
      id: "seal_drafts",
      indoor_pm25_reduction_factor: 0.2,
      weekly_co2e_saved_kg: 1.5,
      weekly_pm25_avoided_g: 0.5,
    },
    {
      id: "filtration_upgrade",
      indoor_pm25_reduction_factor: 0.5,
      weekly_co2e_saved_kg: 0,
      weekly_pm25_avoided_g: 0,
    },
  ];
  const res = simulateClientImpact({
    baselineIndoorPm25: 100,
    householdSize: 4,
    options,
    selectedIds: ["seal_drafts", "filtration_upgrade"],
    communityHouseholds: 100,
  });

  // 100 * (1 - 0.2) * (1 - 0.5) = 40.0
  assert.equal(res.projectedIndoorPm25, 40);
  assert.equal(res.reductionPct, 60);
  assert.equal(res.dailyAvoidedUg, 2280);
  assert.equal(res.communityCo2e, 150);
});

test("getAqiSeverityTone and formatHourlySvgPoints handle boundary data cleanly", () => {
  assert.equal(getAqiSeverityTone(35), "safe");
  assert.equal(getAqiSeverityTone(125), "warning");
  assert.equal(getAqiSeverityTone(210), "danger");

  const empty = formatHourlySvgPoints([]);
  assert.equal(empty.pointsAttr, "");

  const curve = formatHourlySvgPoints([
    { hour_label: "08:00", pm2_5: 120 },
    { hour_label: "14:00", pm2_5: 40 },
  ]);
  assert.equal(curve.coords.length, 2);
  assert.ok(curve.coords[0].y < curve.coords[1].y);
});
