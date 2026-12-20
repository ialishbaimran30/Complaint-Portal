export default function InboxPagination({ offset, limit, total, disabled, onChange, previous = 'Previous', next = 'Next' }) {
  if (!total) return null;
  return <nav className="uvi-pagination" aria-label="Complaint pages">
    <span>{offset + 1}–{Math.min(offset + limit, total)} of {total}</span>
    <button type="button" disabled={disabled || offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>{previous}</button>
    <button type="button" disabled={disabled || offset + limit >= total} onClick={() => onChange(offset + limit)}>{next}</button>
  </nav>;
}
