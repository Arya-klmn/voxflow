# Verify before releasing VoxFlow

The **Verify VoxFlow** workflow runs on pull requests and pushes to `main`.
The application job uses SQLite and includes simulated streaming and the bundled
Silero voice-activity model. It does not download Whisper or NLLB weights.
The separate online-build job installs only `requirements-online.txt` and starts
the Uvicorn app against a disposable PostgreSQL 16 service. It exercises
registration, login, transcript CRUD and multilingual text storage over HTTP,
without contacting Sarvam or using repository secrets. The workflow does not deploy.

To reproduce the application job with Python 3.11:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-online.txt -r requirements-dev.txt
python -m pytest -q -m 'not real_models'
```

For the online smoke check, use a **fresh online-only virtual environment** and a
**disposable local PostgreSQL database**. Install `requirements-online.txt`, export
the database URL as `DATABASE_URL`, and set `VOXFLOW_PROVIDER=sarvam`,
`PRELOAD_MODELS=false` and `SARVAM_API_KEY=local-smoke-placeholder-not-a-key`.
Leave cloud/public-mode and invite flags unset for the local HTTP check. Run
`python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --workers 1`, then
`python scripts/smoke_online.py` in another terminal. The script creates a test
account, so never connect this local server to production data.

## Release gate and rollback

1. Confirm the intended commit and the currently live commit in Render's
   **Deploys** view. Record both SHAs and the time before making changes. If
   production watches `main`, keep deployment-bound merges on hold unless
   auto-deploy is off or the production rollout has been approved.
2. Verify the combined candidate in an isolated staging service with a separate
   database and appropriate credentials. Browser and provider checks are manual:
   microphone access, live interim and final output in relevant language modes,
   translation if enabled, and saving/reopening/editing a test transcript.
3. After production approval, deploy the tested commit and repeat a targeted
   browser check against production with a dedicated test account and sample
   audio. Treat `/healthz` as liveness only, not evidence of Sarvam or storage
   availability. Never copy credential values into a report or issue.
4. If the candidate regresses, select the recorded last known-good deploy in
   Render and use its rollback action. If it is not available for rollback,
   redeploy the verified known-good commit using Render's manual deploy options.
   Repeat browser and storage checks. Review auto-deploy settings after rollback
   before resuming changes. Rolling back code does not undo a schema or data
   change; handle database recovery separately with explicit approval.

See Render's [rollback documentation](https://render.com/docs/rollbacks) for
current plan limits and behavior.
