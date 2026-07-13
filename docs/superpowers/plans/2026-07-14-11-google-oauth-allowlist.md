# PdM v0.2 — Plan 11: Google OAuth + Approved-Email Allowlist Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add "התחבר עם Google" sign-in gated by a national-manager-managed approved-email allowlist (spec Track B), coexisting with the existing username+password+TOTP login.

**Architecture:** Google OIDC (auth-code + PKCE, state+nonce, `email_verified` required) behind an auth-provider seam. On callback the verified email is checked against an `approved_emails` allowlist; an allowlisted email finds-or-JIT-provisions its user with the allowlist entry's role+region and gets the SAME DB-backed `pdm_session` cookie the current login issues. Google SSO is trusted as the second factor — OAuth users use no app TOTP; local password accounts keep mandatory TOTP unchanged.

**Tech Stack:** + `authlib` (or `httpx` + manual OIDC — implementer's call, prefer a maintained OIDC lib with PKCE); backend FastAPI; React login screen + a national-only admin screen. No new frontend deps expected.

## Global Constraints

- Spec: docs/superpowers/specs/2026-07-14-v0.2-operator-journey-and-oauth-design.md (Track B binds).
- **Google SSO satisfies 2FA:** an allowlisted, `email_verified` Google identity is sufficient — OAuth users have NO app TOTP. Local (`auth_provider='local'`) accounts keep mandatory TOTP; do NOT weaken that path.
- **Allowlist is authorization, Google is authentication:** the JIT-provisioned user gets EXACTLY the allowlist entry's role+region — never infer privilege from the Google profile. Email compared case-insensitively (store lowercased).
- **Same session everywhere:** OAuth success issues the existing `pdm_session` cookie via the existing session service (same sha256 token hash, httpOnly/SameSite=strict, secure when ENV≠dev, DB-backed, revocation + purge). No parallel session mechanism.
- **OIDC security (non-negotiable):** Authorization-Code + PKCE; `state` (CSRF) and `nonce` (replay) generated per-attempt and validated; ID-token signature verified against Google's JWKS; `iss`/`aud`/`exp` validated; `email_verified` required; redirect URI is the exact tailnet HTTPS origin; only HTTPS redirects.
- **Every allowlist change + every OAuth login/reject → append-only AuditLog** (the DB trigger from Plan 9 guards it).
- **RBAC:** allowlist admin is national-manager-only (`require_roles(NATIONAL_MANAGER)`, others 403). Region-scoped entries carry a region; national/executive entries don't.
- **Config-gated live:** the flow needs a Google OAuth client whose redirect URI = the tailnet origin; provided via `.env` (`GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`). Empty client id → the "Sign in with Google" button is hidden and the endpoints 404/disabled (same optional-feature pattern as VAPID/OpenCode). All tests run against a MOCKED OIDC endpoint (respx) — no live Google needed for the suite; live enablement is a documented one-time Google-Cloud-Console setup by the owner.
- All prior v0.1 constraints bind (frozen enums/scoring untouched, identical-404 scope guards, conventional commits, enum-drop-in-downgrade, ORM owns indexes, measured evidence, full gates every commit, code-only redeploy from repo ROOT). RISKY auth tasks (T2/T3/T4) get a Codex review.

---

### Task 1: approved_emails model + users auth migration

`backend/app/models/approved_email.py`: `ApprovedEmail(id, email str unique lowercased, role Role, region Region|null, added_by FK(users), added_at, revoked_at|null)`; active = `revoked_at IS NULL`; unique index on email. `backend/app/models/user.py`: add `auth_provider str default 'local'`, `google_sub str|null unique`, and make `password_hash`/`totp_secret` NULLABLE. Migration: create approved_emails; alter users (add columns, drop NOT NULL on password_hash/totp_secret); downgrade reverses (drop columns, restore NOT NULL only if safe — document; no new PG enum here since Role/Region already exist). Roundtrip-verify. Seeder: none required (owner adds emails via the admin screen), but add a config hook `OAUTH_SEED_EMAILS` (optional CSV of `email:role[:region]`) that seed_if-empty-style provisions initial allowlist entries for the demo. Tests: model roundtrip + unique(email) + case-insensitive lookup helper; users with null password_hash/totp_secret persist; existing local users unaffected; migration roundtrip.

### Task 2: Auth-provider seam + Google OIDC provider (RISKY — Codex)

`backend/app/auth/provider.py`: `OIDCProvider(Protocol)` — `authorization_url(state, nonce, code_challenge) -> str`, `async exchange_code(code, code_verifier) -> IDClaims` (returns validated `{sub, email, email_verified, ...}` after signature/iss/aud/exp/nonce checks). `backend/app/auth/google.py`: `GoogleOIDCProvider` implementing it against Google's discovery doc + JWKS (cache JWKS). Settings: `google_oauth_client_id/secret/redirect_uri` (empty id → provider disabled). `backend/app/core/config.py` additions. Tests (respx-mocked Google discovery + JWKS + token endpoints, self-signed test key): authorization_url carries state/nonce/PKCE challenge/correct scopes; exchange_code validates a good token → claims; rejects bad signature, wrong aud, expired, mismatched nonce, `email_verified=false`; disabled-when-no-client-id.

### Task 3: OAuth login endpoints + allowlist + JIT provisioning + session (RISKY — Codex)

`backend/app/api/oauth.py`: `GET /api/auth/google/start` → generate+store (server-side, short-TTL) state/nonce/PKCE-verifier, 302 to `authorization_url`. `GET /api/auth/google/callback?code&state` → validate state, `exchange_code`, require `email_verified`; look up `approved_emails` by lowercased email (active) → if none: reject (Hebrew message) + audit `oauth_login_denied`; if found: find user by `google_sub` else by email else JIT-create with the allowlist entry's role+region + `auth_provider='google'` + `google_sub`; issue the existing `pdm_session` cookie via the session service; audit `oauth_login`; redirect to the app root. `GET /api/auth/google/enabled` → `{enabled: bool}` (frontend hides the button when false). No TOTP on this path. Wire router in main.py. Tests: full happy path (mocked provider) → session cookie + user provisioned with exact role/region + audit row; denied non-allowlisted → no session + audit; state mismatch → 400; email_verified=false → denied; existing google user re-login (no dup); revoked allowlist entry → denied; local login path unchanged (regression).

### Task 4: Allowlist admin API (RISKY — Codex)

`backend/app/api/allowlist.py` (national-manager-only, `require_roles(NATIONAL_MANAGER)`, others 403): `GET /api/allowlist` (list active + revoked, newest first), `POST /api/allowlist {email, role, region?}` (validate email format; role∈Role; regional role requires a region, national/executive forbid region → 422; lowercase; 409 if an active entry exists for that email; audit `allowlist_added`), `DELETE /api/allowlist/{id}` (set revoked_at; audit `allowlist_revoked`; optionally revoke active sessions of that email — DECISION: revoke them, document). Tests: national CRUD; non-national 403; validation 422s; dup 409; revoke sets revoked_at + audits + kills that email's sessions; a revoked email then denied at OAuth (integration with Task 3).

### Task 5: Frontend — Google sign-in on the login screen

`frontend/src/auth/LoginPage.tsx`: below the username/password/TOTP form, a "התחבר עם Google" button shown only when `GET /api/auth/google/enabled` is true; click → navigate to `/api/auth/google/start` (full-page redirect). Handle the post-callback landing (the callback sets the cookie + redirects to `/`; the app's existing auth bootstrap picks up the session via `/api/me`). Error/denied landing (e.g. `?auth_error=denied`) shows a Hebrew message ("כתובת המייל אינה מאושרת לגישה"). Tests (vitest, mock fetch): button hidden when disabled, shown+links correctly when enabled; denied-error message renders; local form still works.

### Task 6: Frontend — allowlist admin screen (national-only)

`frontend/src/admin/AllowlistPage.tsx` at `/admin/allowlist` (national-manager-only, like the demo panel gate): table of approved emails (email, role Hebrew label, region, added-by, status active/revoked), an add form (email + role select + conditional region select), a revoke action with confirm. A small national-only header link. Tests: role gating (non-national denied), list rendering, add posts correct body (region required only for regional role), revoke confirm + POST, validation feedback.

### Task 7: Smoke + docs + redeploy

Backend+frontend suites green. Document in SECURITY.md (federated Google SSO as an auth method + the allowlist-is-authorization model + 2FA note) and deploy/README (the one-time Google-Cloud-Console setup: create an OAuth client, redirect URI `https://vps.tailee691f.ts.net/api/auth/google/callback`, set the three env vars). Local smoke of the full flow against the mocked provider. Code-only redeploy from repo ROOT to the VPS (rebuild backend + ship frontend dist + `alembic upgrade head` for the users/approved_emails migration). Live verification: `GET /api/auth/google/enabled` reflects config; the local password+TOTP login still works (regression) on the live VPS; if the owner has configured a Google client, a real sign-in of an allowlisted email; else document that live Google sign-in is pending the owner's Google client. FULL GATES on every fix commit.

---

## Self-Review
1. **Spec coverage (Track B):** OIDC auth-code+PKCE+state+nonce+email_verified ✔ (T2); allowlist→JIT-provision with role+region ✔ (T3/T1); Google SSO satisfies 2FA, local keeps TOTP ✔ (T3 + Global Constraints); national-only admin allowlist management, audited ✔ (T4/T6); auth-provider seam ✔ (T2); approved_emails + users migration ✔ (T1); same session cookie ✔ (T3); config-gated + button-hidden-when-disabled ✔ (Global/T5).
2. **Placeholder scan:** interfaces carry exact endpoint paths, the OIDC validation checklist, and the allowlist validation rules; Hebrew strings named where user-facing.
3. **Type consistency:** ApprovedEmail.role/region reuse the existing Role/Region enums; the session issued is the existing `pdm_session` via the existing session service; auth_provider/google_sub thread from T1's model through T3's provisioning.
