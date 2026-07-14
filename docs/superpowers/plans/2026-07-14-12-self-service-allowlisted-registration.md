# PdM v0.2.1 — Plan 12: Self-Service Allowlisted Registration (SMTP email-code) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an allowlisted (invited) email self-provision a local account — prove email ownership via an emailed verification code, then set their own password and self-enroll TOTP — so the admin manages only the allowlist (who + role/region), never passwords or 2FA tokens (spec §1).

**Architecture:** A config-gated SMTP mailer seam (stdlib `smtplib` in a thread — no new dependency) sends a single-use, rate-limited, hashed verification code to an allowlisted email. New `email_verification_codes` + `signup_sessions` tables carry the two-phase flow (code → confirmed-TOTP → account). New `/api/auth/signup/*` endpoints reuse the existing argon2id hashing, `pyotp` TOTP helpers, `ApprovedEmail` allowlist, and `pdm_session` issuance. Role/region come only from the allowlist entry; the endpoint surface is enumeration-safe (generic responses). A small `signup/` frontend three-step flow, config-gated like the Google button.

**Tech Stack:** Backend FastAPI + SQLAlchemy 2 async + Alembic (one migration); stdlib `smtplib`/`email.message` run via `asyncio.to_thread` (NO new dependency); frontend React 19 + TS + Vite + Tailwind v4 RTL, Vitest. Reuses `pyotp`, `argon2-cffi`.

## Global Constraints

- **Spec:** docs/superpowers/specs/2026-07-14-v0.2.1-self-service-allowlisted-registration-design.md binds.
- **Allowlist is authorization; the emailed code is ownership proof.** Role/region are copied VERBATIM from the matched active `ApprovedEmail` entry at account creation — NEVER from the request body. A revoked/absent allowlist entry can never register (checked via `find_active`).
- **Enumeration-safe (DECISION: generic messaging).** `POST /api/auth/signup/request` returns an IDENTICAL generic 200 whether or not the email is allowlisted/registered; a code is emailed only when eligible. The endpoint must not be an allowlist-membership oracle.
- **Codes:** 8-char high-entropy (unambiguous alphabet, no 0/O/1/I/l), stored **sha256-hashed** (never plaintext), single-use, ~10-min TTL, max 5 verify attempts then invalidated; a new request supersedes the prior code. Rate-limited per email. Mirrors the `oauth_states` single-use/TTL discipline and the login 5-strike lockout.
- **Confirmed TOTP before activation:** no account is created until the user proves a working `totp_code` against the server-held pending secret. Local accounts keep mandatory TOTP (v0.1 invariant). Set `last_totp_step` to the confirmed step at creation so the confirmation code can't be immediately replayed at first login.
- **Config-gated optional feature:** empty `SMTP_HOST` → `GET /api/auth/signup/enabled` is false, the endpoints refuse the flow, and the sign-up button is hidden — same pattern as Google OAuth / OpenCode / VAPID. All tests run against a MOCKED mailer (no real SMTP).
- **One email → one account:** the first successful registration (local OR Google) claims the email; the other door reports "already has an account" — no duplicate users, no takeover (spec §6).
- **Every signup step audited** (`signup_requested` with an `allowlisted` detail, `signup_verify_failed`, `signup_completed`) into the append-only AuditLog (Plan 9 DB trigger guards it). The HTTP response stays generic even though the audit row records the truth.
- All prior invariants bind: DB-backed `pdm_session` (sha256 token hash, httpOnly/SameSite=strict/secure-when-not-dev), argon2id, `pyotp` (`verify_totp`/`totp_step_for`/`totp_provisioning_uri`/`new_totp_secret` in `app/core/security.py`), `issue_session(db, user, now=)`/`MAX_FAILED_ATTEMPTS=5`/`LOCK_MINUTES=15` (`app/services/auth.py`), `ApprovedEmail`/`normalize_email`/`find_active` (`app/models/approved_email.py`), enum-drop-in-downgrade (no new PG enum here), ORM owns indexes, conventional commits, full gates every commit (`uv run pytest -q` + `ruff check .` + `mypy app`; frontend `npm run test -- --run` + `npx tsc -b` + `npm run lint`), code-only redeploy from repo ROOT. **RISKY registration tasks (T2, T3) get a Codex review.**

---

### Task 1: Mailer seam + SMTP config + verification/signup models + migration

