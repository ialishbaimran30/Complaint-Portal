import { Link } from "react-router-dom";
import { formatDate, LoadingState, useApiData } from "./staffData";

export function StaffDashboard({ copy, complaintsPath }) {
  const result = useApiData("/api/staff/dashboard");

  return (
    <>
      <h1>{copy.dashboard.heading}</h1>

      {result?.data ? (
        <div className="uv-cards">
          {result.data.cards.map((card) => (
            <section className="uv-panel" key={card.label}>
              <span>{card.label}</span>
              <strong>{card.value}</strong>
            </section>
          ))}
        </div>
      ) : (
        <LoadingState result={result} label={copy.common.loading} />
      )}

      <Link to={complaintsPath}>{copy.dashboard.view_complaints} →</Link>
    </>
  );
}

export function StaffNotifications({ copy }) {
  const result = useApiData("/api/staff/alerts");

  return (
    <>
      <h1>{copy.notifications.heading}</h1>

      {result?.data ? (
        <section className="uv-panel">
          {result.data.length ? (
            <ul className="uv-history">
              {result.data.map((alert) => (
                <li key={alert.id}>
                  <Link to={alert.path}>{alert.label} · {alert.code}</Link>
                  <small>{formatDate(alert.created_at)}</small>
                </li>
              ))}
            </ul>
          ) : (
            <p>{copy.notifications.empty}</p>
          )}
        </section>
      ) : (
        <LoadingState result={result} label={copy.common.loading} />
      )}
    </>
  );
}