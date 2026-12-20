import assert from "node:assert/strict";
import test from "node:test";
import { wordCount, wordLimitError } from "../src/services/textLimits.js";

test("word limits agree at 255/256 for ordinary and Unicode whitespace", () => {
  for (const separator of [" ", "\n", "\t", "\u0085", "\u00a0", "\u2028", "\u3000"]) {
    const valid = Array(255).fill("word").join(separator);
    const invalid = valid + separator + "word";
    assert.equal(wordCount(valid), 255);
    assert.equal(wordLimitError(valid), "");
    assert.equal(wordCount(invalid), 256);
    assert.match(wordLimitError(invalid), /255 words.*256/);
  }
  assert.equal(wordCount(""), 0);
  assert.equal(wordCount("   \n\t"), 0);
  assert.equal(wordCount("unbroken".repeat(100)), 1);
});
