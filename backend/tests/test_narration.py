"""LLM narration tests (Plan 5 Task 5): TemplateNarrator, OpenCodeProvider, narrate_new_alerts."""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
import respx
from sqlalchemy import select

from app.core.config import settings
from app.llm.narrate import narrate_new_alerts
from app.llm.opencode import OpenCodeProvider
from app.llm.provider import NarrationContext, TemplateNarrator
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
_HEBREW_RE = re.compile(r"[֐-׿]")


def _is_hebrew(text: str) -> bool:
    return bool(_HEBREW_RE.search(text))


def _context(
    parameter: str,
    finding_kind: str = "rule",
    details: dict | None = None,
    severity: str = "warning",
) -> NarrationContext:
    return NarrationContext(
        alert_title="כותרת בדיקה",
        parameter=parameter,
        finding_kind=finding_kind,
        details=details or {},
        equipment_label="ציוד 1",
        equipment_kind="compressor",
        branch_name="סניף 1",
        severity=severity,
    )


# --- TemplateNarrator: every §9.2 family, rule case -------------------------

RULE_FAMILY_CASES = [
    (
        "vibration_rms",
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.2, "threshold": 4.5},
        "5.2",
        "4.5",
    ),
    (
        "phase_load_l1",
        {"rule": "phase_load_l1", "parameter": "phase_load_l1", "value": 90, "threshold": 85},
        "90",
        "85",
    ),
    (
        "phase_load_l2",
        {"rule": "phase_load_l2", "parameter": "phase_load_l2", "value": 90, "threshold": 85},
        "90",
        "85",
    ),
    (
        "phase_load_l3",
        {"rule": "phase_load_l3", "parameter": "phase_load_l3", "value": 90, "threshold": 85},
        "90",
        "85",
    ),
    (
        "phase_load_l1",
        {
            "rule": "phase_imbalance",
            "parameter": "phase_load_l1",
            "value": 90,
            "threshold": 20,
            "spread": 25,
        },
        "25",  # phase_imbalance's deviation metric is `spread`, not `value`
        "20",
    ),
    ("thd", {"rule": "thd", "parameter": "thd", "value": 6.5, "threshold": 5}, "6.5", "5"),
    (
        "panel_temp",
        {"rule": "panel_temp", "parameter": "panel_temp", "value": 65, "threshold": 60},
        "65",
        "60",
    ),
    (
        "ups_impedance",
        {
            "rule": "ups_impedance",
            "parameter": "ups_impedance",
            "value": 9.5,
            "threshold": 9.2,
            "baseline": 8.0,
        },
        "9.5",
        "9.2",
    ),
    (
        "ups_battery_temp",
        {"rule": "ups_battery_temp", "parameter": "ups_battery_temp", "value": 36, "threshold": 35},
        "36",
        "35",
    ),
    (
        "comms_humidity",
        {"rule": "comms_humidity", "parameter": "comms_humidity", "value": 70, "threshold": 65},
        "70",
        "65",
    ),
    (
        "comms_temp",
        {"rule": "comms_temp", "parameter": "comms_temp", "value": 29, "threshold": 27},
        "29",
        "27",
    ),
    (
        "hvac_runtime",
        {
            "rule": "off_hours_hvac",
            "parameter": "hvac_runtime",
            "value": 1,
            "threshold": 1,
            "accumulated_h": 1.5,
            "day": "2026-07-08",
        },
        "1.5",  # hvac_runtime's deviation metric is `accumulated_h`, not `value`
        "1",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "parameter,details,expected_value_str,expected_threshold_str", RULE_FAMILY_CASES
)
async def test_template_narrator_rule_family(
    parameter, details, expected_value_str, expected_threshold_str
):
    narrator = TemplateNarrator()
    result = await narrator.narrate(_context(parameter, "rule", details))

    assert expected_value_str in result["explanation"]
    assert expected_threshold_str in result["explanation"]
    assert _is_hebrew(result["explanation"])
    assert result["recommended_action"]
    assert _is_hebrew(result["recommended_action"])


@pytest.mark.asyncio
async def test_template_narrator_unknown_parameter_generic_fallback():
    narrator = TemplateNarrator()
    details = {"rule": "mystery_param", "parameter": "mystery_param", "value": 3, "threshold": 2}
    result = await narrator.narrate(_context("mystery_param", "rule", details))

    assert "3" in result["explanation"]
    assert "2" in result["explanation"]
    assert _is_hebrew(result["explanation"])
    assert _is_hebrew(result["recommended_action"])


