export const MAX_WORDS = 255;
// Match Python str.split() whitespace, including NEL and Unicode separators.
// eslint-disable-next-line no-control-regex -- Control whitespace is deliberately a word separator, matching Python.
const whitespace = /[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/u;
export function wordCount(value = "") {
  return String(value).split(whitespace).filter(Boolean).length;
}
export function wordLimitError(value, label = "Text") {
  const count = wordCount(value);
  return count > MAX_WORDS ? `${label} must contain no more than ${MAX_WORDS} words (received ${count}).` : "";
}
