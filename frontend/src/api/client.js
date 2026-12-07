const API_BASE = "/api";

export const googleCalendarLoginUrl = `${API_BASE}/auth/login`;

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });
  if (!response.ok) {
    const text = await response.text();
    let message = text;
    try {
      const detail = JSON.parse(text)?.detail;
      if (typeof detail === "string") message = detail;
    } catch {
      // Some endpoints return plain text errors.
    }
    throw new Error(message || `Request failed with status ${response.status}`);
  }
  return response.json();
}

export function checkHealth() {
  return request("/health");
}

export function fetchCitySuggestions(query, signal) {
  return request(`/locations/cities?${new URLSearchParams({ q: query })}`, { signal });
}

export function fetchUsers() {
  return request("/users");
}

export function fetchCalendarSession() {
  return request("/auth/session");
}

export function fetchScheduledEvents() {
  return request("/calendar/events");
}

export function fetchAvailability(participantIds, eventTimezone) {
  const params = new URLSearchParams({
    participant_ids: participantIds.join(","),
    event_timezone: eventTimezone,
  });
  return request(`/calendar/availability?${params}`);
}

export function importCalendarPreferences() {
  return request("/calendar/import-preferences", { method: "POST" });
}

export function updateUserPreferences(userId, profile) {
  return request(`/users/${encodeURIComponent(userId)}/preferences`, {
    method: "PUT",
    body: JSON.stringify(profile),
  });
}

export function extractUserPreferences(userId, eventSummaries) {
  return request(`/users/${encodeURIComponent(userId)}/extract-preferences`, {
    method: "POST",
    body: JSON.stringify({ event_summaries: eventSummaries }),
  });
}

export function sendChatMessage(payload) {
  return request("/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function streamChatMessage(payload, { signal, onStep }) {
  const response = await fetch(`${API_BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const failure = new Error(typeof error.detail === "string" ? error.detail : "Chat could not start.");
    failure.status = response.status;
    throw failure;
  }
  if (!response.body) throw new Error("Chat progress is unavailable.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += decoder.decode(value, { stream: true });
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const frame = JSON.parse(line);
        if (frame.type === "step") onStep(frame.step);
        if (frame.type === "result") return frame.response;
        if (frame.type === "error") throw new Error(frame.message);
      }
    }
    throw new Error("Chat disconnected before the turn completed.");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export function confirmChatAction(sessionId, actionId) {
  return request("/chat/confirm", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, action_id: actionId }),
  });
}

export function confirmProposal(payload) {
  return request("/calendar/confirm", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function rescheduleEvent(payload) {
  return request("/calendar/reschedule", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function cancelEvent(payload) {
  return request("/calendar/cancel", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
