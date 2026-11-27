/**
 * Typed HTTP client wrapper with request timeout and clean error extraction.
 */

const REQUEST_TIMEOUT_MS = 28_000;

async function requestJson(url, options = {}) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  try {
    const response = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      signal: controller.signal,
    });

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof data.detail === "string"
        ? data.detail
        : `Request failed with status ${response.status}.`;
      throw new Error(detail);
    }
    return data;
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw new Error("Request timed out. Please try again.");
    }
    throw err;
  } finally {
    window.clearTimeout(timeoutId);
  }
}

export function fetchPresets() {
  return requestJson("/api/presets", { method: "GET" });
}

export function fetchAirQuality(city) {
  const params = new URLSearchParams({ city });
  return requestJson(`/api/air-quality?${params.toString()}`, { method: "GET" });
}

export function generatePlan(profile) {
  return requestJson("/api/plan", {
    method: "POST",
    body: JSON.stringify(profile),
  });
}

export function simulateImpact(payload) {
  return requestJson("/api/impact/simulate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function askChatFollowup(payload) {
  return requestJson("/api/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
