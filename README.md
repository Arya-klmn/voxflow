# VoxFlow 3.1.1

A browser app for live multilingual speech transcription and translation, built for the Procucev AI Tech hiring assignment.

## What it does

- Streams microphone audio over WebSockets and displays interim and final text. Try mixed Hindi and English in one sentence.
- Stores transcripts in a relational database (SQLite for local development, PostgreSQL for cloud deployment). Signed-in users can create, view, edit and delete their own transcripts.
- Offers translation, history search and PDF export. See [authentication and deployment notes](AUTHENTICATION.md) for the account model and its limits.

## Run it

On Windows with Python 3.11 or 3.12, double-click `START_ONLINE.bat`, enter your own Sarvam API key when prompted, and open [localhost:8000](http://127.0.0.1:8000). Use the local URL only on the computer running the app.

For other platforms and environment settings, see [the startup guide](FINAL_START_HERE.md). Keep the key, database URL, and invitation code out of Git. In Sarvam mode, microphone audio is sent to Sarvam for processing; the API key stays on the server.

## Assignment scope and deployment

- **Hosted mode:** Sarvam Saaras v4 via its [Realtime Streaming API](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming). This is not self-hosted.
- **Self-hosted option:** Faster-Whisper via the [local engine guide](LOCAL_ENGINE.md). Mixed-language accuracy and latency have not been validated on the target machine.
- **Cloud:** A [Render blueprint](render.yaml) configures the hosted mode. Set the private environment variables in Render and use PostgreSQL and HTTPS. To allow signup without an invite on a public deployment, explicitly set `VOXFLOW_OPEN_SIGNUP=true`. Leave it off for invitation-only signup. Open signup can consume your Sarvam credits.

Follow the [Render demo runbook](docs/render-demo.md) to verify speech, persistence and history before sharing the deployment.

See [validation results](FINAL_VALIDATION.txt) for automated checks and their limits. Those checks do not establish live Sarvam connectivity, accuracy, latency, a production security audit, or successful cloud deployment.

For a demo, say “कल सुबह client meeting है, please report भेज देना.” Watch for interim text while speaking, then save, reopen, edit and delete the transcript from History.
