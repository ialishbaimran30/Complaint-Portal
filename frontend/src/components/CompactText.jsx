import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

export default function CompactText({ text = "", to, state, onClick, maxChars = 100, linked = true, lines = 1 }) {
  const element = useRef(null);
  const [clipped, setClipped] = useState(false);
  const full = String(text ?? "");
  const shortened = full.length > maxChars;
  const preview = shortened ? full.slice(0, maxChars).trimEnd() + "…" : full;
  useEffect(() => {
    const node = element.current;
    const measure = () => setClipped(node.scrollWidth > node.clientWidth || node.scrollHeight > node.clientHeight);
    measure();
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    observer?.observe(node);
    window.addEventListener("resize", measure);
    return () => { observer?.disconnect(); window.removeEventListener("resize", measure); };
  }, [full, maxChars]);
  const content = <span ref={element} className={`uet-compact-preview ${lines === 1 ? "uet-one-line" : ""}`} style={{ "--preview-lines": lines }} title={full}>{preview}</span>;
  return <span className="uet-compact-text">
    {linked ? <Link className="uet-compact-main" to={to} state={state} onClick={onClick}>{content}</Link> : content}
    {(shortened || clipped) && <Link className="uet-more" to={to} state={state} onClick={onClick}>… more</Link>}
  </span>;
}
