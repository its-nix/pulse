import type { ReactElement, SVGProps } from "react";

/** Small inline stroke icons (currentColor, ~22px, aria-hidden) shared by the desktop TabNav and
 * the mobile BottomNav so both consume ONE source of truth. No icon-library dependency. */
type IconProps = SVGProps<SVGSVGElement>;

const baseIconProps = {
  width: 22,
  height: 22,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
};

/** Gauge / dashboard — תמונת מצב. */
function GaugeIcon(props: IconProps) {
  return (
    <svg {...baseIconProps} {...props}>
      <path d="M4 19a8 8 0 1 1 16 0" />
      <path d="M12 19V9" transform="rotate(35 12 19)" />
      <circle cx="12" cy="19" r="1.4" />
    </svg>
  );
}

/** Lightbulb / spark — תובנות AI. */
function LightbulbIcon(props: IconProps) {
  return (
    <svg {...baseIconProps} {...props}>
      <path d="M9 18h6" />
      <path d="M10 21h4" />
      <path d="M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.3 1 2.5h6c0-1.2.3-1.8 1-2.5A6 6 0 0 0 12 3Z" />
    </svg>
  );
}

/** Lightning bolt — אנרגיה. */
function BoltIcon(props: IconProps) {
  return (
    <svg {...baseIconProps} {...props}>
      <path d="M13 2 4 14h7l-1 8 9-12h-7l1-8Z" />
    </svg>
  );
}

export interface NavItem {
  label: string;
  to: string;
  Icon: (props: IconProps) => ReactElement;
}

// Plan 10 Task 7 (spec A.5): the three scattered screens (national overview, branch screen,
// alerts center) collapse into the single role-adaptive situation view — its feed subsumes the
// old alerts tab, so the standalone "מסך סניף"/"התראות" nav items go with it.
export const NAV_ITEMS: NavItem[] = [
  { label: "תמונת מצב", to: "/situation", Icon: GaugeIcon },
  { label: "תובנות AI", to: "/insights", Icon: LightbulbIcon },
  { label: "אנרגיה", to: "/energy", Icon: BoltIcon },
];
