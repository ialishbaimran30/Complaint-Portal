import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { request } from "./session";

export function useApiData(path, revision = 0, redirectOnUnauthorized = true) {
  const navigate = useNavigate();
  const [result, setResult] = useState(null);

  useEffect(() => {
    const controller = new AbortController();

    request(path, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setResult({ path, revision, data });
        }
      })
      .catch((error) => {
        if (controller.signal.aborted) return;

        if (error.status === 401 && redirectOnUnauthorized) {
          navigate("/login", { replace: true });
          return;
        }

        setResult({ path, revision, error });
      });

    return () => controller.abort();
  }, [path, revision, redirectOnUnauthorized, navigate]);

  if (result?.path !== path || result.revision !== revision) {
    return null;
  }

  return result;
}

export function LoadingState({ result, label }) {
  if (result?.error) {
    return <p role="alert">{result.error.message}</p>;
  }

  return <p role="status" aria-busy="true">{label}</p>;
}

export function formatDate(value) {
  return value ? new Date(value).toLocaleString() : "";
}