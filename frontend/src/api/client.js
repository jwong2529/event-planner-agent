const API_BASE = "/api";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Request failed with status ${response.status}`);
  }
  return response.json();
}

export function checkHealth() {
  return request("/health");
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
