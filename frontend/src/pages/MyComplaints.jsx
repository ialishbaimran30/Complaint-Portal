
import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import Pagination from "../components/Pagination.jsx";
import CompactText from "../components/CompactText.jsx";
import { positivePage, pageOffset } from "../services/pagination.js";
import "../App.css";

const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

const FILTERS = [
  { key: "all", label: "All" },
  { key: "submitted", label: "Pending" },
  { key: "in_progress", label: "In Progress" },
  { key: "resolved", label: "Resolved" },
];

function formatDateTime(value) {
  if (!value) return "Date unavailable";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Date unavailable";

  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatStatus(status) {
  const labels = {
    submitted: "Submitted",
    in_progress: "In Progress",
    awaiting_review: "Awaiting Your Review",
    resolved: "Resolved",
    rejected: "Rejected",
  };

  return labels[status] || status?.replaceAll("_", " ") || "Unknown";
}

function getFilterStatus(filter, status) {
  if (filter === "all") return true;

  if (filter === "in_progress") {
    return ["in_progress", "awaiting_review"].includes(status);
  }

  return status === filter;
}

export default function MyComplaints() {
  const navigate = useNavigate();
  const location = useLocation();
  const [params, setParams] = useSearchParams();

  const [complaints, setComplaints] = useState([]);
  const activeFilter = FILTERS.some(filter => filter.key === params.get("tab")) ? params.get("tab") : "all";
  const search = params.get("q") || "";
  const requestedPage = positivePage(params.get("page"));
  function changeFilters(values) {
    const next = new URLSearchParams(params);
    next.delete("page");
    for (const [key, value] of Object.entries(values)) {
      if (value) next.set(key, value); else next.delete(key);
    }
    setParams(next);
  }
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [deleting, setDeleting] = useState(null);
  const [deleteError, setDeleteError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function fetchComplaints() {
      setLoading(true);
      setError("");

      try {
        const response = await fetch(
          `${API_URL}/api/guided/complaints`,
          {
            method: "GET",
            credentials: "include",
            cache: "no-store",
            headers: {
              Accept: "application/json",
            },
            signal: controller.signal,
          }
        );

        if (response.status === 401) {
          navigate("/login", { replace: true });
          return;
        }

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            typeof data.detail === "string"
              ? data.detail
              : "Unable to load complaints."
          );
        }

        if (!Array.isArray(data)) {
          throw new Error("Unexpected complaints response.");
        }

        if (!controller.signal.aborted) {
          setComplaints(data);
        }

      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err.message || "Unable to load complaints.");
        }

      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    fetchComplaints();

    return () => controller.abort();

  }, [navigate, revision]);

  async function deleteComplaint(complaint) {
    if (deleting !== null || !window.confirm(`Permanently delete complaint ${complaint.complaint_code}? This cannot be undone.`)) return;
    setDeleting(complaint.id);
    setDeleteError("");
    setMessage("");
    try {
      const response = await fetch(`${API_URL}/api/guided/complaints/${complaint.id}`, { method: "DELETE", credentials: "include" });
      if (response.status === 401) { navigate("/login", { replace: true }); return; }
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "Unable to delete complaint.");
      setMessage(result.message);
      setRevision(value => value + 1);
    } catch (failure) { setDeleteError(failure.message); }
    finally { setDeleting(null); }
  }

  const counts = useMemo(() => ({
    all: complaints.length,

    submitted: complaints.filter(
      (item) => item.status === "submitted"
    ).length,

    in_progress: complaints.filter(
      (item) =>
        ["in_progress", "awaiting_review"].includes(item.status)
    ).length,

    resolved: complaints.filter(
      (item) => item.status === "resolved"
    ).length,

  }), [complaints]);

  const filteredComplaints = useMemo(() => {

    const query = search.trim().toLowerCase();

    return complaints.filter((complaint) => {

      const matchesFilter = getFilterStatus(
        activeFilter,
        complaint.status
      );

      const matchesSearch =
        !query ||
        (complaint.title || "").toLowerCase().includes(query) ||
        (complaint.complaint_code || "").toLowerCase().includes(query);

      return matchesFilter && matchesSearch;

    });

  }, [complaints, activeFilter, search]);

  const offset = pageOffset(filteredComplaints.length, 10, requestedPage);
  const visibleComplaints = filteredComplaints.slice(offset, offset + 10);

  if (loading) {
    return (
      <div className="my-complaints-loading">
        Loading your complaints...
      </div>
    );
  }

  return (
    <main className="my-complaints-page">

        {/* Top Navigation */}
        <div className="my-complaints-topbar">

          <button
            type="button"
            className="my-complaints-back-link"
            onClick={() => navigate("/dashboard")}
          >
            ← Dashboard
          </button>

        </div>

        {/* Page Heading */}
        <section className="my-complaints-heading">

          <div>

          <h1>My Complaints</h1>

          <p>
            Track the status and updates of your complaints.
          </p>
        </div>

        <button
          type="button"
          className="my-complaints-primary"
          onClick={() => navigate("/file-complaint")}
        >
          + File a complaint
        </button>

      </section>

      {error && (
        <div className="my-complaints-error" role="alert">
          {error}

          <button
            type="button"
            onClick={() => window.location.reload()}
          >
            Retry
          </button>
        </div>
      )}

      {deleteError && <p role="alert">{deleteError}</p>}
      {message && <p role="status">{message}</p>}
      {!error && (
        <>
          <section className="my-complaints-toolbar">

            <div className="my-complaints-filters">

              {FILTERS.map((filter) => (

                <button
                  type="button"
                  key={filter.key}
                  className={
                    activeFilter === filter.key
                      ? "complaint-filter active"
                      : "complaint-filter"
                  }
                  onClick={() => changeFilters({ tab: filter.key === "all" ? "" : filter.key })}
                >
                  {filter.label}

                  <span>
                    {counts[filter.key]}
                  </span>

                </button>

              ))}

            </div>

            <div className="my-complaints-search">
              <span aria-hidden="true">⌕</span>

              <input
                type="search"
                placeholder="Search complaints..."
                value={search}
                onChange={(event) => changeFilters({ q: event.target.value })}
                aria-label="Search complaints"
              />
            </div>

          </section>

          <section className="my-complaints-table-card">

            <div className="my-complaints-table-wrapper">

              <table className="my-complaints-table">

                <thead>
                  <tr>
                    <th>#</th>
                    <th>Subject</th>
                    <th>Submitted On</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>

                <tbody>

                  {visibleComplaints.map((complaint, index) => (

                    <tr key={complaint.id}>

                      <td data-label="#">{offset + index + 1}</td>

                      <td className="complaint-subject" data-label="Subject">
                        <span className="complaint-subject-title" title={complaint.title}><CompactText text={complaint.title} to={`/complaint/${complaint.id}`} state={{ from: location.pathname + location.search }} /></span>
                        <small>
                          {complaint.complaint_code}
                        </small>
                      </td>

                      <td data-label="Submitted">
                        {formatDateTime(complaint.created_at)}
                      </td>

                      <td data-label="Status">
                        <span
                          className={`complaint-status ${complaint.status}`}
                        >
                          {formatStatus(complaint.status)}
                        </span>
                      </td>

                      <td data-label="Actions">
                        <div className="complaint-row-actions">
                        <button
                          type="button"
                          className="complaint-view-button"
                          onClick={() =>
                            navigate(`/complaint/${complaint.id}`, { state: { from: location.pathname + location.search } })
                          }
                        >
                          View Details →
                        </button>
                        {complaint.can_delete && <button type="button" className="delete-complaint-button" disabled={deleting !== null} onClick={() => deleteComplaint(complaint)}>{deleting === complaint.id ? "Deleting…" : "Delete"}</button>}
                        </div>
                      </td>

                    </tr>

                  ))}

                </tbody>

              </table>

              {filteredComplaints.length === 0 && (

                <div className="my-complaints-empty">

                  <h3>No complaints found</h3>

                  <p>
                    {search
                      ? "Try another search term."
                      : "There are no complaints in this view yet."}
                  </p>

                </div>

              )}

            </div>

            <div className="my-complaints-footer">
              <Pagination offset={offset} limit={10} total={filteredComplaints.length} suffix=" complaints" label="Complaint pages" onChange={nextOffset => {
                const next = new URLSearchParams(params);
                if (nextOffset) next.set("page", String(nextOffset / 10 + 1)); else next.delete("page");
                setParams(next);
              }} />
            </div>

          </section>
        </>
      )}

    </main>
  );
}
