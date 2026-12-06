> **VoxFlow 3.1.1:** Read [FINAL_START_HERE.md](FINAL_START_HERE.md) first. Latest test results: [FINAL_VALIDATION.txt](FINAL_VALIDATION.txt).

# VoxFlow 3.1 — Authentication edition

## Local Windows run
1. Extract this ZIP, open the **inner `voxflow` folder** in VS Code, and stop the old server.
2. In PowerShell, run `.\START_ONLINE.bat`. Enter your working Sarvam API key when requested. Offline users can instead use `.\START_VOXFLOW.bat`.
3. Open http://127.0.0.1:8000 and choose Create an account. Use an email and a password of at least 12 characters. Local direct loopback access allows signup without an invite, unless VOXFLOW_INVITE_CODE is set. Keep your password safe.
4. The app opens your personal workspace. Sign out from the sidebar.

## Existing deployment / Render
Upload the updated source to your existing GitHub repository, preserving the project's folder structure. Keep your existing working Sarvam key, provider configuration and DATABASE_URL. In Render, use a Python web service with build command `pip install -r requirements-online.txt` and start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (one worker). Keep these environment variables:
- `VOXFLOW_PROVIDER=sarvam`
- `SARVAM_API_KEY` = your valid private key
- `DATABASE_URL` = your persistent PostgreSQL connection URL
- `PRELOAD_MODELS=false`
- `VOXFLOW_PUBLIC=true`
- `VOXFLOW_INVITE_CODE` = a long, random private invitation code you choose (at least 24 random characters recommended).

The invite is separate from the Sarvam key. Share only the website URL and invite privately. Everyone creates their own account/password. With open signup off, removing the invite environment variable disables new public registration; existing accounts can still log in. To explicitly allow invite-free public registration, set `VOXFLOW_OPEN_SIGNUP=true`. This overrides any invite code without disabling login. Unset the flag to restore invite-only signup (or close registration if no invite is configured). Open registration lets anyone consume your speech API credits. Rotate it to prevent old invitations from being reused. Never commit secrets or databases. Deploy, then test sign-in, recording, translation, logout, and a second account's empty history. HTTPS is required on public hosting.

## Existing transcription data
Upgrade is additive; old recordings and vocabulary are retained in the database but hidden from new accounts to prevent data leakage. If this is your old single-user database, back it up, create your account, stop the server, then run ` .\.venv-online\Scripts\python.exe scripts\claim_legacy.py` (remove the leading space if desired) from the project directory using the same DATABASE_URL as the server. For offline, use `.\.venv\Scripts\python.exe scripts\claim_legacy.py`. The script explicitly assigns unowned records to your chosen existing account and copies old vocabulary. Do not do this with a shared database unless ownership has been verified. For a deployed database, run the script only through an authorized operator shell with the correct database environment. New recordings are always assigned to the signed-in account.

## Security design and limitations
PBKDF2-HMAC-SHA256 (600,000 iterations), random salts, opaque 256-bit session tokens stored as SHA-256 hashes, 7-day expiry, HttpOnly/SameSite cookies and Secure cookies for public HTTPS. Logout revokes the DB session. HTTP API and WebSocket access require a valid account; ownership filters protect transcripts, versions, vocabulary and stats. Browser cross-origin mutations are rejected; recordings have an active-session cap and timeout. Login and translation throttles are process-local, reset on restart, and intended for a single worker. They are not a billing quota or a substitute for provider spending caps. Account emails are identifiers, not verified email addresses. No email verification, password-reset mail, MFA, admin console, or independently audited security is included. Use invitation-only registration, HTTPS, strong private credentials and provider spending limits for demos. Online audio/text still goes to Sarvam. 

## Tests
Run `python -m pytest tests/test_accounts.py tests/test_migration.py` using the project environment and installed development requirements. Test report is in AUTH_VALIDATION.txt. Existing live speech/translation integrations remain unchanged apart from the authenticated WebSocket wrapper and user-scoped telemetry/vocabulary.
