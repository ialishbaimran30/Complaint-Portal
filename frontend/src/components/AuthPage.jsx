import { useEffect, useState } from "react";
import UetLogo from "./UetLogo.jsx";
import { Link, useNavigate, useSearchParams} from "react-router-dom";

const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

function getErrorMessage(data) {
  if (typeof data.detail === "string") {
    return data.detail;
  }

  if (Array.isArray(data.detail)) {
    return data.detail
      .map((item) => `${item.loc.at(-1)}: ${item.msg}`)
      .join(" ");
  }

  return data.message || "Request failed.";
}

function getConnectionError(error) {
  return error instanceof TypeError
    ? "Cannot connect to the backend. Please retry."
    : error.message;
}

export default function AuthPage({ mode }) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const requestedRole = searchParams.get("as");
  const staffRole =
    mode === "login" && (requestedRole === "admin" || requestedRole === "hod")
      ? requestedRole
      : null;
  const [page, setPage] = useState(null);
  const [user, setUser] = useState(null);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [attempt, setAttempt] = useState(0);

  // Load page content and check the existing login session.
  useEffect(() => {
    const controller = new AbortController();

    async function loadPage() {
      setLoading(true);
      setPage(null);
      setUser(null);
      setError("");
      setMessage("");
      setShowPassword(false);

      try {
        const response = await fetch(
          `${API_URL}/api/auth/page/${mode}${staffRole ? `?as_role=${staffRole}` : ""}`,
          {
            signal: controller.signal,
          }
        );

        const data = await response.json();

        if (!response.ok) {
          throw new Error(getErrorMessage(data));
        }

        const sessionResponse = await fetch(
          `${API_URL}/api/auth/me`,
          {
            credentials: "include",
            signal: controller.signal,
          }
        );

        let currentUser = null;

        if (sessionResponse.ok) {
          const sessionData = await sessionResponse.json();
          currentUser = sessionData.user;
        } else if (sessionResponse.status !== 401) {
          const sessionData = await sessionResponse.json();
          throw new Error(getErrorMessage(sessionData));
        }

        if (!controller.signal.aborted) {
    // If user is already logged in, open dashboard.
          if (currentUser && (!staffRole || currentUser.role === staffRole)) {
              navigate(currentUser.dashboard_path, { replace: true });
              return;
          }

            setPage(data);
            setUser(null);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(getConnectionError(err));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    loadPage();
    return () => controller.abort();
  }, [mode, attempt, navigate,staffRole]);

  // Submit the login or signup form.
  async function handleSubmit(event) {
    event.preventDefault();

    if (submitting) {
      return;
    }

    const form = event.currentTarget;
    const payload = Object.fromEntries(new FormData(form));
    if (staffRole) {
      payload.expected_role = staffRole;
    }

    setSubmitting(true);
    setError("");
    setMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/auth/${mode}`,
        {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(getErrorMessage(data));
      }

      form.reset();
      setShowPassword(false);

      // Redirect to dashboard after successful login.
      if (mode === "login") {
          sessionStorage.removeItem("univoice-submission");
          navigate(data.user.dashboard_path, { replace: true });
          return;
      }

      // Keep signup behavior separate.
      if (data.user) {
          setUser(data.user);
      }

      setMessage(data.message);
    } catch (err) {
      setError(getConnectionError(err));
    } finally {
      setSubmitting(false);
    }
  }

  // Delete the current login session.
  async function handleLogout() {
    if (submitting) {
      return;
    }

    setSubmitting(true);
    setError("");
    setMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/auth/logout`,
        {
          method: "POST",
          credentials: "include",
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(getErrorMessage(data));
      }

      setUser(null);
      setShowPassword(false);
      setMessage(data.message);
    } catch (err) {
      setError(getConnectionError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <style>{`
        .auth-page,
        .auth-page * {
          box-sizing: border-box;
        }

        .auth-page {
          --purple: #7354a5;
          --purple-hover: #5e418e;
          --text: #292238;
          --muted: #70697b;
          --border: #e7e0ef;

          display: flex;
          flex-direction: column;
          min-height: 100vh;
          min-height: 100dvh;
          background: #f8f6fc;
          color: var(--text);

          line-height: 1.5;
        }

        .auth-page a {
          color: var(--purple);
          text-decoration: none;
        }

        .auth-page a:hover {
          text-decoration: underline;
        }

        .auth-page :focus-visible {
          outline: 3px solid #a68bc8;
          outline-offset: 3px;
        }

        /* Header */

        .auth-header {
          display: flex;
          flex-shrink: 0;
          align-items: center;
          justify-content: space-between;
          gap: 16px;
          width: min(1120px, calc(100% - 40px));
          min-height: 68px;
          margin-inline: auto;
        }

        .auth-brand {
          display: inline-flex;
          align-items: center;
          gap: 10px;
          color: var(--text) !important;


          letter-spacing: -0.6px;
        }

        .auth-logo {
          display: grid;
          place-items: center;
          width: 35px;
          height: 35px;
          border-radius: 10px;
          background: var(--purple);
          color: white;
        }

        .auth-home {

        }

        /* Main integrated panel */

        .auth-main {
          width: min(920px, calc(100% - 40px));
          margin: auto;
          padding-block: 16px;
        }

        .auth-panel {
          display: grid;
          grid-template-columns: 0.9fr 1.1fr;
          padding: 12px;
          border: 1px solid var(--border);
          border-radius: 20px;
          background: white;
          box-shadow: 0 18px 55px rgba(76, 48, 110, 0.06);
        }

        /* Illustration on the left */

        .auth-info {
          display: flex;
          align-items: center;
          justify-content: center;
          min-width: 0;
          padding: 30px;
          border-radius: 13px;
          background: linear-gradient(
            145deg,
            #f4effc,
            #eae1f7
          );
        }

        .auth-art {
          position: relative;
          display: grid;
          place-items: center;
          width: 180px;
          height: 180px;
          border: 1px solid #d5c6e9;
          border-radius: 50%;
          background: #e2d6f0;

          line-height: 1;
        }

        .auth-art-badge {
          position: absolute;
          top: 6px;
          right: -6px;
          display: grid;
          place-items: center;
          width: 38px;
          height: 38px;
          border-radius: 11px;
          background: white;
          color: var(--purple);

          box-shadow: 0 5px 18px rgba(76, 48, 110, 0.08);
        }

        /* All text and form content on the right */

        .auth-form-side {
          min-width: 0;
          padding: 20px 30px;
        }

        .auth-introduction {
          margin-bottom: 16px;
        }

        .auth-introduction h2 {
          margin: 0 0 7px;
          color: var(--purple);

          line-height: 1.25;

          letter-spacing: -0.5px;
        }

        .auth-introduction p {
          margin: 0;
          color: var(--muted);

          line-height: 1.6;
        }

        .auth-eyebrow {
          margin: 0 0 6px;
          color: var(--purple);


          letter-spacing: 1.6px;
          text-transform: uppercase;
        }

        .auth-title {
          margin: 0 0 6px;

          line-height: 1.25;

          letter-spacing: -0.7px;
        }

        .auth-subtitle {
          margin: 0 0 16px;
          color: var(--muted);

        }

        /* Form fields */

        .auth-fields {
          display: grid;
          gap: 11px;
        }

        .auth-field {
          display: grid;
          gap: 5px;


        }

        .auth-field input {
          width: 100%;
          min-width: 0;
          min-height: 42px;
          padding: 9px 12px;
          border: 1px solid var(--border);
          border-radius: 8px;
          background: #fdfcfe;
          color: var(--text);


        }

        .auth-field input::placeholder {
          color: #8b8296;
        }

        .auth-field input:focus {
          border-color: var(--purple);
        }

        .auth-show-password {
          display: flex;
          align-items: center;
          gap: 8px;
          margin-top: 11px;
          color: var(--muted);

        }

        .auth-show-password input {
          width: 16px;
          height: 16px;
          margin: 0;
          accent-color: var(--purple);
        }

        .auth-submit {
          width: 100%;
          min-height: 43px;
          margin-top: 15px;
          padding: 10px 16px;
          border: 0;
          border-radius: 8px;
          background: var(--purple);
          color: white;



          cursor: pointer;
        }

        .auth-submit:hover {
          background: var(--purple-hover);
        }

        .auth-submit:disabled {
          opacity: 0.65;
          cursor: wait;
        }

        .auth-switch {
          margin: 16px 0 0;
          padding-top: 13px;
          border-top: 1px solid var(--border);
          color: var(--muted);

          text-align: center;
        }

        .auth-switch a {
          margin-left: 5px;

        }

        /* Messages and account details */

        .auth-error,
        .auth-success {
          margin: 12px 0 0;

          overflow-wrap: anywhere;
        }

        .auth-error {
          color: #a12b42;
        }

        .auth-success {
          color: #37644b;
        }

        .auth-account {
          display: grid;
          gap: 14px;
          margin-block: 20px;
        }

        .auth-account dt {
          color: var(--muted);

        }

        .auth-account dd {
          margin: 4px 0 0;

          overflow-wrap: anywhere;
        }

        .auth-footer {
          margin: 12px 0 0;
          color: var(--muted);

          text-align: center;
        }

        .auth-feedback {
          width: min(420px, calc(100% - 40px));
          margin: auto;
          padding-block: 40px;
          text-align: center;
        }

        /* Narrow desktop/tablet */

        @media (min-width: 601px) and (max-width: 800px) {
          .auth-panel {
            grid-template-columns: 0.7fr 1.3fr;
          }

          .auth-info {
            padding: 18px;
          }

          .auth-art {
            width: 130px;
            height: 130px;

          }

          .auth-form-side {
            padding: 20px;
          }
        }

        /* Short desktop windows */

        @media (min-width: 601px) and (max-height: 760px) {
          .auth-header {
            min-height: 56px;
          }

          .auth-main {
            padding-block: 8px;
          }

          .auth-form-side {
            padding-block: 14px;
          }

          .auth-introduction {
            margin-bottom: 11px;
          }

          .auth-introduction h2 {

          }

          .auth-subtitle {
            margin-bottom: 11px;
          }

          .auth-fields {
            gap: 8px;
          }

          .auth-switch {
            margin-top: 12px;
            padding-top: 10px;
          }
        }

        /* Mobile */

        @media (max-width: 600px) {
          .auth-header {
            min-height: 64px;
          }

          .auth-brand {
            gap: 7px;

          }

          .auth-home {

          }

          .auth-main {
            width: calc(100% - 24px);
            margin-inline: auto;
            margin-block: 0;
            padding-block: 10px;
          }

          .auth-panel {
            grid-template-columns: 1fr;
            padding: 10px;
          }

          .auth-info {
            padding: 18px;
          }

          .auth-art {
            width: 75px;
            height: 75px;

          }

          .auth-art-badge {
            width: 27px;
            height: 27px;

          }

          .auth-form-side {
            padding: 20px 12px;
          }

          .auth-field input {

          }
        }
      `}</style>

      <div className={`auth-page ${staffRole ? "" : "student-auth"}`}>
        {loading ? (
          <div className="auth-feedback" role="status">
            Loading...
          </div>
        ) : !page ? (
          <div className="auth-feedback">
            <p role="alert">{error}</p>

            <button
              type="button"
              className="auth-submit"
              onClick={() => setAttempt((value) => value + 1)}
            >
              Retry
            </button>
          </div>
        ) : (
          <>
            <header className="auth-header">
              <Link to="/" className="auth-brand">
                <UetLogo className="student-uet-logo" />

                {page.brand}
              </Link>

              <Link to="/" className="auth-home">
                {page.home_label}
              </Link>
            </header>

            <main className="auth-main">
              <div className="auth-panel">
                <aside className="auth-info" aria-label="UET Lahore">
                  <UetLogo className="auth-panel-logo" />
                  <div className="auth-panel-copy">
                    <h2>{page.panel_title}</h2>
                    <p>{page.panel_description}</p>
                    <ul className="auth-benefits">
                      {page.benefits.map(item => <li key={item.id}>
                        <span aria-hidden="true">✓</span><span>{item.text}</span>
                      </li>)}
                    </ul>
                  </div>
                </aside>
                {/* Right: all text and form content */}
                <section
                  className="auth-form-side"
                  aria-labelledby="auth-title"
                >
                  {staffRole && page.admin_notice && (
                    <div className="auth-admin-notice">
                      <strong>{page.admin_notice.title}</strong>
                      <span>{page.admin_notice.description}</span>
                    </div>
                  )}
                  <p className="auth-eyebrow">
                    {page.eyebrow}
                  </p>

                  <h1 id="auth-title" className="auth-title">
                    {user ? page.account_title : page.title}
                  </h1>

                  {user ? (
                    <>
                      <dl className="auth-account">
                        {page.account_labels.map((item) => (
                          <div key={item.name}>
                            <dt>{item.label}</dt>
                            <dd>{user[item.name]}</dd>
                          </div>
                        ))}
                      </dl>

                      <button
                        type="button"
                        className="auth-submit"
                        onClick={handleLogout}
                        disabled={submitting}
                      >
                        {submitting
                          ? page.busy_label
                          : page.logout_label}
                      </button>
                    </>
                  ) : (
                    <>
                      <p className="auth-subtitle">
                        {page.subtitle}
                      </p>

                      <form
                        key={mode}
                        onSubmit={handleSubmit}
                        onChange={() => {
                          setError("");
                          setMessage("");
                        }}
                      >
                        <div className="auth-fields">
                          {page.fields.map((field) => (
                            <label
                              key={field.name}
                              className="auth-field"
                            >
                              {field.label}

                              <input
                                name={field.name}
                                type={
                                  field.type === "password" &&
                                  showPassword
                                    ? "text"
                                    : field.type
                                }
                                placeholder={field.placeholder}
                                autoComplete={field.autocomplete}
                                minLength={field.min_length}
                                maxLength={field.max_length}
                                disabled={submitting}
                                required
                              />
                            </label>
                          ))}
                        </div>

                        <div className="auth-password-options"><label className="auth-show-password">
                          <input
                            type="checkbox"
                            checked={showPassword}
                            disabled={submitting}
                            onChange={(event) =>
                              setShowPassword(event.target.checked)
                            }
                          />

                          {page.show_password_label}
                        </label>
                        {mode === 'login' && <Link className="auth-forgot-password" to={staffRole ? `/staff/forgot-password?as=${staffRole}` : '/forgot-password'}>Forgot password?</Link>}
                        </div>
                        {mode === 'login' && searchParams.get('reset') === 'success' && <p role="status">Password reset successfully. Sign in with your {staffRole?'registered':'university'} email and new password.</p>}

                        <button
                          type="submit"
                          className="auth-submit"
                          disabled={submitting}
                        >
                          {submitting
                            ? page.busy_label
                            : page.submit_label}
                        </button>
                      </form>
                    </>
                  )}

                  {error && (
                    <p className="auth-error" role="alert">
                      {error}
                    </p>
                  )}

                  {message && (
                    <p
                      className="auth-success"
                      role="status"
                      aria-live="polite"
                    >
                      {message}
                    </p>
                  )}
                  {!user && !staffRole && (
                    <p className="auth-switch">
                      {page.switch_text}
                      <Link to={page.switch_path}>{page.switch_label}</Link>
                    </p>
                  )}

                </section>
              </div>

              <p className="auth-footer">
                {page.footer}
              </p>
            </main>
          </>
        )}
      </div>
    </>
  );
}