# --- Severity-aware threshold wording (review Important finding #1) --------


@pytest.mark.asyncio
async def test_template_narrator_critical_severity_uses_critical_wording():
    narrator = TemplateNarrator()
    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 8.0,
        "threshold": 7.1,
    }
    result = await narrator.narrate(_context("vibration_rms", "rule", details, severity="critical"))

    assert "הסף הקריטי" in result["explanation"]
    assert "סף האזהרה" not in result["explanation"]


@pytest.mark.asyncio
async def test_template_narrator_warning_severity_uses_warning_wording():
    narrator = TemplateNarrator()
    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.2,
        "threshold": 4.5,
    }
    result = await narrator.narrate(_context("vibration_rms", "rule", details, severity="warning"))

    assert "סף האזהרה" in result["explanation"]
    assert "הסף הקריטי" not in result["explanation"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "parameter,details",
    [
        (
            "phase_load_l1",
            {"rule": "phase_load_l1", "parameter": "phase_load_l1", "value": 92, "threshold": 90},
        ),
        ("thd", {"rule": "thd", "parameter": "thd", "value": 9, "threshold": 8}),
        (
            "panel_temp",
            {"rule": "panel_temp", "parameter": "panel_temp", "value": 80, "threshold": 75},
        ),
        (
            "ups_impedance",
            {"rule": "ups_impedance", "parameter": "ups_impedance", "value": 10, "threshold": 9.8},
        ),
        (
            "ups_battery_temp",
            {
                "rule": "ups_battery_temp",
                "parameter": "ups_battery_temp",
                "value": 40,
                "threshold": 38,
            },
        ),
        (
            "comms_humidity",
            {"rule": "comms_humidity", "parameter": "comms_humidity", "value": 80, "threshold": 75},
        ),
        (
            "comms_temp",
            {"rule": "comms_temp", "parameter": "comms_temp", "value": 32, "threshold": 30},
        ),
    ],
)
async def test_template_narrator_dual_tier_families_severity_wording(parameter, details):
    narrator = TemplateNarrator()

    critical = await narrator.narrate(_context(parameter, "rule", details, severity="critical"))
    warning = await narrator.narrate(_context(parameter, "rule", details, severity="warning"))

    assert "הסף הקריטי" in critical["explanation"]
    assert "סף האזהרה" not in critical["explanation"]
    assert "סף האזהרה" in warning["explanation"]
    assert "הסף הקריטי" not in warning["explanation"]


# --- Flood: boolean sensor, no threshold-crossing wording (review finding) --


@pytest.mark.asyncio
async def test_template_narrator_flood_has_no_threshold_wording():
    narrator = TemplateNarrator()
    details = {"rule": "flood", "parameter": "flood", "value": 1, "threshold": 0}
    result = await narrator.narrate(_context("flood", "rule", details, severity="critical"))

    assert "סף" not in result["explanation"]
    assert _is_hebrew(result["explanation"])
    assert result["recommended_action"]
    assert _is_hebrew(result["recommended_action"])


# --- hvac_runtime: "שעה אחת" grammar, not "1 שעות" (review Minor finding #2) -


@pytest.mark.asyncio
async def test_template_narrator_hvac_runtime_one_hour_singular_grammar():
    narrator = TemplateNarrator()
    details = {
        "rule": "off_hours_hvac",
        "parameter": "hvac_runtime",
        "value": 1,
        "threshold": 1,
        "accumulated_h": 1.0,
        "day": "2026-07-08",
    }
    result = await narrator.narrate(_context("hvac_runtime", "rule", details, severity="info"))

    assert "שעה אחת" in result["explanation"]
    assert "1 שעות" not in result["explanation"]


@pytest.mark.asyncio
async def test_template_narrator_hvac_runtime_plural_hours_grammar():
    narrator = TemplateNarrator()
    details = {
        "rule": "off_hours_hvac",
        "parameter": "hvac_runtime",
        "value": 1,
        "threshold": 1,
        "accumulated_h": 2.5,
        "day": "2026-07-08",
    }
    result = await narrator.narrate(_context("hvac_runtime", "rule", details, severity="info"))

    assert "2.5 שעות" in result["explanation"]
    assert "שעה אחת" in result["explanation"]  # the threshold (1) is still singular
    assert "1 שעות" not in result["explanation"]


# --- TemplateNarrator: trend case includes ETA + confidence -----------------

