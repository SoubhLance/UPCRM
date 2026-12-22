import { useId } from "react";

interface GlassCurvesProps {
  /** "bold" for the login page, "quiet" for page headers. Never behind tables or charts. */
  variant?: "bold" | "quiet";
  className?: string;
}

// One tall curved sheet. The fan is this shape, turned a little further each time.
const SHEET =
  "M0 0 C 210 -130 330 -400 250 -640 C 190 -800 -40 -830 -150 -690 C -270 -520 -210 -190 0 0 Z";

// dx and dy move each next sheet, so the group reads as sliding panes and not as a flower.
const FANS = {
  bold: [
    { x: 250, y: 1190, dx: 118, dy: -26, scale: 1.5, from: -30, step: 12, count: 6 },
    { x: 820, y: 1260, dx: 130, dy: 30, scale: 1.15, from: -44, step: 20, count: 3 },
  ],
  quiet: [{ x: 420, y: 1150, dx: 90, dy: 0, scale: 1.45, from: -38, step: 12, count: 6 }],
};

/** Soft overlapping glass sheets, drawn in SVG. Decoration only, hidden from screen readers. */
export default function GlassCurves({ variant = "bold", className = "" }: GlassCurvesProps) {
  const id = useId().replace(/:/g, "");
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 1000 1000"
      preserveAspectRatio="xMidYMid slice"
      className={`pointer-events-none ${variant === "quiet" ? "opacity-40" : ""} ${className}`}
    >
      <defs>
        {/* Across the sheet: a bright edge, a clear middle, a bronze edge */}
        <linearGradient id={`${id}-body`} x1="0" y1="0.2" x2="1" y2="0.5">
          <stop offset="0" stopColor="var(--glass-light)" stopOpacity="0.95" />
          <stop offset="0.35" stopColor="var(--glass-sand)" stopOpacity="0.4" />
          <stop offset="0.78" stopColor="var(--glass-stone)" stopOpacity="0.38" />
          <stop offset="1" stopColor="var(--glass-bronze)" stopOpacity="0.62" />
        </linearGradient>
        {/* Down the sheet: light at the tip, deeper where the sheets meet */}
        <linearGradient id={`${id}-depth`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="var(--glass-light)" stopOpacity="0.5" />
          <stop offset="0.55" stopColor="var(--glass-light)" stopOpacity="0" />
          <stop offset="1" stopColor="var(--glass-bronze)" stopOpacity="0.3" />
        </linearGradient>
        <linearGradient id={`${id}-edge`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="var(--glass-light)" />
          <stop offset="1" stopColor="var(--glass-light)" stopOpacity="0.35" />
        </linearGradient>
        <filter id={`${id}-shadow`} x="-30%" y="-30%" width="160%" height="160%">
          <feDropShadow
            dx="-10"
            dy="14"
            stdDeviation="16"
            floodColor="var(--glass-bronze)"
            floodOpacity="0.2"
          />
        </filter>
      </defs>
      {FANS[variant].map((fan) =>
        Array.from({ length: fan.count }, (_, i) => (
          <g
            key={`${fan.x}-${i}`}
            transform={`translate(${fan.x + i * fan.dx} ${fan.y + i * fan.dy}) rotate(${fan.from + i * fan.step}) scale(${fan.scale})`}
            filter={variant === "bold" ? `url(#${id}-shadow)` : undefined}
          >
            <path d={SHEET} fill={`url(#${id}-body)`} />
            <path
              d={SHEET}
              fill={`url(#${id}-depth)`}
              stroke={`url(#${id}-edge)`}
              strokeWidth="1.5"
            />
          </g>
        )),
      )}
    </svg>
  );
}
