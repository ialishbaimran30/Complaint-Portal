import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { request } from "../components/staff/session.js";
import Pagination from "../components/Pagination.jsx";
import CompactText from "../components/CompactText.jsx";
import { positivePage, pageOffset } from "../services/pagination.js";

export default function UpdateHistory() {
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const offset = (positivePage(params.get("page")) - 1) * 15;
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    request(`/api/guided/updates?limit=15&offset=${offset}`, { signal: controller.signal })
      .then(data => {
        if (controller.signal.aborted) return;
        const validOffset = pageOffset(data.total, 15, offset / 15 + 1);
        if (validOffset !== offset) {
          setParams(previous => {
            const next = new URLSearchParams(previous);
            if (validOffset) next.set("page", String(validOffset / 15 + 1)); else next.delete("page");
            return next;
          }, { replace: true });
          return;
        }
        setResult({ offset, data }); setError("");
      })
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [offset, setParams]);
  const current = result?.offset === offset ? result.data : null;
  return <section className="student-update-history">
    <Link to="/dashboard">← Dashboard</Link><h1>Update history</h1>
    {error && <p role="alert">{error}</p>}
    {!current && !error && <p role="status">Loading updates…</p>}
    {current && <>
      <ol className="updates-list">{current.updates.map(event => <li className="content-card" key={event.id}>
        <h2><CompactText text={event.title} to={`/complaint/${event.complaint_id}`} state={{ from: location.pathname + location.search }} /></h2>
        <CompactText text={event.message} to={`/complaint/${event.complaint_id}`} state={{ from: location.pathname + location.search }} linked={false} maxChars={180} lines={2} /><small>{event.complaint_code} · {new Date(event.updated_at).toLocaleString()}</small>
      </li>)}</ol>
      {!current.total && <p>No updates yet.</p>}
      <Pagination offset={offset} total={current.total} limit={15} label="Update pages" onChange={nextOffset => {
        const next = new URLSearchParams(params);
        if (nextOffset) next.set("page", String(nextOffset / 15 + 1)); else next.delete("page");
        setParams(next);
      }} />
    </>}
  </section>;
}
