import { useEffect, useId, useRef, useState } from "react";
import { MAX_WORDS, wordCount, wordLimitError } from "../services/textLimits.js";

export default function WordLimitedTextarea({ value, defaultValue = "", onChange, label = "Text", "aria-describedby": describedBy, ...props }) {
  const [draft, setDraft] = useState(defaultValue);
  const field = useRef(null);
  const counterId = useId();
  const text = value ?? draft;
  const error = wordLimitError(text, label);
  useEffect(() => { field.current?.setCustomValidity(error); }, [error]);
  return <>
    <textarea {...props} ref={field} value={text} aria-describedby={[describedBy, counterId].filter(Boolean).join(" ")}
      aria-invalid={error ? true : undefined} onChange={event => {
        if (value === undefined) setDraft(event.target.value);
        event.target.setCustomValidity(wordLimitError(event.target.value, label));
        onChange?.(event);
      }} />
    <small id={counterId} className={`uet-word-counter ${error ? "uet-word-error" : ""}`} aria-live="polite">
      {wordCount(text)} / {MAX_WORDS} words{error && ` — ${error}`}
    </small>
  </>;
}