TREND_CASES = [
    (
        "vibration_rms",
        {
            "rule": "trend",
            "parameter": "vibration_rms",
            "slope_per_hour": 0.01,
            "eta_iso": "2026-08-01T00:00:00+00:00",
            "confidence": 0.87,
            "threshold": 7.1,
        },
    ),
    (
        "ups_impedance",
        {
            "rule": "trend",
            "parameter": "ups_impedance",
            "slope_per_hour": 0.01,
            "eta_iso": "2026-09-15T06:00:00+00:00",
            "confidence": 0.72,
            "threshold": 9.2,
        },
    ),
    (
        "panel_temp",
        {
            "rule": "trend",
            "parameter": "panel_temp",
            "slope_per_hour": 0.02,
            "eta_iso": "2026-12-25T12:00:00+00:00",
            "confidence": 0.9,
            "threshold": 75,
        },
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("parameter,details", TREND_CASES)
async def test_template_narrator_trend_includes_eta_and_confidence(parameter, details):
    narrator = TemplateNarrator()
    result = await narrator.narrate(_context(parameter, "trend", details))

    expected_pct = round(details["confidence"] * 100)
    threshold_str = str(details["threshold"])
    threshold_str_alt = f"{details['threshold']:.1f}"
    assert f"{expected_pct}%" in result["explanation"]
    assert threshold_str in result["explanation"] or threshold_str_alt in result["explanation"]
    assert _is_hebrew(result["explanation"])
    # ETA rendered as an Israeli DD/MM/YYYY date, not the raw ISO string
    assert "T" not in result["explanation"].split("בסביבות ")[-1].split(",")[0]


# --- TemplateNarrator: warp-tagged trend uses the simulated horizon ---------


@pytest.mark.asyncio
async def test_template_narrator_trend_warp_uses_simulated_horizon_not_real_eta():
    """Plan 7 Task 3: when `eta_simulated_iso` is present, the explanation renders
    a relative "בעוד כ־N ימים" horizon computed from it — NOT the (near-instant,
    "6 minutes") real `eta_iso` — and never mentions warp/acceleration itself
    (spec §4.1: "internally honest, externally natural").
    """
    now = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)
    details = {
        "rule": "trend",
        "parameter": "vibration_rms",
        "slope_per_hour": 20.16,
        "eta_iso": (now + timedelta(minutes=6)).isoformat(),
        "eta_simulated_iso": (now + timedelta(days=9)).isoformat(),
        "warp_factor": 2016.0,
        "confidence": 0.9,
        "threshold": 7.1,
    }
    narrator = TemplateNarrator()
    result = await narrator.narrate(_context("vibration_rms", "trend", details), now=now)

    assert "בעוד כ־9 ימים" in result["explanation"]
    assert "6 minutes" not in result["explanation"]
    assert "דקות" not in result["explanation"]  # no leaked real-time "minutes" wording
    assert "warp" not in result["explanation"].lower()
    assert "מואץ" not in result["explanation"]
    assert "הדגמה" not in result["explanation"]
    assert _is_hebrew(result["explanation"])


@pytest.mark.asyncio
async def test_template_narrator_trend_warp_singular_day():
    now = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)
    details = {
        "rule": "trend",
        "parameter": "panel_temp",
        "slope_per_hour": 1.0,
        "eta_iso": (now + timedelta(minutes=1)).isoformat(),
        "eta_simulated_iso": (now + timedelta(hours=20)).isoformat(),  # rounds to 1 day
        "warp_factor": 100.0,
        "confidence": 0.8,
        "threshold": 75,
    }
    narrator = TemplateNarrator()
    result = await narrator.narrate(_context("panel_temp", "trend", details), now=now)

    assert "בעוד כ־יום אחד" in result["explanation"]


# --- OpenCodeProvider: respx-mocked chat completions ------------------------

_BASE_URL = "https://opencode.example/v1"
_CHAT_URL = f"{_BASE_URL}/chat/completions"


@pytest.fixture()
def opencode_settings(monkeypatch):
    monkeypatch.setattr(settings, "opencode_base_url", _BASE_URL)
    monkeypatch.setattr(settings, "opencode_api_key", "test-key")
    monkeypatch.setattr(settings, "opencode_model", "opencode/test-model")


