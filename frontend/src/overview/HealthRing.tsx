import type { Band } from "../api/types";
import { BAND_RING_STROKE } from "./band";

interface HealthRingProps {
  score: number;
  band: Band;
  /** Outer diameter in px. */
  size?: number;
}

/** SVG health ring: stroke-dasharray fills proportional to score/100, colored by band. */
export default function HealthRing({ score, band, size = 64 }: HealthRingProps) {
  const strokeWidth = size * 0.12;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, score));
  const filled = (clamped / 100) * circumference;
  const color = BAND_RING_STROKE[band];
  const center = size / 2;

  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`ציון בריאות ${clamped.toFixed(1)}`}>
      <circle cx={center} cy={center} r={radius} fill="none" stroke="#e2e8f0" strokeWidth={strokeWidth} />
      <circle
        cx={center}
        cy={center}
        r={radius}
        fill="none"
        stroke={color}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeDasharray={`${filled} ${circumference - filled}`}
        transform={`rotate(-90 ${center} ${center})`}
      />
      <text
        x="50%"
        y="50%"
        textAnchor="middle"
        dominantBaseline="central"
        className="fill-slate-900 font-bold"
        style={{ fontSize: size * 0.22 }}
      >
        {clamped.toFixed(1)}
      </text>
    </svg>
  );
}
