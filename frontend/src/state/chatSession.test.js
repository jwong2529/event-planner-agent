import test from "node:test";
import assert from "node:assert/strict";
import { CHAT_STATE_KEY, readChatState, saveChatState } from "./chatSession.js";

function storage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
}

const conversation = {
  sessionId: "existing-session", city: "Seattle, Washington", participants: ["alice", "bob"],
  messages: [{ role: "user", content: "Find affordable Thai food." }], chatResult: null, pending: false,
};

test("reload restores visible messages and selection with their session", () => {
  const store = storage();
  saveChatState(store, conversation);
  const restored = readChatState(store);
  for (const key of Object.keys(conversation)) assert.deepEqual(restored[key], conversation[key]);
});

test("interrupted and expired conversations do not reuse hidden backend context", () => {
  for (const overrides of [{ pending: true }, { updatedAt: Date.now() - 86400001 }]) {
    const store = storage();
    store.setItem(CHAT_STATE_KEY, JSON.stringify({ ...conversation, updatedAt: Date.now(), ...overrides }));
    const restored = readChatState(store);
    assert.notEqual(restored.sessionId, conversation.sessionId);
    assert.deepEqual(restored.messages, []);
  }
});

test("legacy sessions and unreadable storage start a fresh visible conversation", () => {
  const store = storage();
  store.setItem("planner.chatSession", "hidden-legacy-session");
  assert.notEqual(readChatState(store).sessionId, "hidden-legacy-session");
  store.setItem(CHAT_STATE_KEY, "invalid json");
  assert.deepEqual(readChatState(store).messages, []);
  assert.deepEqual(readChatState(null).messages, []);
});

test("switching accounts does not restore another account's chat history", () => {
  const store = storage();
  saveChatState(store, { ...conversation, accountId: "google:alice" });
  assert.deepEqual(readChatState(store, "google:alice").messages, conversation.messages);
  const switched = readChatState(store, "google:bob");
  assert.notEqual(switched.sessionId, conversation.sessionId);
  assert.deepEqual(switched.messages, []);
  assert.deepEqual(switched.participants, []);
});
