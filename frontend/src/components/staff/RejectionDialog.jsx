import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import WordLimitedTextarea from "../WordLimitedTextarea.jsx";
import { wordLimitError } from "../../services/textLimits.js";

export default function RejectionDialog({ title, complaints = [], pending, error, onConfirm, onCancel, onMore }) {
  const dialog = useRef(null);
  const [reason, setReason] = useState("");
  useEffect(() => {
    const element = dialog.current;
    if (element.showModal) element.showModal(); else element.setAttribute("open", "");
    element.querySelector("textarea").focus();
    return () => element.close?.();
  }, []);
  return <dialog ref={dialog} className="uvi-rejection-view" aria-labelledby="rejection-heading"
    onCancel={event => { event.preventDefault(); if (!pending) onCancel(); }}>
    <form onSubmit={event => {
      event.preventDefault();
      if (reason.trim() && !pending && !wordLimitError(reason)) onConfirm(reason.trim());
    }}>
      <h2 id="rejection-heading">Reject complaint</h2>{!complaints.some(complaint => complaint.complaint_code === title) && <p>{title}</p>}
      <div className="uvi-rejection-previews">{complaints.map(complaint => {
        const text = String(complaint.text || "");
        const shortened = text.length > 180;
        return <p key={complaint.id}><strong>{complaint.complaint_code}</strong><br />
          {shortened ? text.slice(0, 180).trimEnd() : text}
          {shortened && <> <Link to={complaint.detailsUrl} aria-disabled={pending}
            onClick={event => { event.preventDefault(); if (!pending) onMore(complaint); }}>… more</Link></>}
        </p>;
      })}</div>
      <p>The rejection reason will be visible to the student.</p>
      <label>Reason for rejection<WordLimitedTextarea name="reason" label="Rejection reason" required maxLength={3000} disabled={pending}
        value={reason} onChange={event => setReason(event.target.value)} /></label>
      {error && <p role="alert" className="uvi-error">{error}</p>}
      <div className="uvi-actions">
        <button type="submit" className="uvi-danger" disabled={pending || !reason.trim() || !!wordLimitError(reason)}>Confirm Rejection</button>
        <button type="button" onClick={onCancel} disabled={pending}>Cancel</button>
      </div>
    </form>
  </dialog>;
}