**Files:**
- Create: `backend/app/mail/__init__.py`, `backend/app/mail/mailer.py`
- Create: `backend/app/models/signup.py` (both models)
- Modify: `backend/app/core/config.py` (SMTP settings)
- Create: `backend/migrations/versions/<rev>_signup_tables.py`
- Test: `backend/tests/test_mailer.py`, `backend/tests/test_signup_models.py`

**Interfaces — Produces:**
- `app/core/config.py`: add `smtp_host: str = ""`, `smtp_port: int = 587`, `smtp_username: str = ""`, `smtp_password: str = ""`, `smtp_from: str = ""`, `smtp_starttls: bool = True` (bare defaults = disabled, matching `google_oauth_client_id`/`opencode_api_key`/`vapid_private_key` above). Document each with a comment like the Google block.
- `app/mail/mailer.py`: `class Mailer(Protocol): async def send(self, *, to: str, subject: str, text: str) -> None; def enabled(self) -> bool`. `class SMTPMailer` implementing it — builds an `email.message.EmailMessage` (From=`settings.smtp_from`, To, Subject, plain body) and sends via stdlib `smtplib.SMTP` (STARTTLS when `smtp_starttls`), running the blocking connect/login/send inside `await asyncio.to_thread(...)`. `class DisabledMailer` whose `enabled()` is False and whose `send()` raises/no-ops. `def get_mailer() -> Mailer` returns `SMTPMailer()` when `settings.smtp_host` is non-empty else `DisabledMailer()`. `signup_enabled() -> bool` convenience = `get_mailer().enabled()`.
- `app/models/signup.py`:
  - `EmailVerificationCode(Base)`: `id`, `email: str` (indexed, normalized), `code_hash: str` (sha256 hex), `created_at`, `expires_at`, `attempts: int` (default 0), `consumed_at: datetime | None`. `@property active` = `consumed_at is None and expires_at > now and attempts < MAX`. Helper module consts `CODE_TTL_MINUTES = 10`, `MAX_CODE_ATTEMPTS = 5`, `CODE_ALPHABET` (unambiguous), `def generate_code() -> str` (8 chars via `secrets.choice`), `def hash_code(code: str) -> str` (sha256 hex of the uppercased/normalized code).
  - `SignupSession(Base)`: `id`, `token_hash: str` (unique, sha256 of a random 32-byte token — same scheme as `AuthSession`), `email: str`, `pending_totp_secret: str`, `created_at`, `expires_at`, `consumed_at: datetime | None`. `SIGNUP_SESSION_TTL_MINUTES = 15`.
- Migration: create both tables (+ indexes on `email`, unique on `token_hash`); downgrade drops both. No PG enum.

**Steps (abbrev):** write failing model + mailer tests → implement → migration → roundtrip.

**Tests:** `get_mailer()` returns DisabledMailer when `smtp_host=""` (monkeypatch settings), SMTPMailer when set; `SMTPMailer.send` builds the right `EmailMessage` and calls `smtplib` (mock `smtplib.SMTP` / patch `asyncio.to_thread`) — assert To/From/Subject/body, STARTTLS toggled by config, no real network. `generate_code` length/alphabet; `hash_code` stable + case-normalized; `EmailVerificationCode.active` transitions (fresh→active, consumed→inactive, expired→inactive, attempts>=MAX→inactive); model roundtrip + unique token_hash; migration upgrade/downgrade roundtrip drops the tables.

### Task 2: `/signup/request` + `/signup/verify` + `/signup/enabled` + wiring (RISKY — Codex)

**Files:**
- Create: `backend/app/api/signup.py`
- Modify: `backend/app/main.py` (import + `include_router`)
- Test: `backend/tests/test_signup_request_verify.py`

