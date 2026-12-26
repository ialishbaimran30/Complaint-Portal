import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const MAX_FILES = 3;
const MAX_FILE_SIZE = 5 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "webp"];

function errorMessage(data, fallback) {
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) return data.detail.map((x) => x.msg).join(" ");
  return fallback;
}

export default function GuidedComplaint() {
  const navigate = useNavigate();
  const fileInputRef = useRef(null);
  const formCardRef = useRef(null);
  const scrollBeforePickerRef = useRef(0);

  const [types, setTypes] = useState([]);
  const [selectedType, setSelectedType] = useState(null);
  const [questions, setQuestions] = useState([]);
  const [answers, setAnswers] = useState({});
  const [attachments, setAttachments] = useState([]);
  const [attachmentError, setAttachmentError] = useState("");
  const [step, setStep] = useState(1);
  const [loading, setLoading] = useState(true);
  const [loadingQuestions, setLoadingQuestions] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [isAnonymous, setIsAnonymous] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    async function loadTypes() {
      setLoading(true);
      try {
        const response = await fetch(`${API_URL}/api/guided/types`, {
          credentials: "include",
          signal: controller.signal,
        });
        if (response.status === 401) {
          navigate("/login", { replace: true });
          return;
        }
        const data = await response.json();
        if (!response.ok) throw new Error(errorMessage(data, "Unable to load complaint types."));
        if (!Array.isArray(data)) throw new Error("Unexpected complaint types response.");
        if (!controller.signal.aborted) setTypes(data);
      } catch (err) {
        if (!controller.signal.aborted) setError(err.message || "Unable to load complaint types.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadTypes();
    return () => controller.abort();
  }, [navigate]);

  async function selectType(type) {
    if (loadingQuestions) return;
    setLoadingQuestions(true);
    setError("");
    setAttachmentError("");
    try {
      const response = await fetch(`${API_URL}/api/guided/types/${type.id}/questions`, {
        credentials: "include",
      });
      if (response.status === 401) {
        navigate("/login", { replace: true });
        return;
      }
      const data = await response.json();
      if (!response.ok) throw new Error(errorMessage(data, "Could not load questions."));
      if (!Array.isArray(data.questions) || data.questions.length === 0) {
        throw new Error("No questions configured for this concern.");
      }
      setSelectedType(type);
      setQuestions(data.questions);
      setAnswers({});
      setAttachments([]);
      if (fileInputRef.current) fileInputRef.current.value = "";
      setStep(2);
      if (formCardRef.current) formCardRef.current.scrollTop = 0;
    } catch (err) {
      setError(err.message || "Could not load questions.");
    } finally {
      setLoadingQuestions(false);
    }
  }

  async function handleLogout() {
  try {
    const response = await fetch(`${API_URL}/api/auth/logout`, {
      method: "POST",
      credentials: "include",
    });

    if (!response.ok) {
      throw new Error("Logout failed. Please try again.");
    }

    navigate("/login", { replace: true });
  } catch (err) {
    setError(err.message);
  }}

  function backToTypes() {
    if (submitting) return;
    setStep(1);
    setError("");
    setAttachmentError("");
    if (formCardRef.current) formCardRef.current.scrollTop = 0;
  }

  function changeAnswer(key, value) {
    setAnswers((previous) => ({ ...previous, [key]: value }));
  }

  function openFilePicker() {
    if (submitting || !fileInputRef.current) return;
    scrollBeforePickerRef.current = formCardRef.current?.scrollTop || 0;
    fileInputRef.current.click();
  }

  function restoreFormScroll() {
    requestAnimationFrame(() => {
      if (formCardRef.current) formCardRef.current.scrollTop = scrollBeforePickerRef.current;
    });
  }

  function handleAttachments(event) {
    const incoming = Array.from(event.target.files || []);
    event.target.value = "";
    if (!incoming.length) {
      restoreFormScroll();
      return;
    }
    const next = [...attachments, ...incoming];
    if (next.length > MAX_FILES) {
      setAttachmentError(`You can upload up to ${MAX_FILES} files.`);
      restoreFormScroll();
      return;
    }
    for (const file of next) {
      const extension = file.name.split(".").pop()?.toLowerCase();
      if (!ALLOWED_EXTENSIONS.includes(extension)) {
        setAttachmentError("Only PDF, JPG, PNG and WEBP files are supported.");
        restoreFormScroll();
        return;
      }
      if (!file.size || file.size > MAX_FILE_SIZE) {
        setAttachmentError("Each file must be non-empty and no larger than 5 MB.");
        restoreFormScroll();
        return;
      }
    }
    setAttachments(next);
    setAttachmentError("");
    restoreFormScroll();
  }

  function removeAttachment(index) {
    setAttachments((previous) => previous.filter((_, i) => i !== index));
    setAttachmentError("");
  }

  async function handleDeleteComplaint(complaintId) {
  const confirmed = window.confirm(
    "Are you sure? This complaint will be permanently deleted and cannot be recovered."
  );

  if (!confirmed) return;

  try {
    const response = await fetch(
      `${API_URL}/api/guided/complaints/${complaintId}`,
      {
        method: "DELETE",
        credentials: "include",
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || "Could not delete complaint.");
    }

    // Refresh complaint list from backend.
    await loadComplaints();
  } catch (err) {
    setError(err.message);
  }}

  async function submitComplaint(event) {
    event.preventDefault();
    if (!selectedType || submitting || attachmentError) return;
    setSubmitting(true);
    setError("");
    try {
      const formData = new FormData();
      formData.append("type_id", String(selectedType.id));
      formData.append("answers", JSON.stringify(answers));
      formData.append("is_anonymous", isAnonymous.toString());
      attachments.forEach((file) => formData.append("attachments", file));

      const response = await fetch(`${API_URL}/api/guided/submit`, {
        method: "POST",
        credentials: "include",
        body: formData,
      });
      if (response.status === 401) {
        navigate("/login", { replace: true });
        return;
      }
      const data = await response.json();
      if (!response.ok) throw new Error(errorMessage(data, "Could not submit complaint."));
      navigate("/dashboard", {
        replace: true,
        state: { complaintCreated: true, complaintCode: data.complaint?.complaint_code },
      });
    } catch (err) {
      setError(err.message || "Submission failed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="guided-page">
      <div className="guided-container">
        <header className="guided-topbar">
          <button type="button" className="guided-back-link" onClick={() => step === 2 ? backToTypes() : navigate("/dashboard") }>
            ← {step === 2 ? "Change concern" : "Dashboard"}
          </button>
          <span>STUDENT WORKSPACE</span>
          <button
            type="button"
            className="guided-logout-button"
            onClick={handleLogout}
          >
            Log out
          </button>
        </header>

        <div className="guided-heading">
          <p>GUIDED COMPLAINT SUBMISSION</p>
          <h1>{step === 1 ? "How can we help you today?" : selectedType?.name}</h1>
          <span>{step === 1 ? "Select the concern that best describes your situation." : "Please answer the questions below."}</span>
        </div>

        <div className="guided-progress" aria-label="Submission progress">
          <div className="current"><span>1</span> Choose concern</div>
          <div className={step === 2 ? "current" : ""}><span>2</span> Share details</div>
        </div>

        <div className="guided-grid">
          <section className="guided-form-card" ref={formCardRef}>
            {step === 1 ? (
              <>
                <h2>What would you like to report?</h2>
                {loading ? <p role="status">Loading concern types...</p> : (
                  <div className="guided-type-list">
                    {types.map((type) => (
                      <button key={type.id} type="button" className="guided-type-button" disabled={loadingQuestions} onClick={() => selectType(type)}>
                        <div><strong>{type.name}</strong><small>{type.description}</small></div>
                        <span aria-hidden="true">→</span>
                      </button>
                    ))}
                    {!error && types.length === 0 && <div className="guided-empty"><h3>Concern types unavailable</h3><p>No complaint types have been configured yet.</p></div>}
                  </div>
                )}
              </>
            ) : (
              <form onSubmit={submitComplaint}>
                <h2>{selectedType?.name}</h2>
                {questions.map((question) => (
                  <div className="guided-field" key={question.id}>
                    <label htmlFor={`guided-${question.id}`}>{question.label}{question.required && " *"}</label>
                    {question.input_type === "textarea" ? (
                      <textarea id={`guided-${question.id}`} value={answers[question.field_key] || ""} onChange={(e) => changeAnswer(question.field_key, e.target.value)} placeholder={question.placeholder || ""} rows={5} maxLength={5000} required={Boolean(question.required)} disabled={submitting} />
                    ) : question.input_type === "select" ? (
                      <select id={`guided-${question.id}`} value={answers[question.field_key] || ""} onChange={(e) => changeAnswer(question.field_key, e.target.value)} required={Boolean(question.required)} disabled={submitting}>
                        <option value="">Select an option</option>
                        {(question.options || []).map((option) => <option key={option} value={option}>{option}</option>)}
                      </select>
                    ) : (
                      <input id={`guided-${question.id}`} type={question.input_type === "date" ? "date" : "text"} value={answers[question.field_key] || ""} onChange={(e) => changeAnswer(question.field_key, e.target.value)} placeholder={question.placeholder || ""} maxLength={question.input_type === "date" ? undefined : 200} required={Boolean(question.required)} disabled={submitting} />
                    )}
                  </div>
                ))}

                <div className="guided-anonymous-section">
                  <label className="guided-anonymous-option">
                    <input
                      type="checkbox"
                      checked={isAnonymous}
                      onChange={(e) => setIsAnonymous(e.target.checked)}
                      disabled={submitting}
                    />

                    <span>
                      <strong>Submit this complaint anonymously</strong>
                      <small>
                        Your identity will be hidden from complaint reviewers
                        and will not be displayed with your complaint.
                        You can still track its progress from your account.
                      </small>
                    </span>
                  </label>
                </div>
    
                <div className="guided-attachment-section">
                  <div className="guided-attachment-heading"><h3>Supporting evidence</h3><span>Optional</span></div>
                  <p className="guided-attachment-description">Attach screenshots or documents that may help explain your concern.</p>
                  <input ref={fileInputRef} className="guided-file-input" type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" multiple tabIndex={-1} aria-label="Choose supporting files" onChange={handleAttachments} disabled={submitting} />
                  <button type="button" className="guided-upload-area" onClick={openFilePicker} disabled={submitting || attachments.length >= MAX_FILES}>
                    <span className="guided-upload-icon" aria-hidden="true">↑</span>
                    <strong>Choose supporting files</strong>
                    <small>PDF, JPG, PNG, WEBP · Maximum 3 files · 5 MB each</small>
                  </button>
                  {attachments.length > 0 && (
                    <div className="guided-attachment-list" aria-live="polite">
                      {attachments.map((file, index) => (
                        <div className="guided-attachment-item" key={`${file.name}-${file.size}-${index}`}>
                          <div><strong>{file.name}</strong><small>{(file.size / (1024 * 1024)).toFixed(2)} MB</small></div>
                          <button type="button" onClick={() => removeAttachment(index)} disabled={submitting} aria-label={`Remove ${file.name}`}>×</button>
                        </div>
                      ))}
                    </div>
                  )}
                  {attachmentError && <p className="guided-error" role="alert">{attachmentError}</p>}
                </div>

                <div className="guided-form-actions">
                  <button type="button" className="guided-secondary-button" onClick={backToTypes} disabled={submitting}>Back</button>
                  <button type="submit" className="guided-primary-button" disabled={submitting || Boolean(attachmentError)}>{submitting ? "Submitting..." : "Submit complaint"}</button>
                </div>
              </form>
            )}
            {error && <p className="guided-error" role="alert">{error}</p>}
          </section>

          <aside className="guided-help-card">
            <div className="guided-help-icon" aria-hidden="true">✓</div>
            <h3>We're here to listen.</h3>
            <p>Your concern will be routed to the appropriate university team.</p>
            <div className="guided-help-divider" />
            <div className="guided-help-row"><span>✓</span><p>Private student account</p></div>
            <div className="guided-help-row"><span>✓</span><p>Track your complaint progress</p></div>
            <div className="guided-help-row"><span>✓</span><p>Receive updates through your dashboard</p></div>
          </aside>
        </div>
      </div>
    </main>
  );
}