def _chat_response(content: str, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code, json={"choices": [{"message": {"content": content}}]}
    )


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_success(opencode_settings):
    route = respx.post(_CHAT_URL).mock(
        return_value=_chat_response(
            json.dumps({"explanation": "הסבר בעברית", "recommended_action": "פעולה מומלצת"})
        )
    )
    provider = OpenCodeProvider()
    context = _context(
        "vibration_rms",
        "rule",
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.2, "threshold": 4.5},
    )

    result = await provider.narrate(context)

    assert result == {"explanation": "הסבר בעברית", "recommended_action": "פעולה מומלצת"}
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_strips_markdown_fence(opencode_settings):
    fenced = "```json\n" + json.dumps({"explanation": "x", "recommended_action": "y"}) + "\n```"
    route = respx.post(_CHAT_URL).mock(return_value=_chat_response(fenced))
    provider = OpenCodeProvider()

    result = await provider.narrate(_context("vibration_rms"))

    assert result == {"explanation": "x", "recommended_action": "y"}
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_malformed_then_valid_on_retry(opencode_settings):
    route = respx.post(_CHAT_URL).mock(
        side_effect=[
            _chat_response("not json at all"),
            _chat_response(json.dumps({"explanation": "x", "recommended_action": "y"})),
        ]
    )
    provider = OpenCodeProvider()

    result = await provider.narrate(_context("vibration_rms"))

    assert result == {"explanation": "x", "recommended_action": "y"}
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_malformed_twice_returns_none(opencode_settings):
    route = respx.post(_CHAT_URL).mock(return_value=_chat_response("still not json"))
    provider = OpenCodeProvider()

    result = await provider.narrate(_context("vibration_rms"))

    assert result is None
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_missing_key_returns_none(opencode_settings):
    # valid JSON but missing/empty required keys -> malformed -> retry -> still malformed
    route = respx.post(_CHAT_URL).mock(
        return_value=_chat_response(json.dumps({"explanation": "", "recommended_action": "y"}))
    )
    provider = OpenCodeProvider()

    result = await provider.narrate(_context("vibration_rms"))

    assert result is None
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_timeout_returns_none_no_retry(opencode_settings):
    route = respx.post(_CHAT_URL).mock(side_effect=httpx.TimeoutException("boom"))
    provider = OpenCodeProvider()

    result = await provider.narrate(_context("vibration_rms"))

    assert result is None
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_non_200_returns_none_no_retry(opencode_settings):
    route = respx.post(_CHAT_URL).mock(return_value=httpx.Response(500, json={"error": "boom"}))
    provider = OpenCodeProvider()

    result = await provider.narrate(_context("vibration_rms"))

    assert result is None
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_429_raises_rate_limited_no_retry(opencode_settings):
    """A 429 is the one transport failure that does NOT collapse to None: it
    raises RateLimitedError (once, no retry) so the pass can defer instead of
    permanently templating the alert."""
    from app.llm.opencode import RateLimitedError

    route = respx.post(_CHAT_URL).mock(
        return_value=httpx.Response(429, json={"error": "rate limited"})
    )
    provider = OpenCodeProvider()

    with pytest.raises(RateLimitedError):
        await provider.narrate(_context("vibration_rms"))
    assert route.call_count == 1


# --- Live VPS deploy finding: timeout must come from settings, not a --------
# hardcoded constant (`_TIMEOUT_S = 10.0` used to live in app.llm.opencode).
# The resolved production narration model (qwen3.7-plus, a reasoning model)
# measured ~33-40s per call on the VPS, so the old hardcoded 10s timeout meant
# EVERY live call hit httpx.ReadTimeout and silently fell back to
# TemplateNarrator. `settings.opencode_timeout_s` (env OPENCODE_TIMEOUT_S,
# default 60.0) must drive the httpx client's timeout instead, so ops can
# raise it without a code change/redeploy.


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_reads_timeout_from_settings(opencode_settings, monkeypatch):
    monkeypatch.setattr(settings, "opencode_timeout_s", 0.2)

    async def _slow_response(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return _chat_response(json.dumps({"explanation": "x", "recommended_action": "y"}))

    route = respx.post(_CHAT_URL).mock(side_effect=_slow_response)
    provider = OpenCodeProvider()

    assert provider._timeout_s == 0.2  # constructed from settings, not a hardcoded 10.0

    # A 0.05s delay would succeed under both the old 10s constant and the new
    # 0.2s setting, so this alone wouldn't distinguish the two -- the
    # assertion above (and the test below) do the real proving.
    result = await provider.narrate(_context("vibration_rms"))

    assert result == {"explanation": "x", "recommended_action": "y"}
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_timeout_value_actually_applied(opencode_settings, monkeypatch):
    """respx's MockTransport doesn't route through httpcore, so a real
    asyncio.sleep() delay in a side_effect doesn't exercise httpx's own
    timeout enforcement the way a real network stall would. Instead, capture
    the `timeout=` kwarg httpx.AsyncClient is actually constructed with and
    assert it equals the configured (non-default) settings value -- proving
    the client is wired to `settings.opencode_timeout_s` rather than a
    hardcoded `10.0`.
    """
    monkeypatch.setattr(settings, "opencode_timeout_s", 12.5)
    respx.post(_CHAT_URL).mock(
        return_value=_chat_response(json.dumps({"explanation": "x", "recommended_action": "y"}))
    )

    captured_timeouts: list[object] = []
    real_async_client = httpx.AsyncClient

    class _CapturingAsyncClient(real_async_client):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs):
            captured_timeouts.append(kwargs.get("timeout"))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _CapturingAsyncClient)

    provider = OpenCodeProvider()
    result = await provider.narrate(_context("vibration_rms"))

    assert result == {"explanation": "x", "recommended_action": "y"}
    assert captured_timeouts == [12.5]