**Interfaces:**
- Consumes: `get_mailer`/`signup_enabled` (T1), `EmailVerificationCode`/`generate_code`/`hash_code`/`CODE_TTL_MINUTES`/`MAX_CODE_ATTEMPTS`/`SignupSession` (T1), `ApprovedEmail`/`normalize_email`/`find_active` (`app/models/approved_email.py`), `new_totp_secret`/`totp_provisioning_uri` (`app/core/security.py`), `User` (to detect already-registered), `AuditLog`.
- Produces: `router = APIRouter(prefix="/api")` with three routes; wired in `main.py` after `allowlist_router`.
  - `GET /api/auth/signup/enabled` → `{enabled: bool}` (`signup_enabled()`).
  - `POST /api/auth/signup/request {email: str}` → `SignupRequestOut{message: str}` — ALWAYS a generic 200 (`"אם הכתובת מאושרת, שלחנו אליה קוד אימות"`). Internally: normalize email; `eligible = signup_enabled() and (active allowlist entry exists via find_active) and (no User exists for this email)`; if eligible → invalidate any prior unconsumed code for the email, generate a code, insert `EmailVerificationCode(code_hash, expires_at=now+CODE_TTL)`, `await mailer.send(to=email, subject="קוד אימות — אחזקה חזויה", text=<hebrew body with the code>)`; audit `signup_requested {email, allowlisted: eligible}`. Rate-limit: if an unconsumed non-expired code was created within the last N seconds (e.g. 60s) OR more than K codes in the last hour for this email → still return the generic 200 but skip sending (audit `signup_rate_limited`). If `signup_enabled()` is False → generic 200 too (never reveal disabled-ness differently — but `/enabled` already tells the frontend to hide the button).
  - `POST /api/auth/signup/verify {email: str, code: str}` → `SignupVerifyOut{signup_token: str, totp_provisioning_uri: str, totp_secret: str}` on success; a generic `400 {"detail": "invalid_code"}` on any failure (bad/expired/consumed/too-many-attempts/unknown-email). Internally under a row lock: find the latest active `EmailVerificationCode` for the email; increment `attempts`; compare `hash_code(code)` in constant-ish time; on mismatch/inactive → 400 (and if attempts now >= MAX, mark consumed); on match → set `consumed_at`, generate `pending_totp_secret = new_totp_secret()`, create a `SignupSession(token_hash=hash(raw_token), email, pending_totp_secret, expires_at=now+SIGNUP_SESSION_TTL)`, return the raw `signup_token`, `totp_provisioning_uri(pending_totp_secret, email)`, and `totp_secret`. Audit `signup_verify_failed`/consume.

**Security specifics the Codex review will check:** identical generic responses regardless of allowlist membership / user existence / disabled mailer (no oracle); code compared against the HASH only, never plaintext stored; attempts incremented BEFORE the comparison and persisted even on the failure path (so brute force is bounded) under `SELECT ... FOR UPDATE` on the code row; a revoked allowlist entry yields no code; rate-limit can't be bypassed by rapid requests; the `signup_token` returned is the raw token whose sha256 is stored (never store raw); no email is sent to a non-allowlisted address (no spam/oracle).

**Tests:** allowlisted+enabled email → exactly one code emailed (mock mailer, capture), generic message; non-allowlisted / revoked / already-has-User / mailer-disabled → NO email sent, IDENTICAL generic 200 (assert response bytes equal); verify with the captured code → returns signup_token + provisioning_uri + secret, marks the code consumed; wrong code → 400 invalid_code + attempts incremented; 5 wrong attempts → code invalidated (6th, even with the right code, → 400); expired code → 400; reusing a consumed code → 400; rapid re-request → rate-limited (no 2nd email) but still generic 200; `/enabled` reflects config. Assert the audit rows (`signup_requested` carries `allowlisted` truthfully while the HTTP body stayed generic).

### Task 3: `/signup/complete` + account creation from allowlist + TOTP-confirm + one-account reconciliation (RISKY — Codex)

**Files:**
- Create/extend: `backend/app/api/signup.py` (add the route)
- Modify: `backend/app/api/oauth.py` (reconciliation guard, if needed — see below)
- Test: `backend/tests/test_signup_complete.py`, extend `backend/tests/test_oauth_api.py`

