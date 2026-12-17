/**
 * The server's time, worked out on the phone.
 *
 * A phone's own clock may be minutes out. Each answer says what the
 * server's time was, at some moment between the request leaving and the
 * answer arriving. Halfway is the best guess, and it can be wrong by no
 * more than half the trip.
 */

export class ServerClock {
  /** How far the server is ahead of this phone, in milliseconds. */
  #ahead = 0;
  /** The most that can be wrong by. */
  #error = Infinity;

  /**
   * Learn from an answer, if it says more than the best one so far.
   *
   * @param now - The server's time in the answer.
   * @param sent - When the request left, by this phone's clock.
   * @param received - When the answer came.
   */
  learn(now: string, sent: number, received: number): void {
    const error = (received - sent) / 2;
    const ahead = Date.parse(now) - (sent + received) / 2;
    // If both can't be true, this phone's clock has been changed.
    const changed = Math.abs(ahead - this.#ahead) > error + this.#error;
    if (error <= this.#error || changed) {
      this.#ahead = ahead;
      this.#error = error;
    }
  }

  /** Give the server's time now, in milliseconds. */
  now(): number {
    return Date.now() + this.#ahead;
  }
}
