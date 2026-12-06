> **VoxFlow 3.1.1:** Read [FINAL_START_HERE.md](FINAL_START_HERE.md) first. Latest test results: [FINAL_VALIDATION.txt](FINAL_VALIDATION.txt).

# VoxFlow 3.1 — Start here

See [AUTHENTICATION.md](AUTHENTICATION.md) for sign-in, account creation and deployment settings.

# VoxFlow 3.0 — start here

## Recommended: online Indic speech and translation (optional cloud service)

This build adds a provider adapter for Sarvam Saaras v4 realtime streaming and Sarvam Translate v1. It uses a persistent WebSocket, actual provider partial/final events, and translates finalized utterances asynchronously during a recording. It does not download local model weights. It requires a Sarvam API subscription key, an enabled account/available credits, and internet. Usage may incur charges. Audio and text are sent to Sarvam only when you deliberately select online mode. The key is entered in the terminal without echo and held in the server process, not exposed to the frontend or saved to disk by this launcher.

1. Extract the ZIP. Open the inner `voxflow` folder (containing `START_ONLINE.bat`). Stop any old server on port 8000.
2. Obtain an API key from https://dashboard.sarvam.ai/ . Check provider terms and pricing before use.
3. Double-click `START_ONLINE.bat`, or in a PowerShell terminal opened in that folder run ` .\START_ONLINE.bat ` (without surrounding spaces). First launch installs the lightweight online dependencies, not model weights.
4. Paste the key at the hidden prompt and press Enter. Browser opens at http://127.0.0.1:8000.
5. In Live Workspace, select Auto-detect (or Telugu manually), enable Translate, choose English as target, and speak. Allow microphone access. Try “నా పేరు ఆర్య.” and confirm actual speech and translation before using it for a demo.

The online registry exposes the existing 13 languages; actual quality must be checked with your own audio. The provider's documented support is broader, but the app does not expose unsupported/unvalidated additional language entries. Configured status means an API key is present; credentials are checked on the first service request, not beforehand. Translation is per finalized phrase/utterance, not word-for-word while an unfinished phrase is being spoken. Model latency depends on the network and provider.

Provider documentation:
- https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming
- https://docs.sarvam.ai/api-reference/text/translate-text

## Offline / self-hosted option

Use `START_VOXFLOW.bat` for the original local Faster-Whisper Small pipeline. For the assignment's self-hosted preference, retain this mode. `ENABLE_TRANSLATION.bat` installs the NLLB translation model; restart the local server afterwards. The converter now resolves its executable relative to the active virtual environment, rather than requiring PowerShell activation. This addresses a specific failure mode; actual conversion on Windows is not verified. NLLB model licensing and provider terms should be reviewed before commercial deployment. Offline recognition can still misrecognize Indian languages and performance depends on your hardware. No claim of improved real model accuracy is made.

## Validation checklist

- Test English, Telugu, Hindi, Tamil, Kannada and Malayalam with auto and manual selection.
- Use a clear native speaker recording for each language, verify the actual script and meaning, then test mixed English/Indic speech.
- Verify partial text arrives before pressing Stop; translation should appear after utterance finalization.
- Test silence, pause/resume, stop, disconnect and invalid credentials. Save a real session, reopen History, edit, export TXT/PDF, and verify the native script.
- Record actual first-partial latency and translation latency, not the browser/server network RTT alone.

## Status of this delivery

See `VALIDATION_REPORT.txt`. This is an incremental repair and optional provider integration, not a verified production-ready rebuild. No API credentials or model weights are included. The existing dashboard/history/database/export code is retained. UI changes are targeted visual refinements and status fixes, not a complete redesign. The online integration was tested with mocked provider events; no actual remote recognition, real microphone session, Windows launch, regional-language accuracy or measured model latency was verified in the build environment.
