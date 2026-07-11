/**
 * Icon-key -> emoji map for the AI Insights card grid (PRD §7, Plan 8 Task 4). The backend
 * (`app.models.insight.INSIGHT_ICONS`) sends plain icon-key strings so it carries zero UI
 * concerns — this module owns the frontend-only mapping to a concrete glyph. Falls back to a
 * generic bulb for any future/unmapped key rather than rendering nothing.
 */
const ICON_MAP: Record<string, string> = {
  cart: "🛒",
  trend: "📈",
  contractor: "👷",
  energy: "⚡",
  budget: "💰",
};

export function insightIcon(key: string): string {
  return ICON_MAP[key] ?? "💡";
}
