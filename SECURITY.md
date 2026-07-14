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
untouched by this project, and does not expose any PdM component. The user
also reaches the VPS over SSH via its public IP, so a host firewall is the
riskiest piece of hardening on this box: a mistake can lock out both SSH and
the customer's nginx. Because of that, **`ufw` has intentionally NOT been
enabled** — the network boundary above (no published ports for this app; the
DB has no host port; Caddy binds loopback-only) is what actually protects
the PdM app today, independent of any host firewall.

**Recommended `ufw` configuration (documented, NOT applied)** — the operator
should run this manually, at a moment when a *second*, independent SSH
session can be kept open to verify access survives before the first session
is closed:

```sh
# 1. Baseline: default-deny inbound, default-allow outbound.
ufw default deny incoming
ufw default allow outgoing

# 2. SSH — do this FIRST, before enabling ufw, or you can be locked out.
ufw allow 22/tcp comment 'SSH'

# 3. The customer's existing public nginx (untouched by this project).
ufw allow 80/tcp comment 'existing public nginx'

# 4. Tailscale: the WireGuard UDP port, plus trust the tailnet interface
#    entirely (the PdM app's own traffic arrives only via tailscale0/
#    tailscale serve, on loopback — this rule does not publish it further,
#    it just lets tailnet peers reach whatever the interface carries).
ufw allow 41641/udp comment 'Tailscale WireGuard'
ufw allow in on tailscale0

# 5. Review the rule set BEFORE enabling.
ufw show added

# 6. Enable. ufw will prompt "Command may disrupt existing ssh
#    connections" — answer yes only after step 7 below is already true.
ufw enable

# 7. MANDATORY verification: from a DIFFERENT terminal/machine, open a
#    brand-new `ssh vps` connection (do not reuse the session that ran
#    `ufw enable`). Confirm it connects and the shell is usable, and
#    confirm the customer's nginx still answers on port 80, BEFORE closing
#    the original session. If the new connection fails, run
#    `ufw disable` from the still-open original session immediately.
ufw status verbose
```

Notes for the operator:
- Docker manipulates `iptables` directly for published container ports and
  can bypass `ufw`'s default INPUT chain rules for ports published to
  `0.0.0.0`. This is not a concern for the PdM app specifically — Caddy
  publishes only to `127.0.0.1:8080` (loopback, never reachable from outside
  the host regardless of `ufw`) — but if any *other* container on this VPS
  is later published to `0.0.0.0`, a bare `ufw allow`/`deny` rule may not
  govern it; that needs `DOCKER-USER` iptables rules or `ufw-docker`,
  outside this project's scope.
- IPv6 (`eth0` also carries a public IPv6 address) — the same rules apply
  via `ufw`'s IPv6 support (`IPV6=yes` in `/etc/default/ufw`, the default on
  Ubuntu); confirm that's set before enabling, or IPv6 traffic will be
  unfiltered.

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

### 3a. Federated sign-in — Google OAuth + approved-email allowlist (Plan 11)

A second authentication method sits alongside the local password+TOTP form: a
**"התחבר עם Google"** button that runs Google **OIDC** (Authorization Code +
PKCE). It is a *config-gated optional feature* — with `GOOGLE_OAUTH_CLIENT_ID`
empty the provider is disabled, the endpoints refuse the flow, and the button
is hidden (`app/auth/google.py`, `app/api/oauth.py`, `LoginPage.tsx`), so a
deployment that does not configure a Google client behaves exactly as v0.1.

- **Authentication vs. authorization are split, deliberately.** Google
  authenticates the *identity* (proves control of an email); the
  **`approved_emails` allowlist authorizes** it. A verified Google email that
  is not on the active allowlist is **rejected** with a Hebrew message and the
  attempt is audited (`oauth_login_denied`) — Google sign-in alone grants
  nothing. Role and region come **only** from the matched allowlist entry,
  **never** inferred from the Google profile (`app/api/oauth.py`
  `_find_or_provision_user`; spec Track B / Plan 11 Global Constraints).