**Interfaces:**
- Consumes: `SignupSession` (T1), `hash` token scheme, `hash_password`/`verify_totp`/`totp_step_for` (`app/core/security.py`), `issue_session` (`app/services/auth.py`), `ApprovedEmail`/`find_active`, `User`/`Role`, `AuditLog`, the session cookie helper (reuse `app/api/oauth.py`'s `_cookie_kwargs`/`issue_session` pattern — factor a shared cookie helper if not already shared; do NOT duplicate cookie flags).
- Produces: `POST /api/auth/signup/complete {signup_token: str, password: str, totp_code: str}` → issues the `pdm_session` cookie (auto-login) and returns `SignupCompleteOut{username: str}` (or 204 + cookie). Internally:
  1. Look up the active `SignupSession` by `token_hash=hash(signup_token)`; invalid/expired/consumed → `400 {"detail":"invalid_signup"}`.
  2. **Re-check the allowlist NOW** (`find_active(db, session.email)`) — the entry could have been revoked mid-flow; if gone → 400 `not_allowlisted`, consume the session.
  3. **Re-check no User exists** for this email (claimed meanwhile) → 409 `already_registered`, consume the session.
  4. Verify `totp_code` against `session.pending_totp_secret` (`verify_totp`); wrong → `400 {"detail":"invalid_totp"}` (do NOT consume the session — let them retry the code within TTL; but bound retries). Validate password strength (min length ≥ 10; reuse any existing policy, else a simple length+non-trivial check → 422 `weak_password`).
  5. Create `User(username=<derived from email local-part, disambiguated — reuse the `_unique_username` helper from `app/api/oauth.py` or factor it shared>, role=entry.role, region=entry.region, auth_provider='local', password_hash=hash_password(password), totp_secret=session.pending_totp_secret, last_totp_step=totp_step_for(secret, totp_code))`. Setting `last_totp_step` blocks immediate replay of the confirmation code at first login.
  6. Consume the signup session; audit `signup_completed {email, user_id, role}`.
  7. Issue the `pdm_session` cookie via `issue_session` (auto-login) — same cookie flags as login/oauth.
- **One-account reconciliation (spec §6):** T2's `request` already treats an email that already has a `User` as ineligible (no code). For the Google side: verify `app/api/oauth.py` `_find_or_provision_user` does NOT create a SECOND account when a self-registered LOCAL user already exists for the email. Trace the account-linking rule (Plan 11): a Google sign-in whose email matches an existing `auth_provider='local'` user must resolve safely — EITHER link `google_sub` onto that local user (preferred: one identity, both methods) OR reject with a clear "sign in with your password" — pick the safe, documented option and add a regression test. Do NOT weaken the Plan 11 takeover guards.

**Tests:** happy path — verify→complete with a good password + correct TOTP → User created with the allowlist's EXACT role+region, `auth_provider='local'`, and can then `login()` with password+that-TOTP (next step); wrong `totp_code` at complete → NO user created, session survives for retry; weak password → 422, no user; allowlist revoked between verify and complete → 400 not_allowlisted, no user; a second signup racing the same email → one wins, the other 409 (true-concurrency test: two `complete` calls via independent AsyncSessions with `asyncio.gather` — mirrors the pdm TOCTOU pattern); role/region taken from allowlist NOT from any request field; **reconciliation:** self-register local `x@e.com` then Google-sign-in `x@e.com` → single account (assert no duplicate `User` row), and the reverse order; the confirmation TOTP code cannot be replayed at the immediate first `login` (last_totp_step guard).

### Task 4: Frontend — self-service sign-up flow + login-page button

**Files:**
- Create: `frontend/src/signup/SignupPage.tsx` (or a modal flow), `frontend/src/signup/steps` as needed
- Modify: `frontend/src/auth/LoginPage.tsx` (the "הרשמה" button, config-gated)
- Modify: `frontend/src/api/types.ts` (signup response types)
- Test: `frontend/src/signup/SignupPage.test.tsx`, extend `frontend/src/auth/LoginPage.test.tsx`

**Interfaces:**
- `api/types.ts`: `SignupEnabled{enabled: boolean}`, `SignupVerifyOut{signup_token: string; totp_provisioning_uri: string; totp_secret: string}`, `SignupCompleteOut{username: string}`.
- `LoginPage.tsx`: below the Google button, a **"הרשמה"** button shown only when `GET /api/auth/signup/enabled` → `{enabled:true}` (same enabled-gate fetch pattern the Google button uses). Click → route to `/signup` (or open the flow).
- `SignupPage.tsx` (`/signup` route in `App.tsx`, or an inline flow) — three steps, Hebrew/RTL:
  1. **Email step:** email input → `POST /api/auth/signup/request` → always advance to the code step showing the generic "אם הכתובת מאושרת, שלחנו קוד…" message (never reveals allowlist membership).
  2. **Code step:** code input → `POST /api/auth/signup/verify` → on 200 advance with the returned `totp_provisioning_uri` + `totp_secret`; on 400 show "קוד שגוי או שפג תוקפו" + allow retry / re-request.
  3. **Set-credentials step:** password + confirm (strength hint) and a TOTP enrollment panel — render `totp_provisioning_uri` as a **QR** (add a tiny self-contained QR component/util, or show the `totp_secret` for manual entry with a copy button) + a 6-digit confirm field → `POST /api/auth/signup/complete` → on success the session cookie is set; navigate to the app root (the existing auth bootstrap picks up `/api/me`). On 400/409/422 show the mapped Hebrew error.
- Config-gated: if `/signup/enabled` is false the button never shows and `/signup` (if hit directly) shows a "לא זמין" notice.

**Tests (vitest, mock apiFetch):** button hidden when disabled, shown when enabled; email step always advances (generic); code step: verify success advances to credentials; verify 400 shows the Hebrew error; credentials step posts password+totp_code and on success navigates to `/`; weak-password/invalid-totp errors render; QR/secret renders from the provisioning URI. Local login + Google button still work (regression). Follow the repo test skeleton (hoisted `apiFetchMock`, `MemoryRouter`).

### Task 5: Docs + smoke + redeploy

**Files:**
- Modify: `SECURITY.md` (§3 self-service registration subsection), `deploy/README.md` ("Self-service sign-up (optional)"), `deploy/.env.example` (SMTP vars)
- Test: full backend + frontend suites green

**Behavior:** Backend `uv run pytest -q` + `ruff` + `mypy` green; frontend `npm run test -- --run` + `npx tsc -b` + `npm run lint` + `npm run build` (signup chunk emits). Document in SECURITY.md §3: self-service local registration — allowlist-as-authorization, emailed-code ownership proof, confirmed self-enrolled TOTP, generic enumeration-safe messaging, single-use rate-limited codes, one-email-one-account. `deploy/README.md`: the SMTP setup (Gmail/Workspace app password OR the bank's relay, the `SMTP_FROM` address, SPF/DKIM note), and that the redeploy runs a DB migration (`alembic upgrade head` — the signup tables). `deploy/.env.example`: the six `SMTP_*` vars (blank = feature off). Local smoke against the mocked mailer (the suite IS the smoke). **Code-only redeploy from repo ROOT** to the VPS (ship HEAD, build frontend, rebuild+recreate backend, **`alembic upgrade head` for the signup tables this time**). Live verification: `GET /api/auth/signup/enabled` reflects config; if SMTP is configured, a real allowlisted end-to-end sign-up; else document that live sign-up is pending the owner's SMTP config; local password+TOTP login + Google-dormant state + situation view all still work (regression). **Each production redeploy needs a fresh explicit owner approval.** FULL GATES on every fix commit. Fable whole-plan final review BEFORE the redeploy.

---

## Self-Review

1. **Spec coverage:** flow email→code→set-password+confirm-TOTP→account ✔ (T2/T3/T4); SMTP mailer seam config-gated + mocked ✔ (T1); verification codes hashed/single-use/TTL/attempt-limited/rate-limited ✔ (T1/T2); enumeration-generic messaging ✔ (T2 Global); role/region from allowlist never self-selected ✔ (T3); confirmed TOTP before activation + last_totp_step replay guard ✔ (T3); one-email-one-account reconciliation with Google ✔ (T3); audit every step ✔ (T2/T3); config-gated button + 3-step UI ✔ (T4); docs + SMTP setup + migration redeploy ✔ (T5); RISKY→Codex on T2/T3 ✔.
2. **Placeholder scan:** exact endpoint paths, table columns, security helper names (`hash_password`/`verify_totp`/`totp_step_for`/`totp_provisioning_uri`/`new_totp_secret`/`issue_session`/`find_active`/`normalize_email`), consts (CODE_TTL_MINUTES/MAX_CODE_ATTEMPTS/SIGNUP_SESSION_TTL_MINUTES), and the generic Hebrew strings are named. No TBD.
3. **Type consistency:** `signup_token`(raw)→`token_hash`(stored) scheme matches `AuthSession`; `EmailVerificationCode`/`SignupSession` fields consistent T1→T2→T3; `SignupVerifyOut{signup_token,totp_provisioning_uri,totp_secret}` produced by T2, consumed by T3 (`signup_token`) and T4 (all three); role/region flow from `ApprovedEmail` (T3) not the request; the reconciliation touches `app/api/oauth.py`'s existing `_find_or_provision_user` without weakening its Plan 11 guards.
