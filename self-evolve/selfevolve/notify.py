"""Best-effort Telegram notification via the `hermes` CLI.

`notify` MUST NEVER raise into the daemon loop — a Telegram outage, a
missing `hermes` binary, a misconfigured gateway, anything at all, must
degrade to a silent no-op rather than take down `process_one`/`main`. Every
call flows through the single private seam `_run`, so tests patch exactly
`selfevolve.notify._run` and never touch the real `hermes` binary or network.

argv verified against the real `hermes send --help` on this host:
`hermes send --to <platform[:chat_id]> <message>` — NOT `--to telegram
--chat <id>` (there is no separate `--chat` flag); the chat id is embedded
in the `--to` target as `telegram:<chat_id>`.
"""

from __future__ import annotations

import subprocess

from selfevolve.config import Config

_TIMEOUT_SECONDS = 15


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    """THE subprocess seam for this module. Tests patch
    `selfevolve.notify._run` and never launch the real `hermes` binary."""
    return subprocess.run(argv, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS)


def notify(cfg: Config, text: str) -> None:
    """Best-effort: send `text` to `cfg.telegram_chat` over Telegram via
    `hermes`. Swallows EVERY exception (missing binary, timeout, non-zero
    exit, anything) — this function must never raise into the loop."""
    try:
        argv = ["hermes", "send", "--to", f"telegram:{cfg.telegram_chat}", text]
        _run(argv)
    except Exception:
        pass
