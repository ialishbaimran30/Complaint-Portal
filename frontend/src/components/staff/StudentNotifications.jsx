import { formatDate, LoadingState, useApiData } from "./staffData";

export default function StudentNotifications() {
  const result = useApiData("/api/guided/updates?limit=8");

  if (!result?.data) {
    return <LoadingState result={result} />;
  }

  return (
    <ul>
      {result.data.updates.map((update) => (
        <li key={update.id}>
          <strong>{update.title}</strong>
          <p>{update.message}</p>
          <small>{formatDate(update.updated_at)}</small>
        </li>
      ))}
    </ul>
  );
}