# --- OpenCodeProvider: warp fields sanitized before the LLM prompt ----------
# (Plan 7 Task 3 review, "opencode ruling": the LLM is EXTERNAL-facing, spec
# §4.1 "internally honest, externally natural" — it must never see the real
# near-instant eta_iso or the raw warp_factor a demo scenario writes into
# Finding.details, only the display-correct simulated horizon.)


@pytest.mark.asyncio
@respx.mock
async def test_opencode_provider_sanitizes_warp_fields_from_prompt(opencode_settings):
    route = respx.post(_CHAT_URL).mock(
        return_value=_chat_response(
            json.dumps({"explanation": "הסבר בעברית", "recommended_action": "פעולה מומלצת"})
        )
    )
    now = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)
    real_eta = (now + timedelta(minutes=6)).isoformat()
    simulated_eta = (now + timedelta(days=9)).isoformat()
    details = {
        "rule": "trend",
        "parameter": "vibration_rms",
        "slope_per_hour": 20.16,
        "eta_iso": real_eta,
        "eta_simulated_iso": simulated_eta,
        "warp_factor": 2016.0,
        "confidence": 0.9,
        "threshold": 7.1,
    }
    provider = OpenCodeProvider()

    result = await provider.narrate(_context("vibration_rms", "trend", details))

    assert result == {"explanation": "הסבר בעברית", "recommended_action": "פעולה מומלצת"}
    body = json.loads(route.calls.last.request.content)
    user_message = next(m["content"] for m in body["messages"] if m["role"] == "user")
    # The model sees ONE eta: the simulated (display-correct) one, under the
    # plain "eta_iso" key -- and nothing that would let it narrate the real
    # near-instant timing or the acceleration mechanic itself.
    assert simulated_eta in user_message
    assert real_eta not in user_message
    assert "warp_factor" not in user_message
    assert "eta_simulated_iso" not in user_message
    assert "2016" not in user_message


def test_build_user_prompt_unwarped_details_byte_identical():
    """No `eta_simulated_iso` key on `details` -> the sanitizer is a no-op and
    the prompt is exactly what `json.dumps(context.details)` produces, same
    as before the sanitizer existed (no behavior change for the common,
    non-demo case).
    """
    from app.llm.opencode import _build_user_prompt

    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.2,
        "threshold": 4.5,
    }
    context = _context("vibration_rms", "rule", details)

    prompt = _build_user_prompt(context)

    assert prompt.endswith(f"פרטים: {json.dumps(details, ensure_ascii=False)}")


# --- narrate_new_alerts: DB-backed integration -------------------------------


async def make_branch(db) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(db, branch: Branch, label: str = "מדחס 1") -> Equipment:
    eq = Equipment(
        branch_id=branch.id,
        system=BuildingSystem.ELECTRICAL,
        kind="compressor",
        label=label,
        baseline={},
    )
    db.add(eq)
    await db.flush()
    return eq


async def make_point(db, equipment: Equipment, parameter: str = "vibration_rms") -> MonitoringPoint:
    point = MonitoringPoint(equipment_id=equipment.id, parameter=parameter, unit="u", nominal=1.0)
    db.add(point)
    await db.flush()
    return point


