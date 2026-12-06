# VoxFlow 3.1.1 — Sarvam and Account Security Edition

Restores the earlier Sarvam-enabled VoxFlow 3.1, not the experimental 3.2 regional-model build.

## Windows
1. Extract the ZIP and open the inner voxflow directory in VS Code.
2. Stop any previous server (Ctrl+C in its terminal).
3. Run `.\START_ONLINE.bat` in PowerShell. No local speech model download is required.
4. Paste your own Sarvam API key at the hidden prompt. It stays in the server process environment for this run. Never commit it or share it.
5. Open http://127.0.0.1:8000 and register or sign in.

If the launcher fails, use these commands individually from the inner voxflow folder:

```powershell
python -m venv .venv-online
.\.venv-online\Scripts\python.exe -m pip install -r requirements-online.txt
.\.venv-online\Scripts\python.exe scripts\start_online.py
```

To retain previous authenticated accounts and recordings, stop the old server, back up its transcriptions.db, and copy that file into the new inner folder before starting the new server. Do not copy virtual environments. See AUTHENTICATION.md for claiming older unowned records.

## Account security
Salted PBKDF2-HMAC-SHA256 (600,000 iterations), minimum 12-character passwords, hashed opaque session tokens, HttpOnly/SameSite cookies and Secure cookies outside local HTTP. New sessions expire after 24 hours; existing sessions retain their original expiry. Settings includes password change and all-device sign-out. Password changes revoke existing sessions. Per-account recording restrictions, same-origin checks, authenticated WebSockets, request throttling and periodic session validity checks are included. Use HTTPS, private invitation codes and one worker for public deployment. Rate limits are process-local and not a hard spending cap. No MFA, email verification, password recovery or independent penetration test is included.

## Render
Use render.yaml or configure a Python web service manually. Build: `pip install -r requirements-online.txt`. Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`. Health check: `/healthz`. Configure `VOXFLOW_PROVIDER=sarvam`, `VOXFLOW_PUBLIC=true`, `PRELOAD_MODELS=false`, `SARVAM_API_KEY` (your private key), `VOXFLOW_INVITE_CODE` (long random private code), `DATABASE_URL` (private PostgreSQL connection), `WS_MAX_SESSION_SEC=300`. Public registration is disabled without an invitation code. Monitor Sarvam credits. Audio and translation text are sent to Sarvam. Never commit secrets.

## Live acceptance test
Register two accounts and verify isolation. Record Telugu, Hindi, English, Tamil, Kannada and Malayalam; check partials during speaking and final text after a pause. Select a target language before recording and verify translation after each finalized phrase. Save, edit and delete a recording. Test Settings > Account security > password change and all-device logout. Repeat on a deployed HTTPS URL.

Sarvam Saaras v4 realtime streaming and Sarvam Translate are retained. Actual API authentication, live microphone recognition, translation quality, latency, Windows execution and cloud deployment were not verified here. Optional local Faster-Whisper mode is retained but unverified for regional accuracy. Sarvam is a hosted API, not a self-deployed open-source service. See FINAL_VALIDATION.txt.
