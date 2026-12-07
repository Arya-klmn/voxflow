import { test } from "node:test";
import assert from "node:assert/strict";
import { transcriptAsJson } from "../../app/static/js/views/transcript.js";

test("JSON export preserves multilingual text, nulls and zero without account metadata", () => {
  const t = { title: "Demo", text: "नमस्ते, good morning", language: "hi",
    translated_text: "Good morning", target_language: "en", duration_seconds: 0,
    account_id: 17, id: 42 };
  const result = JSON.parse(transcriptAsJson(t));
  assert.equal(result.format_version, 1);
  assert.equal(result.text, t.text);
  assert.equal(result.translated_text, t.translated_text);
  assert.equal(result.target_language, "en");
  assert.equal(result.romanized_text, null);
  assert.equal(result.duration_seconds, 0);
  assert.equal(result.created_at, null);
  assert.equal("account_id" in result || "id" in result, false);
});
