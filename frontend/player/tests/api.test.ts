import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { api } from "../src/api.ts";
import { STATE } from "./example.ts";

function answerWith(response: () => Response | Promise<Response>) {
  return mock.method(globalThis, "fetch", async () => response());
}

afterEach(() => mock.restoreAll());

test("a good answer comes with the times to set the clock by", async () => {
  const fetched = answerWith(() => Response.json(STATE));

  const reply = await api.answer("t0ken", { question_id: "q1", option_id: "a" });

  assert.equal(reply.kind, "ok");
  if (reply.kind === "ok") {
    assert.deepEqual(reply.body, STATE);
    assert.ok(reply.sent <= reply.received);
  }
  const [path, sent] = fetched.mock.calls[0]!.arguments as unknown as [string, RequestInit];
  assert.equal(path, "/api/answer");
  assert.equal(sent.method, "PUT");
  assert.equal(sent.body, '{"question_id":"q1","option_id":"a"}');
  assert.deepEqual(sent.headers, {
    Authorization: "Bearer t0ken",
    "Content-Type": "application/json",
  });
});

test("a refusal keeps the server's words", async () => {
  const problem = { reason: "too_late", message: "Time is up for this question." };
  answerWith(() => Response.json(problem, { status: 409 }));

  assert.deepEqual(await api.look("t"), { kind: "refused", status: 409, ...problem });
});

test("everything that may work next time counts as lost", async () => {
  const troubles: [() => Response | Promise<Response>, number][] = [
    [() => Promise.reject(new TypeError("Failed to fetch")), 0],
    [() => new Response("{}", { status: 503, headers: { "Retry-After": "1" } }), 1000],
    [() => new Response("<h1>Bad gateway</h1>", { status: 502 }), 0],
    // A pub's Wi-Fi asking people to sign in.
    [() => new Response("<h1>Welcome to our Wi-Fi</h1>"), 0],
  ];
  for (const [response, after] of troubles) {
    answerWith(response);

    assert.deepEqual(await api.look("t"), { kind: "lost", after });
  }
});
