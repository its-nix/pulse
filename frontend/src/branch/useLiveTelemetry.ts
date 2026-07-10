import { useEffect, useRef, useState } from "react";

/** One rolling-buffer sample for the live current chart (PRD §4.1 live tier). */
export interface LiveSample {
  ts: string;
  amps: number;
}

interface LiveFrame {
  ts: string;
  values: Record<string, number>;
}

const BUFFER_SIZE = 30; // ~60s at the backend's ~2s tick
const BACKOFF_START_MS = 1000;
const BACKOFF_CAP_MS = 5000;

/**
 * Live per-branch current telemetry over `/api/ws/branch/{id}` (PRD §4.1).
 *
 * Opens a socket whenever `branchId` is set and `phasePoints` is non-empty; each incoming
 * frame's `values` are reduced over `phasePoints` to a single amps figure
 * (`Σ values[point.id]/100 × phaseNominalAmps`) and pushed onto a 30-sample rolling buffer.
 * Reconnects on unexpected close with 1s→2s→4s→5s-capped backoff (reset after a successful
 * open); never reconnects after an intentional close (unmount or a `branchId`/point-set change).
 *
 * `phasePoints`/`phaseNominalAmps` are read through refs inside the socket handlers so the
 * effect only depends on `branchId` and the point-id set — a caller passing a fresh array
 * literal each render (e.g. `.filter(...)` inline) doesn't tear the socket down every render.
 */
export function useLiveTelemetry(
  branchId: number | null,
  phasePoints: { id: number }[] | null,
  phaseNominalAmps: number,
): { buffer: LiveSample[]; connected: boolean } {
  const [buffer, setBuffer] = useState<LiveSample[]>([]);
  const [connected, setConnected] = useState(false);

  const phasePointsRef = useRef(phasePoints);
  phasePointsRef.current = phasePoints;
  const phaseNominalAmpsRef = useRef(phaseNominalAmps);
  phaseNominalAmpsRef.current = phaseNominalAmps;

  const pointIdsKey = phasePoints && phasePoints.length > 0 ? [...phasePoints].map((p) => p.id).sort((a, b) => a - b).join(",") : "";

  useEffect(() => {
    setBuffer([]);
    setConnected(false);

    if (!branchId || !pointIdsKey) return;

    let intentionalClose = false;
    let backoffMs = BACKOFF_START_MS;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let currentSocket: WebSocket | undefined;

    const connect = () => {
      const protocol = location.protocol === "https:" ? "wss" : "ws";
      const socket = new WebSocket(`${protocol}://${location.host}/api/ws/branch/${branchId}`);

      socket.onopen = () => {
        backoffMs = BACKOFF_START_MS;
        setConnected(true);
      };

      socket.onmessage = (event) => {
        try {
          const frame = JSON.parse(event.data) as LiveFrame;
          const points = phasePointsRef.current ?? [];
          const nominal = phaseNominalAmpsRef.current;
          const amps = points.reduce((sum, p) => {
            const pct = frame.values[String(p.id)] ?? 0;
            return sum + (pct / 100) * nominal;
          }, 0);
          setBuffer((prev) => [...prev, { ts: frame.ts, amps }].slice(-BUFFER_SIZE));
        } catch (err) {
          console.warn("Failed to parse live telemetry frame:", err);
        }
      };

      socket.onclose = () => {
        setConnected(false);
        if (intentionalClose) return;
        reconnectTimer = setTimeout(() => {
          connect();
        }, backoffMs);
        backoffMs = Math.min(backoffMs * 2, BACKOFF_CAP_MS);
      };

      socket.onerror = () => {
        setConnected(false);
      };

      currentSocket = socket;
    };

    connect();

    return () => {
      intentionalClose = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      currentSocket?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- phasePoints/phaseNominalAmps read via refs; see doc comment
  }, [branchId, pointIdsKey]);

  return { buffer, connected };
}
