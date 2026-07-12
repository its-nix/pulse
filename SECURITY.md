# Security architecture — PdM v0.1

This document describes the security posture of the PdM (predictive maintenance)
demo/pilot system, layer by layer, per spec §7 ("defense in depth, all layers
real and inspectable"). Every claim below maps to code or configuration that
actually exists in this repository or on the deployed VPS — nothing here is
aspirational. Where a control is planned but not yet implemented, that is
stated explicitly rather than glossed over.

The system is not internet-facing. It is reachable only over a private
Tailscale mesh network, which mirrors the production architecture described
in the PRD (a private APN / carrier network connecting branches — §2): no
component of this application is designed to be exposed on the public
internet, in the demo or in a future production rollout.

---

## 1. Network

The application (frontend, API, database) is served **only** over the
tailnet — a private WireGuard-based mesh network (Tailscale). It is not
published on a public port; there is no `0.0.0.0:443` for this app on the
VPS. Reaching the login page at all requires the requesting device to hold a
Tailscale identity (a WireGuard key) already authorized onto the same
tailnet — an unauthenticated attacker on the open internet cannot even see
that the application exists, let alone reach its login form.

Concretely: the app is exposed via `tailscale serve`, not `tailscale
funnel`. `tailscale serve status` on the VPS confirms `(tailnet only)`. The
app's own reverse proxy (Caddy) is bound to `127.0.0.1` only (loopback),
never `0.0.0.0`; Tailscale's local proxy is the sole path in. The database
container publishes no host port at all — `deploy/docker-compose.yml`'s `db`
service has no `ports:` mapping, so Postgres/TimescaleDB is reachable only
from other containers on the compose-internal Docker network, never from the
host network or the tailnet directly.

This mirrors the PRD's private-APN story (§2): in a real branch-network
deployment, the equivalent boundary is the bank's own private carrier
network rather than Tailscale, but the principle is identical — the
application is never designed to answer requests from the open internet.

**Current vs. planned:** the VPS also runs the customer's own public nginx
on `0.0.0.0:80` for unrelated services — that is pre-existing infrastructure,
untouched by this project, and does not expose any PdM component. A
host-level firewall (allow-list SSH + the customer's existing nginx port +
Tailscale, default-deny everything else) is planned hardening (tracked as
Plan 9 Task 5); until it is applied and verified not to lock out SSH access,
the network boundary above (no published ports for this app) is what
actually protects it, not a host firewall. The exact recommended firewall
commands will be documented here once verified safe to apply.

## 2. Transport

All traffic to the app is TLS end-to-end, including inside the tailnet —
there is no plaintext hop. `tailscale serve` terminates TLS using a
Tailscale-managed Let's Encrypt certificate for the tailnet's `*.ts.net`
domain name, so a normal browser sees a valid certificate with no warning
(verified on the live deploy: `https://<host>.<tailnet>.ts.net`). Internally,
Caddy proxies from that HTTPS front door to the backend over loopback inside
the same VPS. `ENV=production` on the deployed instance also turns on
`Secure` session cookies (see §3), which only work correctly over HTTPS —
another layer that ties the deployed configuration to TLS actually being
present.

## 3. Authentication

- **Password hashing**: Argon2id via the `argon2-cffi` library
  (`backend/app/core/security.py`, `hash_password`/`verify_password`), using
  the library's default (RFC 9106 low-memory) cost parameters. Passwords are
  never stored or logged in plaintext.
- **Mandatory TOTP two-factor authentication**: every user account carries a
  TOTP secret (`app/models/user.py`); login requires both the password *and*
  a valid 6-digit TOTP code (`verify_totp`, `pyotp`, ±1 time-step window) —
  there is no username/password-only login path. Provisioning URIs
  (`otpauth://...`) are generated at seed time for enrollment into a
  standard authenticator app.
- **Session cookies**: `httpOnly`, `SameSite=Strict`, and `Secure` when
  `ENV` is not `dev` (`app/api/auth.py:_cookie_kwargs`) — the cookie is
  inaccessible to JavaScript and is never sent cross-site. Sessions are
  server-side state (`AuthSession` rows keyed by a SHA-256 hash of a random
  32-byte token, not the raw token) with a configurable TTL
  (`session_ttl_minutes`, default 8 hours) and are explicitly revocable
  (`logout` sets `revoked_at`; revoked/expired sessions are rejected at
  every read, `get_session_user`).
- **Login throttling + lockout**: 5 consecutive failed attempts locks the
  account for 15 minutes (`MAX_FAILED_ATTEMPTS` / `LOCK_MINUTES`,
  `app/services/auth.py`); the failure counter resets on a successful login.
- **Timing-equalized login**: an unknown username still runs a full (dummy)
  Argon2 verification before returning, so the response-time difference
  between "unknown user" and "wrong password for a real user" does not leak
  which usernames exist (`_DUMMY_HASH` in `app/services/auth.py`).
- **Audit trail on every attempt**: `login_success`, `login_failed` (with a
  reason), and `login_locked` are all written to the append-only audit log
  (§5) as part of the same transaction as the login decision.

**Current vs. planned (stated honestly):**
- TOTP's ±1-step validity window means a code is technically valid for ~90
  seconds; a captured code cannot be replayed within that window, though —
  `User.last_totp_step` (migration `5f2b24b521d1`) records the last
  timestep each user has consumed, and `login()` rejects a code whose
  matched step is `<=` that high-water mark even though it's still
  cryptographically in-window (Plan 9 Task 2c, `app/services/auth.py`). The
  check-and-bump is done under `SELECT ... FOR UPDATE` on the user row
  (task-2 re-review HIGH finding fix) so two concurrent logins presenting
  the same code can't both race past a stale in-memory read of
  `last_totp_step` — the loser blocks, re-reads the updated value, and is
  rejected.
- v0.1 has no self-service password-change flow (accounts are provisioned by
  seeding), so there is currently no "invalidate other sessions on password
  change" behavior to describe — there is nothing to invalidate against yet.
  Sessions can be revoked today via logout, and expire on their own after
  the TTL regardless.
- Expired sessions are rejected correctly at every read today; old rows are
  also purged from the table by a periodic background job
  (`purge_expired_sessions`, Plan 9 Task 2d, wired into `app/main.py`'s
  startup) so the table doesn't grow unbounded — pure housekeeping, revocation
  and expiry are already enforced at read time regardless of purge cadence.

## 4. Authorization

Four roles, enforced **server-side on every route**, not just hidden in the
UI (`app/models/user.py:Role`, `app/api/rbac.py`):

- **`national_manager`** — full fleet visibility, can tune alert thresholds,
  manage contractors, and open/close service calls anywhere.
- **`regional_manager`** — same capabilities as national manager, scoped to
  their own region only.
- **`technician`** — sees and updates only work orders assigned to them
  (status transitions, execution notes); cannot see fleet-wide data or
  mutate thresholds.
- **`executive`** — read-only everywhere. Every mutating route (opening a
  service call, changing a work order's status, tuning a threshold, muting
  an alert, etc.) is guarded with `require_roles(...)` that explicitly
  excludes `executive`; the executive role cannot mutate any state through
  the API, not merely through the UI (see e.g. `app/api/alerts.py`'s
  `_NOT_EXECUTIVE` guard, mirrored across `workplan.py`, `thresholds.py`).
- **Region scoping** is applied as a SQL predicate at the query level
  (`region_filter(user)` in `app/api/rbac.py`, used consistently across
  `overview.py`, `branches.py`, `branch_detail.py`, `alerts.py`,
  `workplan.py`, `energy.py`, `insights.py`, the notification WebSocket, and
  the savings model) — a regional manager's queries are `WHERE
  branch.region = <their region>` at the database, not filtered after the
  fact in application code.

**Current vs. planned (stated honestly):** `region_filter` returns `None`
(meaning "no restriction") for the national/executive roles by design, and
otherwise returns the caller's `region` column. A regional/technician
account whose `region` is unset (`NULL`) would today also get `None` back
from that function and therefore see the *unrestricted* fleet instead of an
*empty* scope — the opposite of fail-safe. In practice every seeded
regional/technician account has a region assigned, so this has not
manifested, but the guard should not depend on that discipline holding
forever. An explicit "null region on a non-national role → empty scope, not
all branches" guard is planned hardening (Plan 9 Task 2), tracked here
rather than silently left implicit.

## 5. Auditability

`AuditLog` (`app/models/audit.py`) is an append-only table: the model
exposes no update or delete path anywhere in the codebase, only `INSERT` —
"append-only" as an application-level discipline (every write goes through
`db.add(AuditLog(...))`, never an `UPDATE`/`DELETE` against the table) is
now also backed by a database-level guarantee (Plan 9 Task 2b, migration
`b5e05cb2c761`): a `BEFORE UPDATE OR DELETE ... FOR EACH ROW` trigger plus a
`BEFORE TRUNCATE ... FOR EACH STATEMENT` trigger, both RAISing, so direct
SQL tampering (a bad manual query, a future bug, a compromised DB
credential) fails loudly instead of silently. The two-trigger split exists
because Postgres never fires a row-level trigger for `TRUNCATE` — only an
explicitly-registered statement-level trigger for that event catches it;
the first version of this migration only had the row-level trigger, which
the task-2 re-review caught as a live gap (`TRUNCATE audit_log;` bypassed
it entirely). `INSERT` and `SELECT` are untouched.

**Residual risk, stated honestly:** the app connects as `pdm`, the table's
*owner*. An owner can always run `ALTER TABLE audit_log DISABLE TRIGGER
ALL;` before tampering, and no trigger can stop that — a compromised `pdm`
credential that knows to disable triggers first still wins. These triggers
raise the bar against the common cases (accidental UPDATE/DELETE/TRUNCATE,
a naive tamper attempt that doesn't think to disable triggers) but don't
fully close the same-role-compromise threat model. Full closure needs a
separate, non-owner application role granted only `INSERT`/`SELECT` on
`audit_log` — a larger change, tracked as follow-up, not yet done.

Actions actually written to the audit log today, as implemented:

- **Authentication**: `login_success`, `login_failed` (with reason),
  `login_locked`, `logout`.
- **Alert lifecycle**: alert opened (engine-side), acknowledgement, manual
  close, mute/unmute.
- **Threshold changes**: fleet-wide and per-equipment threshold edits
  (`app/api/thresholds.py`) — required by PRD §9.2 ("tunable thresholds,
  changes audited").
- **Work-order transitions**: creation (service call opened from an alert),
  status changes, closure with execution notes (`app/api/workplan.py`).
- **Notification deliveries**: dispatch/escalation events written by the
  notification engine (`app/notify/engine.py`).
- **Insight-card actions**: dismiss, convert-to-work-order
  (`app/api/insights.py`).
- **Demo-panel actions**: scenario trigger, abort, reset
  (`app/api/demo.py`, `app/demo/service.py`) — every demo action a
  presenter takes is itself audited, so a client can inspect the log after
  a live demo and see exactly what was simulated versus what was a genuine
  system reaction.

Every audit row carries an actor (nullable for system-initiated actions), an
action name, an optional entity reference, a JSONB details blob, and a
server-generated timestamp — enough to reconstruct the full chain from
"threshold crossed" through "work order closed" for any given incident.

## 6. Secrets

- `deploy/.env` on the VPS holds all secrets (DB password, seed password,
  OpenCode API key, VAPID keys) and is **not committed to this repository**
  (git-ignored; `deploy/.env.example` documents every variable's name and
  purpose with placeholder/blank values only). On the VPS it is stored with
  file mode `600` (owner-only read/write).
- The database password is generated randomly per install, not a shared
  default (`POSTGRES_PASSWORD` has no fallback in `docker-compose.yml` —
  `${POSTGRES_PASSWORD:?set in .env}` fails the compose file to start if
  unset, forcing a deliberate value).
- The OpenCode LLM API key is used **outbound only** — it is attached as an
  `Authorization` header on requests this backend makes *to* the OpenCode
  API (`app/llm/opencode.py`); nothing in this system accepts inbound
  requests authenticated by that key, and the key never reaches the
  frontend or the browser.
- Web Push (VAPID) keys are optional; if unset, push delivery no-ops with a
  log line rather than failing the app — the demo does not require them to
  function.

## 7. Ops hygiene

- **Non-root containers**: the backend image creates and runs as an
  unprivileged user (`useradd -r -u 10001 appuser`; `USER appuser` in
  `backend/Dockerfile`), not root.
- **Database not published**: as in §1, the `db` service in
  `deploy/docker-compose.yml` has no host port mapping.
- **Pinned dependencies**: the backend uses a `uv.lock` lockfile (`uv sync
  --frozen` in the Dockerfile build); the frontend uses `package-lock.json`
  (`npm ci`) — both CI and container builds use pinned, reproducible
  dependency graphs rather than floating version ranges.
- **CI** (`.github/workflows/ci.yml`): on every push/PR, a backend job runs
  `ruff check`, `mypy app`, and the full `pytest` suite (against a
  `testcontainers`-provisioned `timescale/timescaledb:latest-pg16`
  container — the GitHub Actions `ubuntu-latest` runner has Docker
  available by default, so no separate service container is declared); a
  frontend job runs `oxlint`, `tsc -b --noEmit`, `vitest`, and a production
  build; an **audit job** runs `pip-audit` against the backend's `uv`
  environment and `npm audit --omit=dev` against the frontend's production
  dependency tree; a docker job builds the backend image.

### Audit findings

Run locally (also wired into CI as the `audit` job, `.github/workflows/ci.yml`):

- **Backend** — `uv run --with pip-audit pip-audit` (scans all 91 resolved
  packages in the `uv`-managed environment, including transitive
  dependencies, against the PyPI/OSV advisory databases): **no known
  vulnerabilities found.**
- **Frontend** — `npm audit --omit=dev` (production dependency tree only:
  `echarts`, `react`, `react-dom`, `react-router-dom` and their
  transitives): **0 vulnerabilities.** (`npm audit` including devDependencies
  is likewise clean: 0 vulnerabilities.)

No lockfile changes were required. This is a point-in-time result (checked
2026-07-12) — re-run both commands periodically (the CI `audit` job does
this on every push/PR) since new advisories are published continuously
against unchanged code.
- **Backups**: not yet automated. A nightly `pg_dump`, compressed and
  shipped off the VPS with rotation, is planned (Plan 9 Task 5); the restore
  procedure will be documented in this section once the job exists.
- **OS patching**: `unattended-upgrades` for security updates is planned
  (Plan 9 Task 5), not yet enabled.
- **Read-only container root filesystems** (where the container doesn't
  need a writable root — the database naturally excepted) are planned
  (Plan 9 Task 5), not yet applied.

## 8. LLM data-processing disclosure

Alert narration — the plain-Hebrew explanation and recommended action shown
on Alert and AI-Insight cards — is, when an OpenCode API key is configured,
generated by sending structured alert context (equipment, branch name,
measured parameter, severity, and the relevant finding details) to an
**external, third-party LLM provider** (OpenCode) over HTTPS. In this v0.1
demo, that context describes **synthetic, simulator-generated data** — no
real branch telemetry or customer data is ever involved, because the entire
fleet is a deterministic simulation.

For a production deployment against real branch telemetry, sending any of
that context to an external LLM provider would need to go through a formal
data-processing agreement (DPA) with that provider, and should be evaluated
against the customer's own data-residency and third-party-processor
requirements before being enabled. This system is architected so that
decision doesn't have to be made under time pressure: the `LLMProvider`
interface (`app/llm/provider.py`) is a narrow seam with exactly one
implementation swapped in today (`OpenCodeProvider`); an on-premises or
EU-hosted model could be substituted behind the same interface without
touching any other part of the system.

Two structural guarantees bound the blast radius of this integration,
independent of which provider is behind the seam:
- **The LLM never decides whether an alert exists.** Per ADR 0002, alerts
  are opened and closed exclusively by the deterministic rule engine and
  trend forecaster. `app/llm/narrate.py` only ever reads existing
  `Alert`/`Finding`/`Equipment`/`Branch` rows and writes back
  `explanation`/`recommended_action`/`narration_source` on rows that already
  exist — there is no `db.add(Alert(...))` anywhere in that module.
- **The LLM is optional at runtime.** If no API key is configured, or the
  provider fails or times out, narration falls back automatically and
  silently to a deterministic, fully offline Hebrew template
  (`TemplateNarrator`) — the alert is fully usable, visible, and actionable
  either way; only the polish of the wording differs.

---

*This document is maintained alongside the codebase it describes. If a
claim above stops matching the implementation, fix the implementation or
fix this document — do not let them drift apart.*