async def make_finding(
    db,
    point: MonitoringPoint,
    severity: FindingSeverity = FindingSeverity.WARNING,
    details: dict | None = None,
    kind: FindingKind = FindingKind.RULE,
) -> Finding:
    f = Finding(
        monitoring_point_id=point.id,
        kind=kind,
        severity=severity,
        details=details
        or {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.2, "threshold": 4.5},
        opened_at=BASE_NOW,
    )
    db.add(f)
    await db.flush()
    return f


async def make_alert(
    db,
    finding: Finding,
    branch: Branch,
    equipment: Equipment,
    *,
    status: AlertStatus = AlertStatus.OPEN,
    explanation: str | None = None,
    opened_at: datetime = BASE_NOW,
    title: str = "כותרת התראה",
) -> Alert:
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=AlertSeverity.WARNING,
        status=status,
        title=title,
        explanation=explanation,
        recommended_action=None,
        narration_source="template",
        repeat_count=1,
        opened_at=opened_at,
        last_seen_at=opened_at,
    )
    db.add(alert)
    await db.flush()
    return alert


@pytest.mark.asyncio
async def test_narrate_new_alerts_no_key_uses_template(db, monkeypatch):
    monkeypatch.setattr(settings, "opencode_api_key", "")
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    point = await make_point(db, eq)
    finding = await make_finding(db, point)
    alert = await make_alert(db, finding, branch, eq)

    count = await narrate_new_alerts(db)

    assert count == 1
    await db.refresh(alert)
    assert alert.explanation is not None
    assert _is_hebrew(alert.explanation)
    assert alert.recommended_action is not None
    assert alert.narration_source == "template"


@pytest.mark.asyncio
async def test_narrate_new_alerts_fills_only_null_explanation_open_alerts(db, monkeypatch):
    monkeypatch.setattr(settings, "opencode_api_key", "")
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)

    point1 = await make_point(db, eq, "vibration_rms")
    finding1 = await make_finding(db, point1)
    already_narrated = await make_alert(db, finding1, branch, eq, explanation="כבר נוסף הסבר")

    point2 = await make_point(db, eq, "thd")
    finding2 = await make_finding(
        db, point2, details={"rule": "thd", "parameter": "thd", "value": 6, "threshold": 5}
    )
    to_narrate = await make_alert(db, finding2, branch, eq, explanation=None)

    point3 = await make_point(db, eq, "panel_temp")
    panel_details = {"rule": "panel_temp", "parameter": "panel_temp", "value": 65, "threshold": 60}
    finding3 = await make_finding(db, point3, details=panel_details)
    closed_null = await make_alert(
        db, finding3, branch, eq, status=AlertStatus.CLOSED, explanation=None
    )

    count = await narrate_new_alerts(db)

    assert count == 1
    await db.refresh(already_narrated)
    await db.refresh(to_narrate)
    await db.refresh(closed_null)
    assert already_narrated.explanation == "כבר נוסף הסבר"  # untouched
    assert to_narrate.explanation is not None
    assert closed_null.explanation is None  # status=open filter: never touched


@pytest.mark.asyncio
async def test_narrate_new_alerts_respects_limit_self_healing(db, monkeypatch):
    monkeypatch.setattr(settings, "opencode_api_key", "")
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)

    vibration_details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.0,
        "threshold": 4.5,
    }
    alerts = []
    for i in range(3):
        point = await make_point(db, eq, f"vibration_rms_{i}")
        finding = await make_finding(db, point, details=dict(vibration_details))
        alert = await make_alert(
            db, finding, branch, eq, opened_at=BASE_NOW.replace(minute=i)
        )
        alerts.append(alert)

    first_count = await narrate_new_alerts(db, limit=2)
    assert first_count == 2

    for a in alerts:
        await db.refresh(a)
    narrated = [a for a in alerts if a.explanation is not None]
    untouched = [a for a in alerts if a.explanation is None]
    assert len(narrated) == 2
    assert len(untouched) == 1
    # oldest-first: the two earliest-opened alerts are the ones narrated
    assert alerts[0].explanation is not None
    assert alerts[1].explanation is not None
    assert alerts[2].explanation is None

    # self-healing: a second call with no limit picks up the remainder
    second_count = await narrate_new_alerts(db)
    assert second_count == 1
    await db.refresh(alerts[2])
    assert alerts[2].explanation is not None


