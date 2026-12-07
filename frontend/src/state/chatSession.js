export const CHAT_STATE_KEY = "planner.chatState";

export function readChatState(storage, accountId = null, now = Date.now()) {
  try {
    const saved = JSON.parse(storage.getItem(CHAT_STATE_KEY));
    if (saved && !saved.pending && now - saved.updatedAt < 86400000
      && (saved.accountId ?? null) === accountId
      && typeof saved.sessionId === "string" && typeof saved.city === "string"
      && Array.isArray(saved.participants) && saved.participants.every((id) => typeof id === "string")
      && Array.isArray(saved.messages) && saved.messages.every((message) =>
        ["user", "assistant"].includes(message.role) && typeof message.content === "string")) {
      return saved;
    }
  } catch {}
  return { accountId, sessionId: crypto.randomUUID(), city: "", participants: [], messages: [], chatResult: null };
}

export function saveChatState(storage, state) {
  try {
    storage.setItem(CHAT_STATE_KEY, JSON.stringify({ ...state, accountId: state.accountId ?? null, updatedAt: Date.now() }));
  } catch {
    try {
      storage.removeItem(CHAT_STATE_KEY);
    } catch {}
  }
}
