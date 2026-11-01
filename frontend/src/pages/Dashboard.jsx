import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import "../app.css";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const REFRESH_INTERVAL_MS = 30000;

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function formatStatus(value) {
  const labels = {
    submitted: "Submitted",
    in_progress: "In progress",
    awaiting_review: "Awaiting your review",
    resolved: "Resolved",
    rejected: "Rejected",
  };
  return labels[value] || (value ? String(value).replaceAll("_", " ") : "Unknown");
}

export default function Dashboard() {
  const navigate = useNavigate();
  const location = useLocation();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [notificationOpen, setNotificationOpen] = useState(false);
  const requestInProgress = useRef(false);
  const mounted = useRef(false);

  const fetchDashboard = useCallback(async () => {
    if (requestInProgress.current) return;
    requestInProgress.current = true;
    try {
      const response = await fetch(`${API_URL}/api/guided/dashboard`, {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        headers: { Accept: "application/json" },
      });

      if (response.status === 401) {
        navigate("/login", { replace: true });
        return;
      }
      if (!response.ok) throw new Error(`Unable to load dashboard (${response.status}).`);
      const result = await response.json();
      if (!mounted.current) return;
      setData(result);
      setError("");
    } catch (err) {
      if (mounted.current) setError(err.message || "Unable to load dashboard.");
    } finally {
      requestInProgress.current = false;
      if (mounted.current) {
        setLoading(false);
      }
    }
  }, [navigate]);

  useEffect(() => {
    mounted.current = true;
    const initialLoad = window.setTimeout(() => fetchDashboard(), 0);

    const onFocus = () => fetchDashboard();
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") fetchDashboard();
    };
    const interval = window.setInterval(() => {
      if (document.visibilityState === "visible") fetchDashboard();
    }, REFRESH_INTERVAL_MS);

    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      mounted.current = false;
      window.clearTimeout(initialLoad);
      window.clearInterval(interval);
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [fetchDashboard]);

  // The guided form redirects here after successful submission.
  // Mounting fetches fresh data; clear navigation state so success won't reappear on reload.
  useEffect(() => {
    if (location.state?.complaintCreated) {
      window.history.replaceState(window.history.state, "", location.pathname + location.search);
    }
  }, [location]);

  if (loading && !data) {
    return <div className="dashboard-loading" role="status">Loading your dashboard...</div>;
  }

  if (!data) {
    return (
      <div className="dashboard-error" role="alert">
        <div>
          <p>{error || "Dashboard data is unavailable."}</p>
          <button className="primary-button" onClick={() => fetchDashboard()}>Try again</button>
        </div>
      </div>
    );
  }

  const stats = data.statistics || {};
  const actionRequired = data.action_required || [];
  const activeComplaints = data.active_complaints || [];
  const latestUpdates = data.latest_updates || [];

  return (
    <div className={`dashboard-layout ${sidebarOpen ? "" : "sidebar-closed"}`}>
      {sidebarOpen && (
        <aside className="dashboard-sidebar">
          <div className="sidebar-brand">
            <div className="brand-logo">U</div>
            <span>UniVoice</span>
          </div>
          <nav className="sidebar-menu" aria-label="Student navigation">
            <button type="button" className="menu-item active" onClick={() => navigate("/dashboard")}><span>▦</span> Dashboard</button>
            <button type="button" className="menu-item" onClick={() => navigate("/my-complaints")}><span>▤</span> My complaints</button>
            <button type="button" className="menu-item" onClick={() => navigate("/account")}><span>◎</span> Account</button>
          </nav>
        </aside>
      )}

      <main className="dashboard-workspace">
        <header className="dashboard-topbar">
          <button type="button" className="open-sidebar" onClick={() => setSidebarOpen((open) => !open)} aria-label={sidebarOpen ? "Close sidebar" : "Open sidebar"} aria-expanded={sidebarOpen}>☰</button>
          <span className="workspace-label">STUDENT WORKSPACE</span>
          <div className="topbar-right">
            <span className="student-email">{data.user?.email || ""}</span>
            <div className="notification-wrapper">
              <button type="button" className="notification-button" onClick={() => setNotificationOpen((open) => !open)} aria-label="Notifications" aria-expanded={notificationOpen}>♧</button>
              {notificationOpen && (
                <div className="notification-popup">
                  <strong>Notifications</strong>
                  <p>Live notifications will be connected through WebSocket integration.</p>
                </div>
              )}
            </div>
          </div>
        </header>

        <section className="dashboard-heading">
          <div>
            <p className="section-eyebrow">YOUR DEPARTMENT. YOUR VOICE.</p>
            <h1>What needs attention?</h1>
            <p className="heading-description">Your next steps, without the clutter.</p>
          </div>
          <button type="button" className="primary-button" onClick={() => navigate("/file-complaint")}>+ File a complaint</button>
        </section>

        {location.state?.complaintCreated && (
          <p role="status" style={{ color: "#37644b", marginBottom: 16 }}>
            Complaint {location.state.complaintCode || ""} submitted successfully. Your dashboard is being updated.
          </p>
        )}
        {error && (
          <p role="alert" style={{ color: "#a12b42", marginBottom: 16 }}>
            Could not refresh dashboard: {error} <button type="button" className="text-link" onClick={() => fetchDashboard()}>Retry</button>
          </p>
        )}
        {/* <div style={{ textAlign: "right", marginBottom: 10 }}>
          <button type="button" className="text-link" disabled={refreshing} onClick={() => fetchDashboard()}>
            {refreshing ? "Refreshing…" : "↻ Refresh dashboard"}
          </button>
        </div> */}

        <section className="statistics-grid" aria-label="Your complaint statistics">
          <div className="stat-card"><p>Total complaints</p><h2>{stats.total ?? 0}</h2></div>
          <div className="stat-card"><p>Submitted</p><h2>{stats.submitted ?? 0}</h2></div>
          <div className="stat-card"><p>In progress</p><h2>{stats.in_progress ?? 0}</h2></div>
          <div className="stat-card"><p>Awaiting your review</p><h2>{stats.awaiting_review ?? 0}</h2></div>
        </section>

        {actionRequired.length > 0 && (
          <section className="action-card">
            <div className="action-icon">ⓘ</div>
            <div className="action-content">
              <span className="action-label">Your action needed</span>
              {actionRequired.map((complaint) => (
                <div key={complaint.id}>
                  <h3>{complaint.title}</h3>
                  <p>{complaint.response || "A response has been received. Please review it."}</p>
                  <button type="button" className="review-button" onClick={() => navigate(`/complaint/${complaint.id}`)}>Review resolution →</button>
                </div>
              ))}
            </div>
          </section>
        )}

        <section className="dashboard-content-grid">
          <div className="content-card active-card">
            <div className="card-heading">
              <h3>Active complaints</h3>
              <button type="button" className="text-link" onClick={() => navigate("/my-complaints")}>View all →</button>
            </div>
            {activeComplaints.length === 0 ? (
              <div className="empty-state"><p>You have no active complaints.</p></div>
            ) : activeComplaints.map((complaint) => (
              <div className="complaint-item" key={complaint.id}>
                <div className="complaint-item-header">
                  <h4>{complaint.title}</h4>
                  <span className={`status-badge ${complaint.status}`}>{formatStatus(complaint.status)}</span>
                </div>
                <p className="complaint-meta">
                  {[complaint.complaint_code, complaint.department, formatDate(complaint.updated_at)].filter(Boolean).join(" · ")}
                </p>
                {complaint.assigned_to && <p className="assigned-text">Assigned to: {complaint.assigned_to}</p>}
                <button type="button" className="text-link" onClick={() => navigate(`/complaint/${complaint.id}`)}>View complaint →</button>
              </div>
            ))}
          </div>

          <div className="content-card updates-card">
            <h3>Latest updates</h3>
            {latestUpdates.length === 0 ? (
              <div className="empty-state"><p>No updates available yet.</p></div>
            ) : (
              <div className="updates-list">
                {latestUpdates.map((update) => (
                  <div className="update-item" key={update.id}>
                    <span className="update-dot" />
                    <div>
                      <h4>{update.title}</h4>
                      <p>{update.message}</p>
                      <small>{[update.complaint_code, formatDate(update.updated_at)].filter(Boolean).join(" · ")}</small>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
        <footer className="dashboard-footer">UniVoice · Student Complaint Portal</footer>
      </main>
    </div>
  );
}
