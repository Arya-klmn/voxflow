import { test } from "node:test";
import assert from "node:assert/strict";
import { LiveSession } from "../../app/static/js/recorder.js";

test("microphone setup gives distinct, actionable errors and returns to idle", async () => {
  const original = ["isSecureContext", "navigator"].map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]);
  const assign = (key, value) => Object.defineProperty(globalThis, key, { configurable: true, value });
  try {
    for (const [secure, mediaDevices, expected] of [
      [false, undefined, /HTTPS or localhost/],
      [true, undefined, /does not support/],
      [true, { getUserMedia: async () => { throw new DOMException("device error", "NotReadableError"); } }, /Close any app/],
    ]) {
      assign("isSecureContext", secure);
      assign("navigator", { mediaDevices });
      const session = new LiveSession();
      const errors = [];
      session.addEventListener("error", (event) => errors.push(event.detail));
      await session.start();
      assert.equal(session.state, "idle");
      assert.equal(errors.length, 1);
      assert.equal(errors[0].code, "mic");
      assert.equal(errors[0].fatal, true);
      assert.match(errors[0].message, expected);
    }
  } finally {
    for (const [key, descriptor] of original) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  }
});