@pytest.mark.asyncio
@respx.mock
async def test_narrate_new_alerts_uses_llm_when_key_present_and_provider_succeeds(
    db, opencode_settings
):
    respx.post(_CHAT_URL).mock(
        return_value=_chat_response(
            json.dumps({"explanation": "הסבר מה-LLM", "recommended_action": "פעולת LLM"})
        )
    )
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    point = await make_point(db, eq)
    finding = await make_finding(db, point)
    alert = await make_alert(db, finding, branch, eq)

    count = await narrate_new_alerts(db)

    assert count == 1
    await db.refresh(alert)
    assert alert.explanation == "הסבר מה-LLM"
    assert alert.recommended_action == "פעולת LLM"
    assert alert.narration_source == "llm"


@pytest.mark.asyncio
@respx.mock
async def test_narrate_new_alerts_falls_back_to_template_when_provider_returns_none(
    db, opencode_settings
):
    respx.post(_CHAT_URL).mock(return_value=_chat_response("not json, twice"))
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    point = await make_point(db, eq)
    finding = await make_finding(db, point)
    alert = await make_alert(db, finding, branch, eq)

    count = await narrate_new_alerts(db)

    assert count == 1
    await db.refresh(alert)
    assert alert.explanation is not None
    assert _is_hebrew(alert.explanation)
    assert alert.narration_source == "template"


@pytest.mark.asyncio
async def test_narrate_new_alerts_provider_raising_still_gets_template_narration(db, monkeypatch):
    """Documented policy (see app.llm.narrate module docstring): if the primary
    provider raises instead of returning None, the exception is caught at the
    call site and the alert still gets TemplateNarrator'd in the same pass —
    it is not left NULL for the next cycle.
    """
    monkeypatch.setattr(settings, "opencode_api_key", "test-key")

    class _RaisingProvider:
        async def narrate(self, context):
            raise RuntimeError("provider exploded")

    monkeypatch.setattr("app.llm.narrate.OpenCodeProvider", _RaisingProvider)

    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    point = await make_point(db, eq)
    finding = await make_finding(db, point)
    alert = await make_alert(db, finding, branch, eq)

    count = await narrate_new_alerts(db)  # must not raise

    assert count == 1
    await db.refresh(alert)
    assert alert.explanation is not None
    assert _is_hebrew(alert.explanation)
    assert alert.narration_source == "template"


@pytest.mark.asyncio
async def test_narrate_new_alerts_never_raises_when_wrapped_like_scheduler(db, monkeypatch):
    """Mirrors main._narrate_safely's guarantee at the unit level."""
    monkeypatch.setattr(settings, "opencode_api_key", "test-key")

    class _RaisingProvider:
        async def narrate(self, context):
            raise RuntimeError("boom")

    monkeypatch.setattr("app.llm.narrate.OpenCodeProvider", _RaisingProvider)
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    point = await make_point(db, eq)
    finding = await make_finding(db, point)
    await make_alert(db, finding, branch, eq)

    try:
        count = await narrate_new_alerts(db)
    except Exception as exc:  # pragma: no cover - the assertion below is the real check
        pytest.fail(f"narrate_new_alerts raised unexpectedly: {exc}")

    assert count == 1


@pytest.mark.asyncio
async def test_narrate_new_alerts_returns_zero_when_nothing_to_narrate(db, monkeypatch):
    monkeypatch.setattr(settings, "opencode_api_key", "")
    count = await narrate_new_alerts(db)
    assert count == 0


@pytest.mark.asyncio
async def test_narrate_new_alerts_alert_never_deleted_or_status_changed(db, monkeypatch):
    """ADR 0002 boundary spot-check: narration only touches explanation/
    recommended_action/narration_source — status, opened_at, etc. untouched."""
    monkeypatch.setattr(settings, "opencode_api_key", "")
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    point = await make_point(db, eq)
    finding = await make_finding(db, point)
    alert = await make_alert(db, finding, branch, eq)
    original_status = alert.status
    original_opened_at = alert.opened_at

    await narrate_new_alerts(db)

    still_there = (await db.execute(select(Alert).where(Alert.id == alert.id))).scalar_one()
    assert still_there.status == original_status
    assert still_there.opened_at == original_opened_at


# --- Bounded batch concurrency (review Minor finding #3) --------------------


