import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { request } from "../components/staff/session.js";
import { readSubmissionNotice, remainingNoticeTime } from "../services/studentPresentation.js";
import CompactText from "../components/CompactText.jsx";

export default function Dashboard() {
  const navigate = useNavigate();
  const location = useLocation();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(readSubmissionNotice);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => {
      sessionStorage.removeItem("univoice-submission");
      setNotice(null);
    }, remainingNoticeTime(notice));
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function load() {
      try {
        const result = await request("/api/guided/dashboard", { signal: controller.signal });
        if (!controller.signal.aborted) { setData(result); setError(""); }
      } catch (failure) {
        if (controller.signal.aborted) return;
        if (failure.status === 401) navigate("/login", { replace: true });
        else setError(failure.message);
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(load, 5000);
      }
    }
    load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [navigate, location.key]);

  const stats = data?.statistics || {};
  return <div className="student-dashboard">
    <section className="dashboard-heading">
      <h1>What needs attention?</h1>
      <Link className="primary-button" to="/file-complaint">+ File a complaint</Link>
    </section>
    {notice && <p className="student-success" role="status">Complaint {notice.id} submitted successfully. Your dashboard is being updated.</p>}
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p role="status">Loading your dashboard…</p>}
    {data && <>
      <section className="statistics-grid" aria-label="Your complaint statistics">
        {[['Total Complaints', stats.total], ['In Progress', stats.in_progress], ['Issues Resolved', stats.resolved]].map(([label, count]) =>
          <div className="stat-card" key={label}><p>{label}</p><h2>{count ?? 0}</h2></div>)}
      </section>
      {data.action_required?.length > 0 && <section className="action-card"><div className="action-content">
        <h2>Your action needed</h2>
        {data.action_required.map((item) => <div key={item.id}><h3><CompactText text={item.title} to={`/complaint/${item.id}`} state={{ from: "/dashboard" }} /></h3><CompactText text={item.response || "A response has been received. Please review it."} to={`/complaint/${item.id}`} state={{ from: "/dashboard" }} linked={false} maxChars={180} lines={2} /><Link to={`/complaint/${item.id}`} state={{ from: "/dashboard" }}>Review resolution →</Link></div>)}
      </div></section>}
      <section className="content-card student-updates">
        <div className="student-section-heading"><h2>Latest Updates</h2><Link className="student-secondary-button" to="/updates">View All</Link></div>
        {data.latest_updates.length ? <ol className="updates-list">
          {data.latest_updates.slice(0, 4).map((event) => <li className="update-item" key={event.id}>
            <span className="update-dot" aria-hidden="true" />
            <div><h3><CompactText text={event.title} to={`/complaint/${event.complaint_id}`} state={{ from: "/dashboard" }} /></h3><CompactText text={event.message} to={`/complaint/${event.complaint_id}`} state={{ from: "/dashboard" }} linked={false} maxChars={180} lines={2} />
              <small>{event.complaint_code} · {new Date(event.updated_at).toLocaleString()}</small></div>
          </li>)}
        </ol> : <p>No updates available yet.</p>}
      </section>
    </>}
  </div>;
}
