import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { API_URL, request } from "../components/staff/session.js";

export function useStudentNotifications() {
  const navigate = useNavigate();
  const [data, setData] = useState({ items: [], unread_count: 0 });
  const [status, setStatus] = useState("Connecting…");
  const [error, setError] = useState("");
  const dismissed = useRef(new Set());
  const read = useRef(new Set());
  const applySnapshot = useCallback((snapshot) => {
    const unique = new Map();
    for (const item of snapshot.items || []) {
      if (!dismissed.current.has(item.id)) unique.set(item.id, { ...item, is_read: item.is_read || read.current.has(item.id) });
    }
    const items = [...unique.values()].sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at) || b.id - a.id);
    setData({ items, unread_count: items.filter(item => !item.is_read).length });
  }, []);

  useEffect(() => {
    let stopped = false;
    let socket;
    let retry;
    let attempts = 0;
    const controller = new AbortController();
    function reconnect() {
      if (stopped) return;
      setStatus("Reconnecting…");
      retry = window.setTimeout(connect, Math.min(30_000, 1000 * 2 ** attempts++));
    }
    async function connect() {
      try {
        // Reconcile missed events and saved read/dismissal states before every
        // connection. The socket also starts with an authoritative snapshot.
        const snapshot = await request("/api/student/notifications", { signal: controller.signal });
        if (stopped) return;
        applySnapshot(snapshot);
        const url = new URL(`${API_URL}/api/student/notifications/ws`);
        url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
        socket = new WebSocket(url);
        socket.onopen = () => { if (!stopped) { attempts = 0; setStatus("Live updates"); setError(""); } };
        socket.onmessage = (event) => {
          if (stopped) return;
          try {
            const snapshot = JSON.parse(event.data);
            if (snapshot.type === "notifications") applySnapshot(snapshot);
          } catch { setError("Unable to read a live update. Reconnecting will restore your notifications."); }
        };
        socket.onclose = (event) => {
          if (stopped) return;
          if (event.code === 1008) { navigate("/login", { replace: true }); return; }
          reconnect();
        };
        socket.onerror = () => socket.close();
      } catch (failure) {
        if (stopped) return;
        if (failure.status === 401 || failure.status === 403) { navigate("/login", { replace: true }); return; }
        setError(failure.message);
        reconnect();
      }
    }
    connect();
    return () => { stopped = true; controller.abort(); window.clearTimeout(retry); socket?.close(); };
  }, [applySnapshot, navigate]);

  async function update(id, action) {
    try {
      const snapshot = await request(`/api/student/notifications/${id}`, { method: "PATCH", body: { action } });
      read.current.add(id);
      if (action === "dismiss") dismissed.current.add(id);
      applySnapshot(snapshot);
      setError("");
    } catch (failure) { setError(failure.message); }
  }
  return { ...data, status, error, update };
}