- **Role/region is the allowlist's live authority, re-synced on every login.**
  A returning Google user's `role`/`region` are re-read from the current
  allowlist entry on **each** successful login, not just at first
  provisioning (`_sync_role_region`). So a national manager whose grant is
  revoked and re-added at a lower role is actually **downgraded** on their next
  sign-in (and any such change is recorded on that login's `oauth_login` audit
  row as `role_changed_from`/`to`) — the allowlist is never a stale
  first-login snapshot (Plan 11 Task 4 re-review HIGH fix).
- **OIDC token validation (non-negotiable, all enforced):** the ID token's
  RS256 signature is verified against Google's JWKS; `iss` must be
  `accounts.google.com`/`https://accounts.google.com`, `aud` must equal our
  client id, `exp` must be in the future, the per-attempt `nonce` must match
  (replay defense), and `email_verified` must be literally `true` — an
  unverified Google email is rejected (`app/auth/google.py`
  `exchange_code`). Discovery and JWKS are fetched over HTTPS only; a
  malformed token fails closed.
- **Login-CSRF defense (browser-bound state).** The per-attempt `state` is
  both stored server-side (single-use, 10-minute TTL, `oauth_states` table,
  consumed with an atomic `DELETE ... RETURNING`) **and** bound to the
  browser via a `pdm_oauth_state` cookie (`SameSite=Lax`, `httpOnly`); the
  callback rejects the request *before any DB work* if the cookie is missing
  or does not equal the `state` parameter. This closes the RFC 6749 §10.12
  session-fixation vector where an attacker seeds a flow and lands a victim in
  the attacker's session (Plan 11 Task 3 Codex-review HIGH fix).
- **Google SSO satisfies 2FA — by design.** An allowlisted, `email_verified`
  Google identity is trusted as the federated IdP plus its own MFA, so **OAuth
  users carry no app TOTP** (their `password_hash`/`totp_secret` are `NULL`).
  Local (`auth_provider='local'`) accounts keep **mandatory** TOTP unchanged —
  the OAuth path never touches, and can never weaken, local login. `login()`
  fails a non-local / credential-less account closed (a clean 401/423, not a
  cast crash) so a Google user can never be authenticated through the password
  path (`app/services/auth.py`).
- **Same session, same lifecycle.** OAuth success issues the **identical**
  DB-backed `pdm_session` cookie (SHA-256 token hash, `httpOnly` /
  `SameSite=Strict` / `Secure`-when-not-dev, revocable, TTL-bound) via
  `issue_session` — never `login()` — so there is no parallel session
  mechanism to reason about.
- **Allowlist management is national-manager-only and fully audited.** Add /
  revoke live behind `require_roles(NATIONAL_MANAGER)` (`app/api/allowlist.py`,
  UI at `/admin/allowlist`, national-only); every add (`allowlist_added`) and
  revoke (`allowlist_revoked`) writes the append-only audit log. Revoking an
  entry **kills that email's active sessions** — mapped exactly from the
  durable `oauth_login` audit trail (`details.email` → `user_id`), not from
  guessed usernames — so revocation takes effect immediately, not only at the
  next login.

### 3b. Self-service registration — allowlisted email + SMTP code (Plan 12)

A second door onto the same allowlist: an invited person self-provisions a
**local** account (password + self-enrolled TOTP) instead of the admin
minting credentials. Config-gated (empty `SMTP_HOST` → the flow is disabled,
the "הרשמה" button hidden, `/api/auth/signup/*` refuse) — same optional-feature
pattern as Google OAuth. Flow: `POST /api/auth/signup/request` → emailed code
→ `POST /api/auth/signup/verify` → set password + confirm TOTP via `POST
/api/auth/signup/complete` (`app/api/signup.py`).

