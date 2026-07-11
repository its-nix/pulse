"""LLM narration interface + deterministic Hebrew template fallback (spec §4.5).

ADR 0002 boundary (binding, structural): narration is pure decoration over an
Alert that already exists. Nothing in this module can create, close, or
suppress an Alert — `Narration` only ever carries `explanation` and
`recommended_action` text, and the only caller that writes it back
(`app.llm.narrate.narrate_new_alerts`) does so via an UPDATE of those two
columns plus `narration_source` on an already-materialized `Alert` row. A
narrator that "decided" alert existence is structurally impossible from this
interface alone.

`TemplateNarrator` is the fallback used whenever `OpenCodeProvider` is
unavailable (no API key) or fails (malformed JSON twice, timeout, HTTP
error) — every §9.2 parameter family has a deterministic Hebrew template
covering both the plain rule case (measured value vs. threshold) and the
trend case (ETA + confidence), per family a matching one-line recommended
action.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, TypedDict
from zoneinfo import ZoneInfo

IL_TZ = ZoneInfo("Asia/Jerusalem")


class Narration(TypedDict):
    """One narrated alert: a Hebrew explanation + a single recommended action."""

    explanation: str
    recommended_action: str


@dataclass(frozen=True)
class NarrationContext:
    """Everything a narrator needs to explain one Alert. No ORM objects.

    `parameter` and `details` are the underlying Finding's
    `details["parameter"]` and `details` dict verbatim (see
    `app.engine.rules`/`app.engine.forecast` for the exact schemas: rule
    findings carry `{"rule","parameter","value","threshold", ...}` with an
    optional `"spread"` (phase_imbalance) or `"accumulated_h"`
    (hvac_runtime); trend findings carry
    `{"rule":"trend","parameter","slope_per_hour","eta_iso","confidence","threshold"}`,
    plus `"warp_factor"`/`"eta_simulated_iso"` when the equipment is under an
    active Plan 7 demo scenario at fit time — see
    `app.engine.forecast`'s module docstring for the exact math. No new
    field was needed on this dataclass: both keys already flow through
    `details` verbatim from `app.llm.narrate.narrate_new_alerts`, so
    `TemplateNarrator` reads them straight out of `context.details`).

    `severity` is the *Alert's* mapped severity (`"critical"|"warning"|
    "info"`, see `app.engine.alerts._map_severity`) — not the raw Finding
    severity — so rule templates can pick the correct threshold wording
    ("הסף הקריטי" vs "סף האזהרה") for dual-tier families without
    re-deriving the mapping here.
    """

    alert_title: str
    parameter: str
    finding_kind: str  # "rule" | "trend"
    details: dict[str, Any] = field(default_factory=dict)
    equipment_label: str = ""
    equipment_kind: str = ""
    branch_name: str = ""
    severity: str = "warning"  # "critical" | "warning" | "info"


class LLMProvider(Protocol):
    async def narrate(self, context: NarrationContext) -> Narration | None: ...


# --- Hebrew templates, per §9.2 parameter family ----------------------------


@dataclass(frozen=True)
class _Family:
    rule_explanation: str
    trend_explanation: str
    recommended_action: str


_FAMILIES: dict[str, _Family] = {
    "vibration_rms": _Family(
        rule_explanation=(
            "נמדדו רעידות של {value} מ״מ/שנייה ב{equipment_label}, מעל {threshold_label} של "
            "{threshold} מ״מ/שנייה. חריגה זו עשויה להצביע על שחיקת מיסבים או חוסר "
            "איזון מכני ומחייבת מעקב."
        ),
        trend_explanation=(
            "לפי מגמת השחיקה שזוהתה ב{equipment_label}, רמת הרעידות צפויה לחצות את "
            "הסף הקריטי של {threshold} מ״מ/שנייה {eta_phrase}, ברמת ביטחון של "
            "{confidence_pct}%."
        ),
        recommended_action="מומלץ לתאם בדיקת טכנאי למדחס ולבחון יישור/איזון רכיבים מסתובבים.",
    ),
    "phase_load": _Family(
        rule_explanation=(
            "נמדד עומס פאזה של {value}% ב{equipment_label}, מעל {threshold_label} של "
            "{threshold}%. עומס מתמשך עלול לגרום להתחממות יתר ולנזק לציוד החשמלי."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, עומס הפאזה צפוי לחצות את הסף "
            "הקריטי של {threshold}% {eta_phrase}, ברמת ביטחון של "
            "{confidence_pct}%."
        ),
        recommended_action="מומלץ לבדוק את חלוקת העומסים בין הפאזות ולשקול פריקת עומס.",
    ),
    "phase_imbalance": _Family(
        rule_explanation=(
            "זוהה חוסר איזון של {value}% בין הפאזות ב{equipment_label}, מעל "
            "{threshold_label} של {threshold}%. חוסר איזון ממושך עלול לגרום לעומס לא אחיד "
            "ולנזק לציוד."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, חוסר האיזון בין הפאזות צפוי "
            "לחצות את הסף הקריטי של {threshold}% {eta_phrase}, ברמת ביטחון "
            "של {confidence_pct}%."
        ),
        recommended_action="מומלץ לבדוק את חלוקת העומסים בין הפאזות ולאזן צרכנים בין הקווים.",
    ),
    "thd": _Family(
        rule_explanation=(
            "נמדדה עיוות הרמוני (THD) של {value}% ב{equipment_label}, מעל "
            "{threshold_label} של {threshold}%. עיוות הרמוני גבוה עלול לפגוע בציוד רגיש "
            "ולהעלות צריכת אנרגיה."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, רמת העיוות ההרמוני (THD) צפויה "
            "לחצות את הסף הקריטי של {threshold}% {eta_phrase}, ברמת ביטחון "
            "של {confidence_pct}%."
        ),
        recommended_action="מומלץ לבדוק מסנני הרמוניות ועומסים לא-ליניאריים בלוח החשמל.",
    ),
    "panel_temp": _Family(
        rule_explanation=(
            "נמדדה טמפרטורה של {value}°C בלוח החשמל ב{equipment_label}, מעל "
            "{threshold_label} של {threshold}°C. טמפרטורה גבוהה עלולה להצביע על עומס יתר או "
            "תקלת קירור."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, טמפרטורת לוח החשמל צפויה לחצות "
            "את הסף הקריטי של {threshold}°C {eta_phrase}, ברמת ביטחון של "
            "{confidence_pct}%."
        ),
        recommended_action="מומלץ לבדוק את אוורור וקירור הלוח ולוודא היעדר חיבורים רופפים.",
    ),
    "ups_impedance": _Family(
        rule_explanation=(
            "נמדדה עכבת סוללות UPS של {value} ב{equipment_label}, מעל {threshold_label} "
            "של {threshold} (ביחס לבסיס המדידה). עלייה בעכבה מעידה על הידרדרות "
            "סוללות."
        ),
        trend_explanation=(
            "לפי מגמת ההידרדרות שזוהתה ב{equipment_label}, עכבת סוללות ה-UPS "
            "צפויה לחצות את הסף הקריטי של {threshold} {eta_phrase}, ברמת "
            "ביטחון של {confidence_pct}%."
        ),
        recommended_action="מומלץ לתאם בדיקת סוללות UPS ולשקול החלפה בהקדם.",
    ),
    "ups_battery_temp": _Family(
        rule_explanation=(
            "נמדדה טמפרטורת סוללות UPS של {value}°C ב{equipment_label}, מעל "
            "{threshold_label} של {threshold}°C. חום חריג מקצר את חיי הסוללות ומגביר סיכון "
            "לתקלה."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, טמפרטורת סוללות ה-UPS צפויה "
            "לחצות את הסף הקריטי של {threshold}°C {eta_phrase}, ברמת ביטחון "
            "של {confidence_pct}%."
        ),
        recommended_action="מומלץ לבדוק את מערכת הקירור של חדר ה-UPS.",
    ),
    "comms_humidity": _Family(
        rule_explanation=(
            "נמדדה לחות של {value}% בחדר התקשורת ב{equipment_label}, מעל "
            "{threshold_label} של {threshold}%. לחות גבוהה מסכנת ציוד תקשורת רגיש."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, רמת הלחות בחדר התקשורת צפויה "
            "לחצות את הסף הקריטי של {threshold}% {eta_phrase}, ברמת ביטחון "
            "של {confidence_pct}%."
        ),
        recommended_action="מומלץ לבדוק את מערכת המיזוג/הייבוש בחדר התקשורת.",
    ),
    "flood": _Family(
        # Boolean-style sensor (see app.engine.rules._evaluate_flood): flood
        # only ever fires CRITICAL, with no warning tier, so the explanation
        # deliberately avoids threshold-crossing language altogether instead
        # of naming a "warning threshold" that doesn't exist for this rule.
        rule_explanation=(
            "זוהתה נוכחות נוזלים בחיישן ההצפה בחדר התקשורת ב{equipment_label}. "
            "מדובר באירוע חמור המסכן ציוד קריטי ומחייב טיפול מיידי."
        ),
        trend_explanation=(
            "זוהתה מגמת עלייה בחיישן ההצפה ב{equipment_label}, הצפויה לחצות את "
            "הסף הקריטי של {threshold} {eta_phrase}, ברמת ביטחון של "
            "{confidence_pct}%."
        ),
        recommended_action="יש לשלוח טכנאי באופן מיידי לבדיקת חדר התקשורת ומניעת נזק לציוד.",
    ),
    "comms_temp": _Family(
        rule_explanation=(
            "נמדדה טמפרטורה של {value}°C בחדר התקשורת ב{equipment_label}, מעל "
            "{threshold_label} של {threshold}°C. חום חריג מסכן ציוד תקשורת רגיש."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, הטמפרטורה בחדר התקשורת צפויה "
            "לחצות את הסף הקריטי של {threshold}°C {eta_phrase}, ברמת ביטחון "
            "של {confidence_pct}%."
        ),
        recommended_action="מומלץ לבדוק את מערכת המיזוג בחדר התקשורת.",
    ),
    "hvac_runtime": _Family(
        rule_explanation=(
            "מיזוג האוויר ב{equipment_label} פעל {value_hours} מחוץ לשעות הפעילות "
            "הרגילות, מעל הסף של {threshold_hours} ליום. הפעלה ממושכת מחוץ לשעות "
            "הפעילות מבזבזת אנרגיה שלא לצורך."
        ),
        trend_explanation=(
            "לפי המגמה שזוהתה ב{equipment_label}, שעות הפעילות החריגות של המיזוג "
            "צפויות לחצות את הסף של {threshold_hours} ליום {eta_phrase}, "
            "ברמת ביטחון של {confidence_pct}%."
        ),
        recommended_action=(
            "מומלץ לבדוק את לוח הזמנים של המיזוג ולוודא כיבוי אוטומטי מחוץ לשעות הפעילות."
        ),
    ),
}

_GENERIC_FAMILY = _Family(
    rule_explanation=(
        "נמדד ערך של {value} עבור {parameter} ב{equipment_label}, מעל "
        "{threshold_label} של {threshold}. החריגה מחייבת בדיקה ומעקב."
    ),
    trend_explanation=(
        "לפי המגמה שזוהתה ב{equipment_label} עבור {parameter}, הערך צפוי לחצות "
        "את הסף הקריטי של {threshold} {eta_phrase}, ברמת ביטחון של "
        "{confidence_pct}%."
    ),
    recommended_action="מומלץ לתאם בדיקת טכנאי לבירור הסיבה לחריגה.",
)

# Which `details` key holds "the measured value" for the rule-explanation
# template, per family — defaults to "value"; phase_imbalance's deviation
# metric is `details["spread"]` and hvac_runtime's is
# `details["accumulated_h"]` (see app.engine.rules for the exact schemas).
_VALUE_KEYS: dict[str, str] = {
    "phase_imbalance": "spread",
    "hvac_runtime": "accumulated_h",
}

_PHASE_LOAD_PARAMS = frozenset({"phase_load_l1", "phase_load_l2", "phase_load_l3"})


def _family_key(context: NarrationContext) -> str:
    """Mirrors `app.engine.alerts.title_for`'s family resolution exactly."""
    if context.details.get("rule") == "phase_imbalance":
        return "phase_imbalance"
    if context.parameter in _PHASE_LOAD_PARAMS:
        return "phase_load"
    return context.parameter


def _num(value: Any) -> str:
    """Render a number Hebrew-report-style: integers bare, else 1-2 decimals, no trailing zeros."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if f == int(f):
        return str(int(f))
    return f"{f:.2f}".rstrip("0").rstrip(".")


def _format_il_date(eta_iso: Any) -> str:
    """Format an ISO timestamp as an Israeli DD/MM/YYYY date (Asia/Jerusalem)."""
    if not eta_iso:
        return ""
    try:
        dt = datetime.fromisoformat(str(eta_iso))
    except ValueError:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(IL_TZ).strftime("%d/%m/%Y")


def _threshold_label(severity: str) -> str:
    """Dual-tier rule wording: the *crossed* threshold's label, by Alert severity.

    `app.engine.rules`' `make_details` always stores the crossed tier's
    threshold value (critical when the finding is CRITICAL, warning
    otherwise — see `_apply_crossing`/`_evaluate_simple`/`_evaluate_ups_impedance`),
    so the label must agree: "הסף הקריטי" for critical, "סף האזהרה"
    otherwise (warning/info — info-only families don't reference this label).
    """
    return "הסף הקריטי" if severity == "critical" else "סף האזהרה"


def _hours_phrase(value: Any) -> str:
    """Hebrew-correct hour count: "שעה אחת" for exactly 1, else "{n} שעות"."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return f"{value} שעות"
    if f == 1:
        return "שעה אחת"
    return f"{_num(f)} שעות"


def _days_phrase(days: int) -> str:
    """Hebrew-correct day count: "יום אחד" for exactly 1, else "{n} ימים"."""
    return "יום אחד" if days == 1 else f"{days} ימים"


def _eta_phrase(details: dict[str, Any], now: datetime) -> str:
    """The trend template's time-horizon clause, warp-aware (spec §4.1).

    Real (unwarped) trend findings: an absolute Israeli date, unchanged from
    before this existed as its own function — "בסביבות DD/MM/YYYY".

    Warp-tagged trend findings (`details["eta_simulated_iso"]` present,
    written by `app.engine.forecast` only when `Equipment.baseline["warp"]`
    was set at fit time): a relative simulated-time horizon instead —
    "בעוד כ־N ימים" ("in about N days") — per spec §4.1's "'9 days' rather
    than '6 minutes'". Deliberately makes no mention of warp/acceleration
    itself; that honesty lives in `details`/the audit log, not this text.
    `now` anchors the "in N days" count — the caller passes the narration
    pass's own clock, which runs moments after the forecaster's own (both
    driven by the same tick/forecast job cycle), so the day count reflects
    what a viewer sees essentially the instant the alert appears.
    """
    simulated_iso = details.get("eta_simulated_iso")
    if not simulated_iso:
        return f"בסביבות {_format_il_date(details.get('eta_iso'))}"
    try:
        dt = datetime.fromisoformat(str(simulated_iso))
    except ValueError:
        return f"בסביבות {_format_il_date(details.get('eta_iso'))}"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    days = max(1, round((dt - now).total_seconds() / 86400.0))
    return f"בעוד כ־{_days_phrase(days)}"


class TemplateNarrator:
    """Deterministic Hebrew narrator: the LLM-independent fallback (spec §4.5)."""

    async def narrate(self, context: NarrationContext, *, now: datetime | None = None) -> Narration:
        family = _FAMILIES.get(_family_key(context), _GENERIC_FAMILY)
        details = context.details

        value_key = _VALUE_KEYS.get(_family_key(context), "value")
        value_raw = details.get(value_key, details.get("value", 0))
        threshold_raw = details.get("threshold", 0)
        value = _num(value_raw)
        threshold = _num(threshold_raw)
        eta_phrase = _eta_phrase(details, now or datetime.now(UTC))
        confidence_pct = round(float(details.get("confidence", 0)) * 100)

        template = (
            family.trend_explanation if context.finding_kind == "trend" else family.rule_explanation
        )
        explanation = template.format(
            value=value,
            threshold=threshold,
            equipment_label=context.equipment_label,
            parameter=context.parameter,
            eta_phrase=eta_phrase,
            confidence_pct=confidence_pct,
            threshold_label=_threshold_label(context.severity),
            value_hours=_hours_phrase(value_raw),
            threshold_hours=_hours_phrase(threshold_raw),
        )
        return Narration(explanation=explanation, recommended_action=family.recommended_action)
