# Operate and verify the hosted VoxFlow demo

The hosted build runs the FastAPI application and uses Sarvam for speech recognition. It does not run a local speech model. Use a separate test account and sample speech you are comfortable sending to the transcription provider.

## Provision the service

1. Create a Render PostgreSQL database. Create a Python web service from the repository on the same account and in the same region. Choose the database and web service plans deliberately; verify their limits before a review.
2. Build with `pip install -r requirements-online.txt` and start with `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`. Leave the web service root at the repository root.
3. Set the health-check path to `/healthz`. Set `VOXFLOW_PROVIDER=sarvam`, `VOXFLOW_PUBLIC=true`, and `PRELOAD_MODELS=false`. Set `WS_MAX_SESSION_SEC=300` to match the example blueprint. Use the Python version configured in [render.yaml](../render.yaml).
4. In Render, set `DATABASE_URL` to the database's internal URL and `SARVAM_API_KEY` to your own key. Keep both out of source control and screenshots. To keep signup invite-only, set `VOXFLOW_INVITE_CODE` and leave `VOXFLOW_OPEN_SIGNUP` off. Open signup lets strangers use the provider quota; only enable it deliberately.

## Smoke-test after a deploy

1. Open the HTTPS service URL. Confirm `/healthz` returns HTTP 200 and `{"status":"ok"}`. This is a liveness check; it does **not** prove the microphone, Sarvam or transcript storage works.
2. Sign in with a test account. Start recording, grant microphone access and say a sentence that mixes two languages. Confirm both interim and final text. Stop the recording before testing storage.
3. Save the result. Reload the page, reopen the item in History, edit it, check the edit history, then delete the test entry. This exercises the cloud database, rather than just the upload or recognition path.
4. Record the deployed commit, test time, browser, language mode and pass/fail for each step. If the host has sleeping instances or temporary databases, recheck before sharing the demo.

## If something fails

- **Page unavailable:** inspect the deployment and application logs and confirm the start command binds to Render's `PORT`.
- **Page loads but no input:** check HTTPS, site microphone permissions and the selected input. Test in a fresh recording session.
- **Audio input works but no text:** check the application’s provider error and associated Render logs for invalid credentials, provider errors or quota issues. Never paste the key into a bug report.
- **Text appears but History fails:** check the database URL and database availability, and verify an edit survives a page reload.
- **A new deployment regresses:** redeploy the last working commit and repeat the checks. A code rollback does not undo database changes.