- **Ownership proof is the emailed code.** The allowlist says *who* is invited;
  a single-use code delivered to the address proves the registrant *owns* it —
  closing the "preempt a colleague's account" hole. The code is 8-char
  high-entropy, stored **sha256-hashed** (never plaintext), single-use, ~10-min
  TTL, and bounded to **5 verify attempts** under a `SELECT ... FOR UPDATE` row
  lock before it dies; a `signup_token` returned by `/verify` is likewise
  stored hashed (mirrors `AuthSession`).
- **Enumeration-safe.** `/signup/request` returns a byte-identical generic 200
  whether or not the email is allowlisted, already-registered, or the mailer is
  off — it is never a membership oracle. Critically, the SMTP send runs in a
  **background task** (not awaited inline), so response *latency* doesn't leak
  eligibility either (a timing side-channel caught in review). A per-email
  `pg_advisory_xact_lock(hashtext(email))` serializes concurrent requests so
  the rate-limiter can't be raced into mail-bombing a victim.
- **Role/region from the allowlist, never self-selected.** The `/complete`
  payload has no role/region field; they are copied verbatim from the active
  `ApprovedEmail` entry, which is **re-checked** at completion (a revoke
  mid-flow blocks the account).
- **Confirmed TOTP before activation.** No account exists until the user proves
  a working code against the server-held pending secret; `last_totp_step` is
  seeded to that step so the confirmation code can't be replayed at first
  login. Local accounts keep mandatory TOTP (v0.1 invariant).
- **One email → one account.** A per-email advisory lock + an audit-trail
  account check (`app/services/accounts.py`) serialize local `/complete` and
  the Google callback against each other, so the two doors can never both mint
  an account for one email; a Google sign-in for a self-registered address
  links `google_sub` onto the existing local user rather than duplicating it.
- **SMTP secret is outbound-only** (VPS → relay), kept out of git; every step
  is audited (`signup_requested` with the true `allowlisted`/`sent`,
  `signup_verify_failed`, `signup_completed`).
- **Current vs. planned:** throttling is **per-email** (the advisory-lock
  serialized 60-second window + the 5-attempt code cap). A **per-IP** throttle
  is deferred — the residual exposure is bounded (the `/request` surface is
  enumeration-generic regardless of source, and `/verify` is capped at 5
  attempts against a high-entropy single-use code), so it is a hardening
  follow-up, not a hole. On the tailnet the source is already an authorized
  network peer.

## 4. Authorization

Four roles, enforced **server-side on every route**, not just hidden in the
UI (`app/models/user.py:Role`, `app/api/rbac.py`):

- **`national_manager`** — full fleet visibility; can tune alert thresholds,
  manage contractors, run the demo panel, and open/close service calls
  anywhere.
- **`regional_manager`** — scoped to their own region: open service calls,
  acknowledge/mute alerts, and approve the regional work plan. Threshold
  tuning, contractor management, and the demo panel are **national-only** — a
  regional manager gets `403` on those (verified in UAT 7.3).
- **`technician`** — sees and updates only the work orders assigned to them
  (`PATCH /api/work-orders/{id}`, restricted to `Assignee.user_id == user.id`:
  status transitions + execution notes). A technician **cannot** acknowledge
  or mute alerts, tune thresholds, convert insights, or see fleet-wide data —
  alert ack/mute/unmute are manager-only (`_MANAGER_ROLES`, `app/api/alerts.py`).
- **`executive`** — read-only everywhere. Every mutating route (opening a
  service call, changing a work order's status, tuning a threshold, acking or
  muting an alert, converting an insight, running the demo panel) is guarded
  with `require_roles(...)` that excludes `executive`; the executive role
  cannot mutate any state through the API, not merely through the UI
  (guards in `app/api/alerts.py` `_MANAGER_ROLES`, `workplan.py`,
  `thresholds.py`, `insights.py`, `demo.py` — least-privilege per route).
