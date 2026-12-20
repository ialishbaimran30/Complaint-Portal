import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import UetLogo from "../components/UetLogo.jsx";

const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

export default function Welcome() {
  const [content, setContent] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadWelcomePage() {
      setLoading(true);
      setError("");

      try {
        const response = await fetch(`${API_URL}/api/welcome`, {
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error("Welcome page load nahi ho saka.");
        }

        const data = await response.json();
        setContent(data);
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err.message === "Failed to fetch"
              ? "Backend cannot be connected. Try again!"
              : err.message
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    loadWelcomePage();

    return () => controller.abort();
  }, [attempt]);

  function renderLink(item, extraClass = "") {
    const className = [
      item.style === "text" ? "wp-nav-text" : "wp-button",
      item.style === "primary" ? "wp-primary" : "",
      extraClass,
    ]
      .filter(Boolean)
      .join(" ");
    if (item.items?.length) {
      return (
        <details key={item.id} className="wp-staff-dropdown">
          <summary className={className}>
            {item.label} <span aria-hidden="true">▾</span>
          </summary>

          <div className="wp-staff-options">
            {item.items.map((option) => (
              <Link
                key={option.id}
                to={option.href}
                onClick={(event) => {
                  event.currentTarget.closest("details")?.removeAttribute("open");
                }}
              >
                {option.label}
              </Link>
            ))}
          </div>
        </details>
      );
    }

    // Same-page links scroll to the matching section.
    if (item.href.startsWith("#")) {
      return (
        <a key={item.id} href={item.href} className={className}>
          {item.label}
        </a>
      );
    }

    // React Router handles application pages.
    return (
      <Link key={item.id} to={item.href} className={className}>
        {item.label}
      </Link>
    );
  }

  return (
    <>
      <style>{`
        .wp-page, .wp-page * {
          box-sizing: border-box;
        }

        .wp-page {
          --primary: #7354a5;
          --primary-hover: #5e418e;
          --soft: #eee7f8;
          --heading: #292238;
          --text: #70697b;
          --border: #e7e0ef;

          min-height: 100vh;
          background: #f8f6fc;
          color: var(--heading);
          font-family: "DM Sans", Arial, sans-serif;
          line-height: 1.6;
        }

        .wp-page a {
          color: inherit;
          text-decoration: none;
        }

        .wp-page :focus-visible {
          outline: 3px solid #a68bc8;
          outline-offset: 4px;
        }

        .wp-container {
          width: min(1120px, calc(100% - 48px));
          margin-inline: auto;
        }

        .wp-header {
          border-bottom: 1px solid var(--border);
        }

        .wp-nav {
          min-height: 88px;
          display: flex;
          justify-content: space-between;
          align-items: center;
          gap: 20px;
        }

        .wp-brand {
          display: flex;
          align-items: center;
          gap: 10px;
          font-size: 22px;
          font-weight: 700;
        }

        .wp-logo {
          display: grid;
          place-items: center;
          width: 38px;
          height: 38px;
          border-radius: 11px;
          background: var(--primary);
          color: white;
        }

        .wp-nav-links, .wp-actions {
          display: flex;
          align-items: center;
          flex-wrap: wrap;
          gap: 12px;
        }

        .wp-staff-dropdown {
          position: relative;
        }

        .wp-staff-dropdown summary {
          cursor: pointer;
          list-style: none;
          white-space: nowrap;
          gap: 8px;
        }

        .wp-staff-dropdown summary::-webkit-details-marker {
          display: none;
        }

        .wp-staff-options {
          position: absolute;
          inset-inline-end: 0;
          top: calc(100% + 8px);
          z-index: 10;
          min-width: 160px;
          padding: 5px;
          background: white;
          border: 1px solid #e5deeb;
          border-radius: 10px;
          box-shadow: 0 8px 22px #2520361a;
        }

        .wp-staff-options a {
          display: block;
          padding: 9px 12px;
          border-radius: 6px;
          color: #292238;
          text-decoration: none;
        }

        .wp-staff-options a:hover,
        .wp-staff-options a:focus-visible {
          background: #f0e9f8;
        }

        .wp-nav-text {
          margin-right: 12px;
          color: var(--text) !important;
          font-size: 14px;
        }

        .wp-button {
          display: inline-flex;
          justify-content: center;
          align-items: center;
          min-height: 46px;
          padding: 11px 20px;
          border: 1px solid var(--border);
          border-radius: 9px;
          background: transparent;
          color: var(--heading);
          font: inherit;
          font-size: 14px;
          font-weight: 600;
          text-align: center;
          cursor: pointer;
        }

        .wp-button:hover {
          background: var(--soft);
        }

        .wp-primary {
          background: var(--primary);
          border-color: var(--primary);
          color: white !important;
        }

        .wp-primary:hover {
          background: var(--primary-hover);
        }

        .wp-hero {
          display: grid;
          grid-template-columns: 1.08fr 1fr;
          align-items: center;
          gap: 65px;
          padding-block: 80px 70px;
        }

        .wp-eyebrow {
          margin: 0 0 18px;
          color: var(--primary);
          font-size: 11px;
          font-weight: 700;
          letter-spacing: 2px;
          text-transform: uppercase;
        }

        .wp-title {
          margin: 0 0 23px;
          font-size: clamp(36px, 4.7vw, 58px);
          line-height: 1.13;
          font-weight: 600;
          letter-spacing: -2px;
        }

        .wp-title span {
          display: block;
          color: var(--primary);
        }

        .wp-description {
          margin: 0 0 28px;
          color: var(--text);
          font-size: 16px;
          line-height: 1.8;
        }

        .wp-helper {
          margin-top: 18px;
          color: var(--text);
          font-size: 12px;
        }

        .wp-preview {
          padding: 27px;
          border: 1px solid var(--border);
          border-radius: 18px;
          background: white;
          box-shadow: 0 18px 55px rgba(76, 48, 110, 0.07);
        }

        .wp-preview-top {
          display: flex;
          justify-content: space-between;
          align-items: center;
          flex-wrap: wrap;
          gap: 10px;
          margin-bottom: 20px;
        }

        .wp-preview-label {
          color: var(--text);
          font-size: 10px;
          letter-spacing: 1px;
        }

        .wp-status {
          padding: 5px 11px;
          border-radius: 30px;
          background: var(--soft);
          color: var(--primary);
          font-size: 11px;
          font-weight: 600;
        }

        .wp-preview h2 {
          margin: 0 0 7px;
          font-size: 20px;
          font-weight: 600;
        }

        .wp-small {
          margin: 0;
          color: var(--text);
          font-size: 12px;
        }

        .wp-timeline {
          list-style: none;
          margin: 27px 0 0;
          padding: 0;
        }

        .wp-timeline li {
          position: relative;
          display: flex;
          gap: 14px;
          padding-bottom: 25px;
        }

        .wp-timeline li:last-child {
          padding-bottom: 0;
        }

        .wp-timeline li:not(:last-child)::before {
          content: "";
          position: absolute;
          left: 15px;
          top: 31px;
          bottom: 0;
          width: 1px;
          background: var(--border);
        }

        .wp-step-icon {
          flex: 0 0 31px;
          height: 31px;
          display: grid;
          place-items: center;
          border-radius: 50%;
          background: var(--soft);
          color: var(--primary);
        }

        .wp-step-icon.pending {
          background: #f4f1f7;
          color: #8c819a;
        }

        .wp-timeline h3 {
          margin: 2px 0 3px;
          font-size: 13px;
          font-weight: 600;
        }

        .wp-preview-note {
          margin: 24px 0 0;
          padding-top: 15px;
          border-top: 1px solid var(--border);
          color: var(--text);
          font-size: 11px;
          text-align: right;
        }

        .wp-process {
          padding-block: 35px 40px;
          border-top: 1px solid var(--border);
        }

        .wp-section-title {
          margin: 0 0 25px;
          font-size: 21px;
          font-weight: 600;
        }

        .wp-process-grid {
          display: grid;
          grid-template-columns: repeat(3, 1fr);
          gap: 32px;
        }

        .wp-process-item {
          display: flex;
          gap: 14px;
        }

        .wp-number {
          color: var(--primary);
          font-size: 12px;
          font-weight: 700;
          white-space: nowrap;
        }

        .wp-process-item h3 {
          margin: 0 0 7px;
          font-size: 14px;
          font-weight: 600;
        }

        .wp-process-item p {
          margin: 0;
          color: var(--text);
          font-size: 13px;
        }

        .wp-categories {
          padding-block: 25px 48px;
        }

        .wp-category-list {
          display: flex;
          flex-wrap: wrap;
          gap: 10px;
          list-style: none;
          padding: 0;
          margin: 0;
        }

        .wp-category-list li {
          padding: 9px 15px;
          border: 1px solid var(--border);
          border-radius: 8px;
          background: white;
          color: var(--text);
          font-size: 13px;
        }

        .wp-footer {
          border-top: 1px solid var(--border);
        }

        .wp-footer-content {
          display: flex;
          justify-content: space-between;
          flex-wrap: wrap;
          gap: 12px;
          padding-block: 23px;
          color: var(--text);
          font-size: 12px;
        }

        .wp-footer-content p {
          margin: 0;
        }

        .wp-feedback {
          padding: 80px 24px;
          text-align: center;
        }

        @media (max-width: 700px) {
          .wp-container {
            width: calc(100% - 36px);
          }

          .wp-nav {
            min-height: 78px;
            gap: 12px;
          }

          .wp-brand {
            font-size: 18px;
            gap: 7px;
          }

          .wp-logo {
            width: 32px;
            height: 32px;
          }

          .wp-nav-text {
            display: none;
          }

          .wp-nav-links {
            gap: 7px;
          }

          .wp-nav .wp-button {
            padding: 9px 11px;
            font-size: 12px;
          }

          .wp-hero {
            grid-template-columns: 1fr;
            gap: 32px;
            padding-block: 43px;
          }

          .wp-title {
            letter-spacing: -1px;
          }

          .wp-process-grid {
            grid-template-columns: 1fr;
            gap: 24px;
          }

          .wp-preview {
            padding: 22px;
          }
        }

        @media (max-width: 380px) {
          .wp-actions {
            align-items: stretch;
            flex-direction: column;
          }
        }
      `}</style>

      <div className="wp-page">
        {loading ? (
          <div className="wp-feedback" role="status">
            Loading welcome page...
          </div>
        ) : error ? (
          <div className="wp-feedback">
            <p role="alert">{error}</p>

            <button
              className="wp-button wp-primary"
              onClick={() => setAttempt((value) => value + 1)}
            >
              Try again
            </button>
          </div>
        ) : content ? (
          <>
            <header className="wp-header">
              <nav
                className="wp-container wp-nav"
                aria-label="Main navigation"
              >
                <Link to="/" className="wp-brand">
                  <UetLogo />

                  {content.brand.name}
                </Link>

                <div className="wp-nav-links">
                  {content.navigation.map((item) => renderLink(item))}
                </div>
              </nav>
            </header>

            <main className="wp-container">
              <section
                className="wp-hero"
                aria-labelledby="welcome-heading"
              >
                <div>
                  <p className="wp-eyebrow">
                    {content.hero.eyebrow}
                  </p>

                  <h1 id="welcome-heading" className="wp-title">
                    {content.hero.heading}
                    <span>{content.hero.highlight}</span>
                  </h1>

                  <p className="wp-description">
                    {content.hero.description}
                  </p>

                  <div className="wp-actions">
                    {content.hero.actions.map((item) =>
                      renderLink(item)
                    )}
                  </div>

                  <p className="wp-helper">
                    {content.hero.helper}
                  </p>
                </div>

                <aside
                  className="wp-preview"
                  aria-labelledby="preview-heading"
                >
                  <div className="wp-preview-top">
                    <span className="wp-preview-label">
                      {content.preview.label}
                      {" · "}
                      {content.preview.reference}
                    </span>

                    <span className="wp-status">
                      {content.preview.status}
                    </span>
                  </div>

                  <h2 id="preview-heading">
                    {content.preview.title}
                  </h2>

                  <p className="wp-small">
                    {content.preview.category}
                    {" · "}
                    {content.preview.department}
                  </p>

                  <ol className="wp-timeline">
                    {content.preview.steps.map((step) => (
                      <li key={step.id}>
                        <span
                          className={`wp-step-icon ${
                            step.completed ? "" : "pending"
                          }`}
                          aria-hidden="true"
                        >
                          {step.completed ? "✓" : "•"}
                        </span>

                        <div>
                          <h3>{step.title}</h3>
                          <p className="wp-small">
                            {step.description}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ol>

                  <p className="wp-preview-note">
                    {content.preview.note}
                  </p>
                </aside>
              </section>

              <section
                id="how-it-works"
                className="wp-process"
                aria-labelledby="process-heading"
              >
                <h2
                  id="process-heading"
                  className="wp-section-title"
                >
                  {content.process.heading}
                </h2>

                <div className="wp-process-grid">
                  {content.process.steps.map((step) => (
                    <div
                      key={step.id}
                      className="wp-process-item"
                    >
                      <span className="wp-number" aria-hidden="true">
                        {step.number} /
                      </span>

                      <div>
                        <h3>{step.title}</h3>
                        <p>{step.description}</p>
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section
                className="wp-categories"
                aria-labelledby="categories-heading"
              >
                <h2
                  id="categories-heading"
                  className="wp-section-title"
                >
                  {content.categories.heading}
                </h2>

                <ul className="wp-category-list">
                  {content.categories.items.map((category) => (
                    <li key={category.id}>
                      {category.name}
                    </li>
                  ))}
                </ul>
              </section>
            </main>

            <footer className="wp-footer">
              <div className="wp-container wp-footer-content">
                <p>{content.footer.text}</p>
                <p>{content.footer.tagline}</p>
              </div>
            </footer>
          </>
        ) : null}
      </div>
    </>
  );
}
