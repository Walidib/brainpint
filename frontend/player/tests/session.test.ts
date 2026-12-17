import assert from "node:assert/strict";
import { test } from "node:test";
import { codeInAddress, Memory, tidyCode } from "../src/session.ts";

/** Just enough of the browser's storage. */
function storage(): Storage {
  const kept = new Map<string, string>();
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  } as Storage;
}

test("the code comes from the QR code's address", () => {
  assert.equal(codeInAddress("/join/BX4TK"), "BX4TK");
  assert.equal(codeInAddress("/join/bx4tk/"), "BX4TK");
  for (const path of ["/join", "/join/", "/join/a/b", "/join/%3Cscript%3E"]) {
    assert.equal(codeInAddress(path), "");
  }
  assert.equal(tidyCode(" bx4 tk "), "BX4TK");
});

test("a refresh finds the same player", () => {
  const kept = storage();
  new Memory(() => kept).joined({ code: "BX4TK", token: "t" });

  const refreshed = new Memory(() => kept);

  assert.deepEqual(refreshed.session(), { code: "BX4TK", token: "t" });
  refreshed.leave();
  assert.equal(new Memory(() => kept).session(), null);
});

test("the join key lasts until joining works, even through a refresh", () => {
  const kept = storage();
  const key = new Memory(() => kept).joinKey();
  assert.match(key, /^[0-9a-f]{32}$/);

  const refreshed = new Memory(() => kept);

  assert.equal(refreshed.joinKey(), key);
  refreshed.joined({ code: "BX4TK", token: "t" });
  assert.notEqual(refreshed.joinKey(), key);
});

test("a browser that blocks storage can still play", () => {
  const full = { ...storage(), setItem: () => assert.fail("Storage is full") } as Storage;
  const blocked = (): Storage => {
    throw new Error("Blocked");
  };

  for (const memory of [new Memory(blocked), new Memory(() => full)]) {
    assert.equal(memory.joinKey(), memory.joinKey());
    memory.joined({ code: "BX4TK", token: "t" });
    assert.deepEqual(memory.session(), { code: "BX4TK", token: "t" });
    memory.leave();
    assert.equal(memory.session(), null);
  }
});

test("storage with something else in it is ignored", () => {
  for (const value of ["nonsense", "null", "{}", '{"code": 1, "token": 2}']) {
    const kept = storage();
    kept.setItem("brainpint:session", value);

    assert.equal(new Memory(() => kept).session(), null);
  }
});