- **Region scoping** is applied as a SQL predicate at the query level
  (`region_filter(user)` in `app/api/rbac.py`, used consistently across
  `overview.py`, `branches.py`, `branch_detail.py`, `alerts.py`,
  `workplan.py`, `energy.py`, `insights.py`, the notification WebSocket, and
  the savings model) — a regional manager's queries are `WHERE
  branch.region = <their region>` at the database, not filtered after the
  fact in application code.
- **The `/api/situation` composition endpoint (Plan 10)** — the recursive
  situation view's single read-only endpoint (`app/api/situation.py`,
  composing scores/alerts/forecasts/insights/work-orders into
  `{verdict, feed, rail, breadcrumb}`) — routes ALL scope resolution through
  one chokepoint (`app/situation/scope.py` `resolve_branch_ids`, called
  before any data read) that ANDs the same `region_filter(user)` and applies
  the **identical-404** guard (`_scoped_branch`: an out-of-region OR
  nonexistent `branch:`/`equipment:` scope returns a byte-identical
  `404 {"detail":"not_found"}`, never a distinguishable 403, so scope
  existence never leaks). `region_filter` is imported ONLY in `scope.py`
  within that module; the downstream verdict/feed/rail builders consume the
  already-resolved, region-filtered branch-id set and never re-query it, so
  there is no path to widen a regional caller's visibility. The endpoint is
  read-only (no `AuditLog`, no mutation) and nulls every action button for
  the `executive` role (both Codex-reviewed).

**Fail-closed region scoping (implemented).** `region_filter` returns `None`
(meaning "no restriction") for the national/executive roles by design, and
otherwise returns a `WHERE branch.region = <region>` predicate. A
regional/technician account whose `region` is unset (`NULL`) now resolves to
an **empty** scope (a predicate matching no branches), never the unrestricted
fleet — the fail-safe direction. This closes the earlier "null region falls
open" gap (`app/api/rbac.py`; the guard no longer depends on every account
happening to have a region assigned).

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

- **Authentication (local)**: `login_success`, `login_failed` (with reason),
  `login_locked`, `logout`.
- **Authentication (Google OAuth, Plan 11)**: `oauth_login` (successful
  federated login, with `email`/`user_id` and any `role`/`region`
  re-sync — see §3a), `oauth_login_denied` (a verified Google identity not
  on the active allowlist, or with an unverified email), `oauth_login_failed`
  (a rejected/failed attempt *before* an identity was even established:
  `reason` is `invalid_state` for a CSRF/expired/replayed `state`,
  `oidc_exchange` for a failed token exchange, or `user_cancelled` for a
  consent-screen cancel — never PII, `app/api/oauth.py`).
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
- **Allowlist admin (Plan 11)**: `allowlist_added` (new grant or
  reactivation of a revoked entry, including the overwritten prior
  role/region on a reactivation) and `allowlist_revoked` (soft-revoke,
  paired with killing that email's active Google-issued sessions —
  `app/api/allowlist.py`).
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
  OpenCode API key, VAPID keys, Google OAuth client id/secret) and is **not
  committed to this repository** (git-ignored; `deploy/.env.example` documents
  every variable's name and purpose with placeholder/blank values only). On the
  VPS it is stored with file mode `600` (owner-only read/write).
- The Google OAuth client secret (`GOOGLE_OAUTH_CLIENT_SECRET`) is used
  **outbound only** — it authenticates this backend's server-to-server
  token-exchange call *to* Google's token endpoint (`app/auth/google.py`);
  it never reaches the frontend or the browser (the browser only ever sees the
  public client id in the redirect to Google). Leaving it (and the client id)
  empty disables the whole Google flow — the feature is strictly opt-in per
  deployment.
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
- **Backups**: a nightly `pg_dump` runs on the VPS via root's crontab
  (`/root/pdm-backups/backup.sh`, cron entry `17 3 * * *`), gzipped to
  `/root/pdm-backups/pdm-YYYY-MM-DD.sql.gz`, rotating to keep the 7 most
  recent daily dumps. The script only replaces the previous day's file if
  the new dump is non-empty (a failed/short dump never overwrites a good
  one). Verified 2026-07-12: a manual run produced
  `pdm-2026-07-12.sql.gz` (~240 MB), `gzip -t` passed, and the decompressed
  content is a well-formed `pg_dump` SQL script (`PostgreSQL database
  dump` header, `CREATE EXTENSION timescaledb`, table DDL, ~46M lines).
  Backups currently live on the VPS itself (`/root/pdm-backups`, mode
  `700`, root-only) — they are **not yet shipped off-box**; if the VPS is
  lost entirely the backups are lost with it. Shipping a copy off-VPS
  (e.g. `rsync`/object storage) is a follow-up, not yet implemented.

  **Restore procedure:**
  ```sh
  # On the VPS, from /root/pdm/deploy:
  # 1. Stop the app so nothing writes to the DB during restore.
  docker compose stop backend caddy

  # 2. Restore into the running db container (drops and recreates data;
  #    use a scratch DB first if you want to inspect before committing).
  zcat /root/pdm-backups/pdm-<DATE>.sql.gz | \
    docker compose exec -T db psql -U pdm -d pdm

  # 3. Restart the app.
  docker compose start backend caddy
  ```
  For a full disaster-recovery drill (new VPS/volume), instead `dropdb`/
  `createdb pdm` first, or restore into a fresh `pgdata` volume, before
  piping in the dump — restoring into a *populated* `pdm` DB, as above,
  relies on the dump's own `CREATE`/`DROP` statements and TimescaleDB
  extension bootstrapping working idempotently, which is normal `pg_dump`
  behavior but hasn't been drilled end-to-end on a from-scratch VPS.
- **OS patching**: `unattended-upgrades` (package `unattended-upgrades
  2.9.1+nmu4ubuntu1`) is installed and enabled on the VPS —
  `/etc/apt/apt.conf.d/20auto-upgrades` sets
  `APT::Periodic::Update-Package-Lists "1"` and
  `APT::Periodic::Unattended-Upgrade "1"`; `/etc/apt/apt.conf.d/
  50unattended-upgrades` allows origins `${distro_id}:${distro_codename}`
  and `${distro_id}:${distro_codename}-security` (plus ESM security
  origins). `apt-daily.timer` and `apt-daily-upgrade.timer` are enabled,
  and `/var/log/unattended-upgrades/unattended-upgrades.log` shows recent
  runs. This predates this hardening pass (already present on the VPS) —
  verified in place, not newly installed.
- **Read-only container root filesystems**: `deploy/docker-compose.yml`
  now sets `read_only: true` on `backend` (with a `tmpfs: [/tmp]` for
  `UV_CACHE_DIR=/tmp/uv-cache`, its only runtime write target — app code
  is baked into the image and never written to) and on `caddy` (with
  `tmpfs: [/config, /tmp]`, since TLS/PKI state that must persist lives in
  the separate `caddy_data` volume at `/data`, while `/config`'s autosave
  state and `/tmp` buffering are fine to lose on restart). The `db`
  service is intentionally left writable — Postgres/TimescaleDB need a
  writable root beyond their data volume (temp files, Unix sockets,
  init-time bootstrapping). Validated with a local, throwaway `docker
  compose -p pdm_hardening_test up` cycle: all three services started
  healthy, `/` and `/healthz` answered `200` through the loopback port,
  `touch` inside `backend`'s and `caddy`'s root filesystems failed with
  `Read-only file system` while their tmpfs paths accepted writes, and the
  stack was torn down (`down -v`) afterward — this was a local test only,
  never applied to the live VPS; it lands on the VPS at the Plan 9 Task 6
  redeploy.
- **Loopback-only port binding by default**: `deploy/docker-compose.yml`'s
  `caddy` service now publishes `127.0.0.1:8080:80` directly (previously
  `0.0.0.0:443`+`0.0.0.0:80`) — matching what `tailscale serve` expects and
  what the VPS's (uncommitted) `docker-compose.override.yml` was already
  overriding it to. A fresh `docker compose up` with no override can no
  longer expose the app on a public interface even by operator mistake.
- **Host firewall**: documented, not applied — see §1 for the exact
  recommended `ufw` rules and the verification procedure required before
  enabling.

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
