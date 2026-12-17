/** Calls the game API, and sorts every answer into one of three kinds. */

import type { AnswerRequest, Joined, JoinRequest, PlayerState } from "./types.ts";

/** It worked. */
export interface Ok<T> {
  readonly kind: "ok";
  readonly body: T;
  /** When the request left and its answer came, by this phone's clock. */
  readonly sent: number;
  readonly received: number;
}

/** The game API said no, so asking again would change nothing. */
export interface Refused {
  readonly kind: "refused";
  readonly status: number;
  readonly reason: string;
  /** Why, in words for the player. */
  readonly message: string;
}

/** No useful answer came. Asking again may well work. */
export interface Lost {
  readonly kind: "lost";
  /** The least time to wait first, in milliseconds. */
  readonly after: number;
}

export type Reply<T> = Ok<T> | Refused | Lost;

export interface Api {
  join(wanted: JoinRequest): Promise<Reply<Joined>>;
  look(token: string): Promise<Reply<PlayerState>>;
  answer(token: string, chosen: AnswerRequest): Promise<Reply<PlayerState>>;
}

/** Pub Wi-Fi can swallow a request, so never wait long for an answer. */
const GIVE_UP_MS = 5000;

async function call<T>(method: string, path: string, token = "", body?: object): Promise<Reply<T>> {
  const sent = Date.now();
  try {
    const response = await fetch(path, {
      method,
      headers: {
        ...(token && { Authorization: `Bearer ${token}` }),
        ...(body && { "Content-Type": "application/json" }),
      },
      body: body ? JSON.stringify(body) : null,
      cache: "no-store",
      signal: AbortSignal.timeout(GIVE_UP_MS),
    });
    if (response.status >= 500) {
      return { kind: "lost", after: 1000 * Number(response.headers.get("Retry-After") ?? 0) };
    }
    // Some Wi-Fi answers with its own sign-in page. That isn't JSON, so
    // it counts as lost.
    const answer = await response.json();
    if (response.ok) return { kind: "ok", body: answer, sent, received: Date.now() };
    return {
      kind: "refused",
      status: response.status,
      reason: String(answer.reason),
      message: String(answer.message),
    };
  } catch {
    return { kind: "lost", after: 0 };
  }
}

export const api: Api = {
  join: (wanted) => call("POST", "/api/join", "", wanted),
  look: (token) => call("GET", "/api/state", token),
  answer: (token, chosen) => call("PUT", "/api/answer", token, chosen),
};
