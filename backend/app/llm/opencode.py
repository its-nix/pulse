"""OpenCode LLM provider: OpenAI-compatible chat completions (spec §4.5).

`OpenCodeProvider.narrate()` never raises — every failure mode (malformed
JSON, HTTP error, timeout) resolves to `None`, and the caller
(`app.llm.narrate.narrate_new_alerts`) falls back to `TemplateNarrator` in
that case (never blocks alert creation/visibility, per ADR 0002 and the
Task 4 hook).

Retry policy (binding, matches the brief's test matrix exactly): a retry is
only attempted when a response WAS received but its content wasn't valid
JSON matching the expected shape ("malformed"). A transport-level failure
(timeout, non-2xx HTTP status, connection error) is NOT retried — it
returns `None` immediately. So: malformed-then-valid -> exactly 2 calls,
used; malformed-twice -> exactly 2 calls, `None`; timeout/non-200 -> exactly
1 call, `None`.

429 exception (rate limiting): a `429 Too Many Requests` is the ONE
transport failure that does not collapse to `None` — it raises
`RateLimitedError` out of `narrate()` instead. The narration pass
(`app.llm.narrate`) treats that as "the free-tier limit is exhausted right
now", trips a per-pass circuit breaker so it stops hammering the provider,
and DEFERS the alert (leaves `explanation` NULL) so a later cycle retries it
once the window resets — rather than burning a permanent template on it. A
429 is logged at DEBUG (not WARNING): a rate-limited free tier is expected
and must not spam the logs (the observed failure mode was ~98 429-WARNINGs
per 2 minutes). See `app.llm.narrate` for the breaker + bounded-defer policy.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.core.config import settings
from app.llm.provider import LLMProvider, Narration, NarrationContext

logger = logging.getLogger(__name__)


class RateLimitedError(Exception):
    """The provider returned `429 Too Many Requests`. Raised out of
    `OpenCodeProvider.narrate()` (not collapsed to `None` like other transport
    failures) so `app.llm.narrate` can trip its per-pass circuit breaker and
    defer the alert for a later cycle instead of writing a permanent template.
    Carries no payload — its type is the whole signal."""


_RETRY_NUDGE = "\n\nהחזר JSON תקין בלבד, בפורמט המבוקש, ללא טקסט נוסף ולא markdown."

_SYSTEM_PROMPT = (
    "אתה עוזר תחזוקה מונעת (PdM) עבור רשת סניפים בישראל. בהינתן פרטי התראה, "
    "כתוב הסבר בעברית בן 2-3 משפטים: מה נמדד, מהי החריגה מהסף, וההסתברות/טווח "
    "הזמן הצפוי (אם רלוונטי) — ופעולה מומלצת אחת, קצרה וברורה. חשוב: התאם את "
    "ניסוח הסף לחומרת ההתראה בדיוק כפי שצוינה (\"קריטי\" מול \"אזהרה\") — אל "
    "תכתוב \"סף אזהרה\" עבור התראה קריטית ולהיפך. אם ההתראה מבוססת על חיישן "
    "בוליאני (כגון חיישן הצפה) אל תשתמש בניסוח של חציית סף מספרי. "
    "החזר אך ורק JSON תקין בפורמט הבא, ללא טקסט נוסף ולא markdown: "
    '{"explanation": "...", "recommended_action": "..."}'
)


_SEVERITY_HE = {"critical": "קריטי", "warning": "אזהרה", "info": "מידע"}


def _severity_label(severity: str) -> str:
    return _SEVERITY_HE.get(severity, severity)


def _sanitize_details_for_prompt(details: dict[str, Any]) -> dict[str, Any]:
    """Strip Plan 7 demo-warp fields before `details` reaches the LLM (spec §4.1).

    The LLM is EXTERNAL-facing (spec §4.1: "internally honest, externally
    natural"), so it must never see the raw `warp_factor` or the near-instant
    real `eta_iso` a warp-tagged trend finding carries alongside the
    display-correct `eta_simulated_iso` (see `app.engine.forecast`). When
    `eta_simulated_iso` is present, it becomes THE `eta_iso` the model sees —
    one ETA, the honest-looking one — and `warp_factor` is dropped outright.
    Details with no `eta_simulated_iso` key (i.e. every non-warp finding, the
    overwhelming common case) pass through as the exact same object: no copy,
    no behavior change, byte-identical prompt output to before this function
    existed.
    """
    if "eta_simulated_iso" not in details:
        return details
    sanitized = dict(details)
    sanitized.pop("warp_factor", None)
    sanitized["eta_iso"] = sanitized.pop("eta_simulated_iso")
    return sanitized


def _build_user_prompt(context: NarrationContext) -> str:
    details = _sanitize_details_for_prompt(context.details)
    return (
        f"כותרת ההתראה: {context.alert_title}\n"
        f"סניף: {context.branch_name}\n"
        f"ציוד: {context.equipment_label} ({context.equipment_kind})\n"
        f"פרמטר: {context.parameter}\n"
        f"סוג ממצא: {context.finding_kind}\n"
        f"חומרת ההתראה: {_severity_label(context.severity)}\n"
        f"פרטים: {json.dumps(details, ensure_ascii=False)}"
    )


def _strip_markdown_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text[3:]
        if text.lower().startswith("json"):
            text = text[4:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    return text


def _parse_narration(content: str) -> Narration | None:
    text = _strip_markdown_fence(content)
    try:
        data: Any = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    explanation = data.get("explanation")
    recommended_action = data.get("recommended_action")
    if not isinstance(explanation, str) or not explanation.strip():
        return None
    if not isinstance(recommended_action, str) or not recommended_action.strip():
        return None
    return Narration(explanation=explanation.strip(), recommended_action=recommended_action.strip())


class OpenCodeProvider(LLMProvider):
    """OpenAI-compatible chat-completions provider for OpenCode (OPENCODE_* env)."""

    def __init__(self) -> None:
        self._base_url = settings.opencode_base_url.rstrip("/")
        self._model = settings.opencode_model
        self._api_key = settings.opencode_api_key
        self._timeout_s = settings.opencode_timeout_s

    async def _call(self, messages: list[dict[str, str]]) -> str | None:
        """One HTTP round trip. Returns the raw message content, or None on any failure."""
        url = f"{self._base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload = {"model": self._model, "messages": messages}
        try:
            async with httpx.AsyncClient(timeout=self._timeout_s) as client:
                response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
            return str(data["choices"][0]["message"]["content"])
        except httpx.HTTPStatusError as exc:
            # 429 is expected on a rate-limited free tier — log at DEBUG (not
            # WARNING) so it can't spam the logs, and raise so the pass can
            # defer rather than permanently template. Any other non-2xx is a
            # real failure: WARNING + None (unchanged behavior).
            if exc.response.status_code == 429:
                logger.debug("OpenCode rate limited (429); deferring narration")
                raise RateLimitedError() from exc
            logger.warning("OpenCode call failed: %s", exc)
            return None
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning("OpenCode call failed: %s", exc)
            return None

    async def narrate(self, context: NarrationContext) -> Narration | None:
        """Narrate one alert via OpenCode chat completions. Never raises."""
        try:
            user_prompt = _build_user_prompt(context)
            messages = [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ]
            content = await self._call(messages)
            if content is None:
                return None  # transport-level failure: no retry

            narration = _parse_narration(content)
            if narration is not None:
                return narration

            # malformed JSON: exactly one retry with a nudge appended
            retry_messages = [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt + _RETRY_NUDGE},
            ]
            retry_content = await self._call(retry_messages)
            if retry_content is None:
                return None
            return _parse_narration(retry_content)
        except RateLimitedError:
            # Distinct from every other failure: propagate so the pass can
            # trip its circuit breaker and defer, not fall back to a template.
            raise
        except Exception:
            logger.exception("OpenCode narrate() failed unexpectedly")
            return None
