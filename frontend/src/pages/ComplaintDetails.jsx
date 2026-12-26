
import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import "../App.css";
import { uniqueAnswers } from "../services/studentPresentation.js";
import { complaintReturn } from "../services/complaintNavigation.js";

const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

function formatStatus(status) {
  const labels = {
    submitted: "Submitted",
    in_progress: "In Progress",
    acknowledged: "Acknowledged",
    accepted: "Accepted",
    awaiting_review: "Awaiting Your Review",
    resolved: "Resolved",
    rejected: "Rejected",
  };

  return labels[status] ||
    status?.replaceAll("_", " ") ||
    "Unknown";
}

function formatDate(value) {
  if (!value) return "Date unavailable";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }

  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getHistory(data) {
  return (
    data?.updates ||
    data?.activity_history ||
    data?.activities ||
    data?.history ||
    data?.timeline ||
    []
  );
}

export default function ComplaintDetails() {
  const navigate = useNavigate();
  const location = useLocation();
  const back = complaintReturn(location.state?.from);
  const { id } = useParams();

  const [complaint, setComplaint] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function fetchDetails(background = false) {
      if (!background) {
        setLoading(true);
        setError("");
      }
      try {
        const response = await fetch(
          `${API_URL}/api/guided/complaints/${id}`,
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
              : "Unable to load complaint details."
          );
        }

        if (!controller.signal.aborted) {
          setComplaint(data.complaint || data);
        }

      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err.message || "Unable to load complaint details.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    let timer;
    async function refreshProgress(background = false) {
      if (!background || document.visibilityState === "visible") {
        await fetchDetails(background);
      }

      if (!controller.signal.aborted) {
        timer = window.setTimeout(() => refreshProgress(true), 5000);
      }
    }

    refreshProgress();

    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };}, [id, navigate]);

  if (loading) {
    return (
      <div className="complaint-detail-loading">
        Loading complaint details...
      </div>
    );
  }

  if (error || !complaint) {
    return (
      <main className="complaint-detail-page">
        <button
          className="complaint-back-button"
          onClick={() => navigate(back.path)}
        >
          ← {back.label}
        </button>

        <div className="complaint-detail-error">
          {error || "Complaint not found."}
        </div>
      </main>
    );
  }

  const history = getHistory(complaint);

  const answers = uniqueAnswers(complaint);

  const attachments =
    complaint.attachments ||
    complaint.files ||
    [];

  return (
    <main className="complaint-detail-page">

      {/* TOP HEADER */}

      <div className="complaint-detail-header">

        <button
          type="button"
          className="complaint-back-button"
          onClick={() => navigate(back.path)}
        >
          ← {back.label}
        </button>

        <button
          type="button"
          className="complaint-print-button"
          onClick={() => window.print()}
        >
          Print Details
        </button>

      </div>

      {/* DETAILS GRID */}

      <section className="complaint-detail-grid">

        {/* LEFT: COMPLAINT SUMMARY */}

        <aside className="complaint-summary-card">

          <div className="complaint-summary-icon">
            ♧
          </div>

          <h2>Complaint Summary</h2>

          <span
            className={`complaint-status ${complaint.status}`}
          >
            {formatStatus(complaint.status)}
          </span>

          <div className="complaint-summary-info">
            {(complaint.escalated_at || complaint.escalation_available_at) && <div>
              <span>{complaint.escalated_at ? 'Escalated On' : 'Scheduled Escalation'}</span>
              <strong>{formatDate(complaint.escalated_at || complaint.escalation_available_at)}</strong>
            </div>}

            <div>
              <span>Complaint ID</span>
              <strong>
                {complaint.complaint_code || complaint.id}
              </strong>
            </div>

            <div>
              <span>Submitted On</span>
              <strong>
                {formatDate(complaint.created_at)}
              </strong>
            </div>

            <div>
              <span>Last Updated</span>
              <strong>
                {formatDate(
                  complaint.updated_at || complaint.created_at
                )}
              </strong>
            </div>

          </div>

        </aside>

        {/* CENTER: COMPLETE COMPLAINT INFORMATION */}

        <section className="complaint-information-card">

          <h1>
            {complaint.title || "Complaint Details"}
          </h1>
          {complaint.rejection_reason && <section className="student-rejection-reason"><h2>Reason for rejection</h2><p>{complaint.rejection_reason}</p></section>}

          <section className="complaint-information-section">
            <h2>Complaint information</h2>
            <dl className="student-qa">
              {answers.map((item, index) => <div key={index}>
                <dt>{item.question}</dt><dd>{item.answer}</dd>
              </div>)}
            </dl>
          </section>

          {/* ATTACHMENTS */}

          {Array.isArray(attachments) && attachments.length > 0 && (
            <div className="complaint-information-section">

              <h3>Supporting Documents</h3>

              <div className="complaint-attachment-list">

                {attachments.map((file, index) => {
                  const fileName =
                    typeof file === "string"
                      ? file
                      : file.filename || file.name || `Attachment ${index + 1}`;

                  const fileUrl =
                    typeof file === "object"
                      ? file.preview_url
                      : null;

                  return (
                    <div className="complaint-attachment" key={index}>

                      <div>
                        <strong>{fileName}</strong>
                        {file.file_size && (
                          <small>
                            {(file.file_size / 1024).toFixed(1)} KB
                          </small>
                        )}
                      </div>

                      {fileUrl && (
                        <button
                          type="button"
                          onClick={() =>
                            window.open(
                              `${API_URL}${fileUrl}`,
                              "_blank",
                              "noopener,noreferrer"
                            )
                          }
                        >
                          View Evidence ↗
                        </button>
                      )}

                    </div>
                  );
                })}

              </div>

            </div>
          )}

        </section>

        {/* RIGHT: ACTIVITY HISTORY */}

        <aside className="complaint-timeline-card">

          <h2>Activity History</h2>

          {history.length > 0 ? (

            <div className="complaint-timeline">

              {history.map((activity, index) => (

                <div
                  className="complaint-timeline-item"
                  key={activity.id || index}
                >

                  <div className="complaint-timeline-marker">
                    <span />
                  </div>

                  <div className="complaint-timeline-content">

                    <h4>
                      {activity.title ||
                        activity.action ||
                        activity.event_type ||
                        activity.status
                          ? formatStatus(
                              activity.title ||
                              activity.action ||
                              activity.event_type ||
                              activity.status
                            )
                          : "Complaint Update"}
                    </h4>

                    <p>
                      {activity.description ||
                        activity.message ||
                        activity.note ||
                        activity.event_type ||
                        "Complaint activity recorded."}
                    </p>

                    <small>
                      {formatDate(
                        activity.created_at ||
                        activity.timestamp ||
                        activity.updated_at
                      )}
                    </small>

                  </div>

                </div>

              ))}

            </div>

          ) : (

            <p className="complaint-timeline-empty">
              No activity history is available yet.
            </p>

          )}

        </aside>

      </section>

    </main>
  );
}
