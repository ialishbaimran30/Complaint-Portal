import { useEffect, useState } from "react";

export function useDebouncedSearch(value) {
  const [search, setSearch] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(value), 300);
    return () => window.clearTimeout(timer);
  }, [value]);
  return search.trim();
}
