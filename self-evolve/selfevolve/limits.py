"""Kill switch + deploy-rate cap — the two coarse safety valves that gate
the daemon's main loop (`selfevolve.daemon.main`) BEFORE it ever calls
`process_one`.

`is_paused` is the human kill switch: a `PAUSE` file (`cfg.pause_file`)
dropped anywhere halts the loop between issues, no code change required.

`deploys_this_hour`/`over_rate` are the rate cap: every successful deploy
appends a `time.time()` timestamp (one per line) to `cfg.deploy_count_file`
via `record_deploy`; `deploys_this_hour` counts only timestamps within the
last 3600 seconds (a plain sliding window over wall-clock `time.time()` —
no calendar-hour bucketing, so a burst spanning a clock-hour boundary is
still capped correctly), and `over_rate` is true once that count reaches
`cfg.max_deploys_per_hour`.
"""

from __future__ import annotations

import time

from selfevolve.config import Config

_WINDOW_SECONDS = 3600


def is_paused(cfg: Config) -> bool:
    """True iff the kill-switch file (`cfg.pause_file`) exists."""
    return cfg.pause_file.exists()


def record_deploy(cfg: Config) -> None:
    """Append the current `time.time()` timestamp as one line to
    `cfg.deploy_count_file`, creating its parent directory if needed."""
    cfg.deploy_count_file.parent.mkdir(parents=True, exist_ok=True)
    with cfg.deploy_count_file.open("a") as f:
        f.write(f"{time.time()}\n")


def deploys_this_hour(cfg: Config) -> int:
    """Count of `record_deploy` timestamps within the last `_WINDOW_SECONDS`.

    A missing file (no deploys ever recorded) counts as zero. A line that
    fails to parse as a float is skipped rather than raising — a corrupt or
    hand-edited count file must never crash the loop.
    """
    if not cfg.deploy_count_file.exists():
        return 0
    cutoff = time.time() - _WINDOW_SECONDS
    count = 0
    for raw_line in cfg.deploy_count_file.read_text().splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            timestamp = float(line)
        except ValueError:
            continue
        if timestamp >= cutoff:
            count += 1
    return count


def over_rate(cfg: Config) -> bool:
    """True iff `deploys_this_hour(cfg) >= cfg.max_deploys_per_hour`."""
    return deploys_this_hour(cfg) >= cfg.max_deploys_per_hour
