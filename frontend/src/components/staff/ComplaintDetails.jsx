import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { LoadingState, useApiData } from "./staffData";

const initialFilters = {
  q: "",
  status: "",
  department: "",
  escalated: false,
};

export default function ComplaintList({ copy, complaintsPath }) {
  const [draft, setDraft] = useState(initialFilters);
  const [filters, setFilters] = useState(initialFilters);
  const [offset, setOffset] = useState(0);
  const [options, setOptions] = useState({ statuses: [], departments: [] });

  const params = new URLSearchParams({ ...filters, offset: String(offset) });
  const result = useApiData(`/api/staff/complaints?${params}`);
  const data = result?.data;
  const labels = copy.complaints;

  useEffect(() => {
    if (data) setOptions(data.filters);
  }, [data]);

  function updateDraft(event) {
    const { name, type, value, checked } = event.target;

    setDraft((previous) => ({
      ...previous,
      [name]: type === "checkbox" ? checked : value,
    }));
  }

  function applyFilters(event) {
    event.preventDefault();
    setOffset(0);
    setFilters(draft);
  }

  return (
    <>
      <h1>{labels.heading}</h1>

      <form className="uv-panel uv-filters" onSubmit={applyFilters}>
        <label>
          {labels.search}
          <input
            name="q"
            value={draft.q}
            maxLength={100}
            placeholder={labels.search_placeholder}
            onChange={updateDraft}
          />
        </label>

        <label>
          {labels.status}
          <select name="status" value={draft.status} onChange={updateDraft}>
            <option value="">{labels.all_statuses}</option>
            {options.statuses.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>

        <label>
          {labels.department}
          <select name="department" value={draft.department} onChange={updateDraft}>
            <option value="">{labels.all_departments}</option>
            {options.departments.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>

        <label className="uv-check">
          <input
            name="escalated"
            type="checkbox"
            checked={draft.escalated}
            onChange={updateDraft}
          />
          {labels.escalated}
        </label>

        <button type="submit">{labels.apply_filters}</button>
      </form>

      {!data ? (
        <LoadingState result={result} label={copy.common.loading} />
      ) : (
        <section className="uv-panel uv-table">
          {data.items.length ? (
            <table>
              <thead>
                <tr>
                  <th>{labels.complaint}</th>
                  <th>{labels.department}</th>
                  <th>{labels.status}</th>
                  <th>{labels.screening}</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Link to={`${complaintsPath}/${item.id}`}>{item.title}</Link>
                      <small>{item.complaint_code}</small>
                    </td>
                    <td>{item.assigned_to || item.department}</td>
                    <td>
                      <span className="uv-badge">{item.status_label}</span>
                      {item.escalated_at && <small>{labels.escalated}</small>}
                    </td>
                    <td>{item.screening_label}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>{labels.empty}</p>
          )}

          {(data.offset > 0 || data.total > data.limit) && (
            <div className="uv-pagination">
              <button
                type="button"
                disabled={data.offset === 0}
                onClick={() => setOffset(Math.max(0, data.offset - data.limit))}
              >
                {labels.previous}
              </button>
              <span>{labels.page} {Math.floor(data.offset / data.limit) + 1}</span>
              <button
                type="button"
                disabled={data.offset + data.limit >= data.total}
                onClick={() => setOffset(data.offset + data.limit)}
              >
                {labels.next}
              </button>
            </div>
          )}
        </section>
      )}
    </>
  );
}