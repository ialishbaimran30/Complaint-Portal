import { useEffect, useRef } from "react";

export default function DashboardRemovalDialog({ complaint, pending, error, onConfirm, onCancel }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    if (element.showModal) element.showModal(); else element.setAttribute("open", "");
    element.querySelector("button").focus();
    return () => element.close?.();
  }, []);
  return <dialog ref={dialog} className="uvi-rejection-view" aria-labelledby="removal-heading"
    onCancel={event => { event.preventDefault(); if (!pending) onCancel(); }}>
    <h2 id="removal-heading">Remove from dashboard?</h2>
    <p>{complaint.complaint_code} · {complaint.title}</p>
    <p>This hides the complaint from the Admin dashboard for all Admins. The complaint, student and HOD access, history, and escalation remain available.</p>
    {error && <p role="alert" className="uvi-error">{error}</p>}
    <div className="uvi-actions">
      <button type="button" onClick={onCancel} disabled={pending}>Cancel</button>
      <button type="button" className="uvi-danger" onClick={onConfirm} disabled={pending}>Remove from dashboard</button>
    </div>
  </dialog>;
}
