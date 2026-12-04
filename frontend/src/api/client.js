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
