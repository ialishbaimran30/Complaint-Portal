export default function Pagination({
  offset,
  limit,
  total,
  onChange,
  label = "Pages",
  suffix = "",
  disabled = false,
}) {
  return (
    <nav className="student-pagination" aria-label={label}>
      <button
        type="button"
        disabled={disabled || offset === 0}
        onClick={() => onChange(Math.max(0, offset - limit))}
      >
        Previous
      </button>

      <span>
        {total ? `${offset + 1}–${Math.min(offset + limit, total)}` : "0"} of {total}{suffix}
      </span>

      <button
        type="button"
        disabled={disabled || offset + limit >= total}
        onClick={() => onChange(offset + limit)}
      >
        Next
      </button>
    </nav>
  );
}