@pytest.mark.asyncio
async def test_narrate_new_alerts_bounds_provider_concurrency(db, monkeypatch):
    """Up to `limit=20` sequential provider calls (each up to ~20s worst-case,
    10s timeout + one retry) could stall a scheduler tick for minutes. Provider
    calls now run concurrently under a semaphore capped at 5, so 20 alerts
    against a provider that sleeps 0.1s per call should finish in roughly
    ceil(20/5) * 0.1s = 0.4s, never anywhere near 20 * 0.1s = 2.0s, and never
    more than 5 calls should be in flight at once.
    """
    monkeypatch.setattr(settings, "opencode_api_key", "test-key")

    state = {"current": 0, "max_seen": 0}

    class _SlowStubProvider:
        async def narrate(self, context):
            state["current"] += 1
            state["max_seen"] = max(state["max_seen"], state["current"])
            await asyncio.sleep(0.1)
            state["current"] -= 1
            return {"explanation": "הסבר עברי", "recommended_action": "פעולה מומלצת"}

    monkeypatch.setattr("app.llm.narrate.OpenCodeProvider", _SlowStubProvider)

    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    alerts = []
    for i in range(20):
        point = await make_point(db, eq, f"vibration_rms_{i}")
        finding = await make_finding(
            db,
            point,
            details={
                "rule": "vibration_rms",
                "parameter": "vibration_rms",
                "value": 5.0,
                "threshold": 4.5,
            },
        )
        alert = await make_alert(db, finding, branch, eq, opened_at=BASE_NOW.replace(second=i))
        alerts.append(alert)

    start = time.monotonic()
    count = await narrate_new_alerts(db, limit=20)
    elapsed = time.monotonic() - start

    assert count == 20
    assert elapsed < 1.5 * (20 / 5) * 0.1 + 0.5
    assert state["max_seen"] <= 5

    for a in alerts:
        await db.refresh(a)
        assert a.explanation == "הסבר עברי"
        assert a.narration_source == "llm"


# --- 429 rate-limit: circuit breaker + bounded defer ------------------------


@pytest.mark.asyncio
async def test_narrate_new_alerts_429_trips_breaker_and_defers(db, monkeypatch):
    """A rate-limited (429) pass must NOT storm the provider and must NOT
    permanently template recent alerts: the first 429 trips a per-pass circuit
    breaker so at most ~one concurrent wave of calls is made (not one per
    alert), and every rate-limited recent alert is left un-narrated (NULL) so a
    later cycle retries it with a real LLM answer.
    """
    from app.llm.narrate import _CONCURRENCY
    from app.llm.opencode import RateLimitedError

    monkeypatch.setattr(settings, "opencode_api_key", "test-key")

    state = {"calls": 0}

    class _RateLimitedProvider:
        async def narrate(self, context):
            state["calls"] += 1
            raise RateLimitedError()

    monkeypatch.setattr("app.llm.narrate.OpenCodeProvider", _RateLimitedProvider)

    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    alerts = []
    now = datetime.now(UTC)
    for i in range(20):
        point = await make_point(db, eq, f"vibration_rms_{i}")
        finding = await make_finding(db, point)
        # Recent alerts (opened just now) -> deferred, not templated.
        alert = await make_alert(db, finding, branch, eq, opened_at=now)
        alerts.append(alert)

    count = await narrate_new_alerts(db, limit=20)

    # Nothing narrated this pass — all deferred for a later cycle.
    assert count == 0
    # Storm stopped: the breaker capped provider calls at one concurrent wave,
    # not one-per-alert (which would be 20).
    assert state["calls"] <= _CONCURRENCY
    for a in alerts:
        await db.refresh(a)
        assert a.explanation is None  # left NULL, will retry next cycle


@pytest.mark.asyncio
async def test_narrate_new_alerts_429_templates_aged_alerts_bound(db, monkeypatch):
    """The "never un-narrated indefinitely" bound: an alert older than
    _DEFER_MAX_AGE that is still un-narrated gets a template even while the
    provider is rate-limited — so a sustained 429 outage never leaves an alert
    NULL forever."""
    from app.llm.narrate import _DEFER_MAX_AGE
    from app.llm.opencode import RateLimitedError

    monkeypatch.setattr(settings, "opencode_api_key", "test-key")

    class _RateLimitedProvider:
        async def narrate(self, context):
            raise RateLimitedError()

    monkeypatch.setattr("app.llm.narrate.OpenCodeProvider", _RateLimitedProvider)

    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    point = await make_point(db, eq)
    finding = await make_finding(db, point)
    aged_opened_at = datetime.now(UTC) - _DEFER_MAX_AGE - timedelta(minutes=1)
    alert = await make_alert(db, finding, branch, eq, opened_at=aged_opened_at)

    count = await narrate_new_alerts(db)

    assert count == 1
    await db.refresh(alert)
    assert alert.explanation is not None
    assert _is_hebrew(alert.explanation)
    assert alert.narration_source == "template"
