import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { API_URL } from "../components/staff/session.js";

export function useAdminLive(onChange) {
  return useStaffLive("admin", onChange);
}

export function useStaffLive(role, onChange) {
  const navigate = useNavigate();
  const callback = useRef(onChange);
  const [arrivals, setArrivals] = useState([]);
  const [counts, setCounts] = useState(null);
  const [items, setItems] = useState([]);
  const [notifications, setNotifications] = useState(null);
  const [status, setStatus] = useState("Connecting…");
  useEffect(() => { callback.current = onChange; }, [onChange]);
  useEffect(() => {
    let socket, timer, stopped = false, attempts = 0, previous = null, known = null;
    function connect() {
      if (stopped) return;
      const url = new URL(`${API_URL}/api/${role}-inbox/live`);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      socket = new WebSocket(url);
      socket.onopen = () => { if (!stopped) { attempts = 0; setStatus("Live inbox"); } };
      socket.onmessage = event => {
        if (stopped) return;
        try {
          const snapshot = JSON.parse(event.data);
          if (snapshot.type !== `${role}_inbox` || !Array.isArray(snapshot.items)) return;
          const fingerprint = JSON.stringify(snapshot);
          if (fingerprint === previous) return;
          previous = fingerprint;
          const ids = new Set(snapshot.items.map(item => item.id));
          const added = known ? [...ids].filter(id => !known.has(id)) : [];
          known = ids;
          setCounts(snapshot.counts);
          setItems(snapshot.items);
          setNotifications(Array.isArray(snapshot.notifications)
            ? [...new Map(snapshot.notifications.map(item => [item.notification_id || item.id, item])).values()]
            : null);
          setArrivals(current => [...new Set([...current.filter(id => ids.has(id)), ...added])]);
          callback.current?.(snapshot);
        } catch { socket.close(); }
      };
      socket.onclose = event => {
        if (stopped) return;
        if (event.code === 1008) { navigate(`/login?as=${role}`, { replace: true }); return; }
        setStatus("Reconnecting…");
        timer = window.setTimeout(connect, Math.min(30000, 1000 * 2 ** attempts++));
      };
      socket.onerror = () => socket.close();
    }
    connect();
    return () => { stopped = true; window.clearTimeout(timer); socket?.close(); };
  }, [navigate, role]);
  return { items, notifications, arrivals, counts, status, clearArrivals: () => setArrivals([]), invalidateCounts: () => setCounts(null) };
}
