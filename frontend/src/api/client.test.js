import assert from "node:assert/strict";
import test from "node:test";
import { streamChatMessage } from "./client.js";

const encoder = new TextEncoder();

test("handles split progress and result frames, including UTF-8", async (t) => {
  const chunks = [
    '{"type":"step","step":{"step_id":1,"status":"running"}}\n{"type"',
    ':"step","step":{"step_id":1,"status":"completed"}}\n',
    '{"type":"result","response":{"reply":"Café ready."}}\n',
  ].map((part) => encoder.encode(part));
  const last = chunks.pop();
  const split = last.indexOf(0xc3) + 1;
  chunks.push(last.slice(0, split), last.slice(split));
  t.mock.method(globalThis, "fetch", async (path, options) => {
    assert.equal(path, "/api/chat/stream");
    assert.equal(options.method, "POST");
    return new Response(new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(chunk);
        controller.close();
      },
    }));
  });
  const steps = [];
  const result = await streamChatMessage({}, { onStep: (step) => steps.push(step) });
  assert.equal(result.reply, "Café ready.");
  assert.deepEqual(steps.map((step) => step.status), ["running", "completed"]);
});

test("reports a stream that ends without a result", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response('{"type":"step","step":{}}\n'));
  await assert.rejects(streamChatMessage({}, { onStep() {} }), /disconnected/);
});

test("reports an actionable calendar sign-in error", async (t) => {
  t.mock.method(globalThis, "fetch", async () => Response.json(
    { detail: "Connect Google Calendar to continue." }, { status: 401 },
  ));
  await assert.rejects(streamChatMessage({}, { onStep() {} }), (error) => {
    assert.equal(error.status, 401);
    assert.match(error.message, /Connect Google Calendar/);
    return true;
  });
});
