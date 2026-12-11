import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Incident, Notification, Snapshot } from "./types";

/** Snapshot + live WebSocket stream (incident steps, push notifications, refresh signals). */
export function useLive() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [connected, setConnected] = useState(false);
  const [incoming, setIncoming] = useState<Notification | null>(null);
  const [resetTick, setResetTick] = useState(0);
  const refreshTimer = useRef<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      setSnap(await api.snapshot());
    } catch {
      /* backend restarting – the socket reconnect will retry */
    }
  }, []);

  const scheduleRefresh = useCallback(() => {
    if (refreshTimer.current) return;
    refreshTimer.current = window.setTimeout(() => {
      refreshTimer.current = null;
      refresh();
    }, 120);
  }, [refresh]);

  // Initial load + polling fallback whenever the live socket is down.
  useEffect(() => {
    refresh();
    if (connected) return;
    const t = window.setInterval(refresh, 3000);
    return () => window.clearInterval(t);
  }, [connected, refresh]);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: number | undefined;
    let ping: number | undefined;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onopen = () => {
        setConnected(true);
        refresh();
        ping = window.setInterval(() => ws?.readyState === 1 && ws.send("ping"), 20000);
      };
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.type === "refresh") scheduleRefresh();
        else if (msg.type === "reset") { setIncoming(null); setResetTick((t) => t + 1); scheduleRefresh(); }
        else if (msg.type === "incident") {
          const inc: Incident = msg.incident;
          setSnap((s) => {
            if (!s) return s;
            const rest = s.incidents.filter((i) => i.id !== inc.id);
            return { ...s, incidents: [inc, ...rest].sort((a, b) => b.created_at.localeCompare(a.created_at)) };
          });
        } else if (msg.type === "notification") {
          const n: Notification = msg.notification;
          if (n.customer_id === "C001") setIncoming(n);
          scheduleRefresh();
        }
      };
      ws.onclose = () => {
        setConnected(false);
        window.clearInterval(ping);
        if (!closed) retry = window.setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(retry);
      window.clearInterval(ping);
      ws?.close();
    };
  }, [refresh, scheduleRefresh]);

  return { snap, connected, refresh, incoming, clearIncoming: () => setIncoming(null), resetTick };
}
