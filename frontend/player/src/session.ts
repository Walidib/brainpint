/**
 * What the phone remembers, so a lock, a refresh or a closed tab never
 * loses a player's place.
 */

export interface Session {
  /** The game's code, to notice when someone scans another game's. */
  readonly code: string;
  /** Proves to the game API which player this is. */
  readonly token: string;
}

const SESSION = "brainpint:session";
const JOIN_KEY = "brainpint:join-key";

/** Tidy a code as the game API does: capitals, and no spaces. */
export function tidyCode(typed: string): string {
  return typed.replace(/\s+/g, "").toUpperCase();
}

/** Find the code in the QR code's address, such as /join/BX4TK. */
export function codeInAddress(path: string): string {
  const found = /^\/join\/([0-9A-Za-z]{1,20})\/?$/.exec(path);
  return tidyCode(found?.[1] ?? "");
}

function randomKey(): string {
  // Not crypto.randomUUID(), which needs HTTPS. This is missing when a
  // phone plays a game on a laptop over plain Wi-Fi.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Keeps the session in the browser's storage. */
export class Memory {
  readonly #storage: Storage | null;
  /** Used when a browser blocks storage. A refresh then starts again. */
  readonly #spare = new Map<string, string>();

  constructor(storage: () => Storage) {
    let found: Storage | null = null;
    try {
      found = storage();
    } catch {
      // Even looking at it is an error if the player has turned it off.
    }
    this.#storage = found;
  }

  #read(key: string): string | null {
    return this.#spare.get(key) ?? this.#storage?.getItem(key) ?? null;
  }

  #write(key: string, value: string): void {
    try {
      if (!this.#storage) throw new Error("No storage");
      this.#storage.setItem(key, value);
      this.#spare.delete(key);
    } catch {
      this.#spare.set(key, value);
    }
  }

  #forget(key: string): void {
    this.#spare.delete(key);
    this.#storage?.removeItem(key);
  }

  session(): Session | null {
    try {
      const { code, token } = JSON.parse(this.#read(SESSION) ?? "null");
      return typeof code === "string" && typeof token === "string" ? { code, token } : null;
    } catch {
      return null;
    }
  }

  /**
   * Give the secret to join with, which stays the same until it works.
   *
   * If the answer to joining is lost, the player is in the game but the
   * phone doesn't know. Sending the same key again finds that player.
   */
  joinKey(): string {
    const key = this.#read(JOIN_KEY) ?? randomKey();
    this.#write(JOIN_KEY, key);
    return key;
  }

  joined(session: Session): void {
    this.#write(SESSION, JSON.stringify(session));
    // Someone else joining on this phone is a new player.
    this.#forget(JOIN_KEY);
  }

  leave(): void {
    this.#forget(SESSION);
  }
}
