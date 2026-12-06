> **VoxFlow 3.1.1:** Read [FINAL_START_HERE.md](FINAL_START_HERE.md) first. Latest test results: [FINAL_VALIDATION.txt](FINAL_VALIDATION.txt).

> **VoxFlow 3.1 authentication update:** Read [AUTHENTICATION.md](AUTHENTICATION.md) before launching or upgrading. The app now requires an account; public signup requires an invitation. Old data is retained but needs explicit ownership assignment.

> **VoxFlow 3.0:** Begin with [START_HERE.md](START_HERE.md). The original local-mode documentation follows.

# Windows quick start — repaired build

1. Extract the ZIP to a new folder. Do not run the batch files from inside the ZIP.
2. Close the old VoxFlow server (port 8000). If you need your existing history, stop the old server and copy its `transcriptions.db` into this new project folder before starting.
3. Double-click `START_VOXFLOW.bat`. On the first run it creates a virtual environment, installs dependencies, downloads multilingual Whisper Small, initializes the database and attempts to install the NLLB translation model. Internet and several GB of free storage are required. Python 3.11 or 3.12 64-bit is recommended. No PowerShell activation or pasted commands are required.
4. Keep the console open. The browser opens at http://127.0.0.1:8000 when the local server answers. Allow microphone access. Wait for Speech and Translation to report Ready before testing.
5. If translation setup failed, close the server and double-click `ENABLE_TRANSLATION.bat`. It attempts the conversion again. Restart with `START_VOXFLOW.bat`. Translation is not simulated if the model is missing.
6. For Telugu, explicitly select Telugu as the spoken language. Try `నా పేరు ఆర్య.` The Small model may improve recognition but may be slower on CPUs. If recognition is unclear or predominantly in an unrelated script, the application can discard the suspect output and display a warning; this is a heuristic, not a guarantee of accuracy.

`SETUP_VOXFLOW.bat` can be run separately to repair setup. Use the launcher rather than a second copy of the server. The default model of the Windows launcher is Small / CPU INT8; other deployment configuration remains unchanged. The existing README below describes the original architecture and manual setup. Model weights are not included in this ZIP.

## Repair details and verification limits

- Manual source selection is preserved for each utterance, including when settings change mid-recording. Automatic recognition requires confidence and repeated observations before locking, with a high-confidence final-decode exception. Low-confidence audio may be omitted rather than mislabelled.
- Wrong-script and repeated-phrase checks are conservative heuristics. Mixed-language speech can still be imperfect. A short stable fragment can remain even if a later decode is rejected. Previously saved incorrect recordings are not rewritten.
- Recognition context is scoped to its language; audio is bounded by the configured window. Indic vowel marks are retained in agreement comparisons.
- Windows model preparation checks for complete files; translation conversion stages files before installing them. The launcher installs model weights only on the user's machine.
- The Windows batch files, actual microphone, real NLLB output, and real Whisper accuracy/latency have not been tested in this Linux environment. See REPAIR_NOTES.txt for tests and missing dependencies.

---

# VoxFlow — *Your words, understood.*

Real-time multilingual speech transcription and translation. Speak in your browser: words appear while you
talk, each finished sentence is confirmed and translated, and everything is saved, searchable, editable and
exportable.

**Stack:** FastAPI · WebSockets · faster-whisper (CTranslate2) · Silero VAD · NLLB-200 (CTranslate2) ·
SQLAlchemy (SQLite locally, PostgreSQL in production) · vanilla JavaScript ES modules (no build step).
In local mode, inference is self-hosted and no inference API key is required. This document covers that mode only.

---

## 1. Verification status (read this first)

The build environment could reach PyPI and npm but **not** Hugging Face or any other model host, so the
Whisper and NLLB weights could not be downloaded there. Everything that does not need model weights was
tested for real; everything that does is ready to run on your machine (§8).

| Area | Status | Evidence |
|---|---|---|
| App starts; `python -m uvicorn app.main:app` | ✅ | started from a clean extract of the release zip; `/healthz` OK |
| SQLAlchemy models, v1 → v2 → v2.1 database upgrade, no data loss | ✅ | `tests/test_migration.py`, `tests/test_v21_features.py` |
| CRUD, search, filters, sort, pagination, version history, vocabulary, analytics | ✅ | 53 automated tests, real SQLite |
| Silero VAD on real speech vs. silence/noise | ✅ | `tests/test_vad_real_audio.py` |
| Streaming pipeline (VAD, windowing, LocalAgreement, partial/final, translation, metrics, reconnect-safe server) | ✅ with a **fake recogniser** | `tests/test_streaming_pipeline.py` |
| Browser: microphone, AudioWorklet, WebSocket, all 7 pages, live correction, exports, themes, mobile | ✅ with a **fake recogniser and fake translator** | `tests/e2e/run_browser_e2e.py`: 25 checks, 0 console errors, 3 consecutive passing runs |
| PDF export renders Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Gujarati, Punjabi, Odia and Urdu | ✅ | the E2E test exports a PDF and verifies with `pdffonts` that all 10 Noto script fonts are embedded |
| All Python dependencies install on Windows from prebuilt wheels (Python 3.11 / 3.12 / 3.13) | ✅ resolved | `uv pip compile --python-platform x86_64-pc-windows-msvc --only-binary :all:` |
| Whisper accuracy (English, Hindi, Telugu, Tamil, Kannada, Malayalam, mixed) | ⛔ **not run** | dataset and CER measurement ready in `tests/real/` + `tests/audio/` |
| NLLB translation quality (EN→TE, TE→EN, code-mixed) | ⛔ **not run** | `tests/real/test_real_models.py` |
| Proper-noun improvement from vocabulary | ⛔ **not measured** | the real test prints CER with and without hints |
| Real latency with real models | ⛔ **not measured** | `scripts/benchmark.py` + live numbers in the app; no figure is quoted anywhere |
| Running on an actual Windows PC | ⛔ not run | code is Windows-safe (pathlib, no shell-specific steps); commands below |
| Docker image build / Render deploy | ⛔ not run | no Docker daemon in the build environment; not deployed |

"Fake" means a test double in `tests/fakes.py` / `tests/e2e/e2e_server.py`: it is never used by the application.

---

## 2. Features

**Implemented**

* **Live workspace**: record / pause / resume / stop, timer, microphone selection, level meter, waveform,
  status (*Listening, Hearing speech, Processing, Translating, Paused, Reconnecting, Saved, Error*), and a strip
  of latency measured live for the current session.
* **Text appears while you speak**: confirmed words in full colour, still-tentative words in grey with a dotted
  underline, finished sentences as final lines. Sentence boundaries are preserved.
* **Three panels**: original, translation, Roman transliteration (toggle each; side by side on desktop, stacked on mobile).
* **Correct a sentence inline**: hover a sentence, then *Correct*. It is re-romanized and re-translated, and VoxFlow
  offers the new words (e.g. a corrected name) as vocabulary hints for future recordings.
* **Translate page**: text translation between any two supported languages, plus "Romanize source"
  (works even without the translation model), and save to history.
* **History**: search (title, original, translation), language filter, date range, newest/oldest, pagination,
  view (original / side by side / translation / romanized / edit history), edit with "translate again",
  **version history with restore**, copy, TXT export, PDF export (print dialog, fonts embedded), delete with confirmation.
* **Vocabulary**: bulk add, scope a word to one language or all, filter, delete. Words are passed to Whisper as
  `hotwords`; previously confirmed text is passed as context (`initial_prompt`). **No find-and-replace, ever.**
* **Overview** (real data only): totals, recorded time, languages used, recent sessions, recent translations,
  measured performance. **Analytics**: 14-day activity, source/target language distribution, duration stats,
  full latency table (median / p95 / last / sample count).
* **Settings**: default languages, translate / romanize defaults, model (when the server enables several),
  light / dark / system theme, auto-save, echo cancellation, noise suppression.
* **Keyboard**: `Alt+R` record/stop · `Alt+P` pause · `Alt+S` save · `Alt+C` copy · `Alt+N` new · `Alt+1…7` pages ·
  `Ctrl+Enter` translate · `/` search · `Esc` close.
* **Reliability**: automatic WebSocket reconnection (exponential back-off, 15 s of audio buffered while offline),
  microphone permission / unplugged / interrupted handling, friendly error messages (technical details only in logs).

**Not implemented (and why)**

| Feature | Reason |
|---|---|
| Audio storage and playback | Not built: storing voice recordings needs consent, retention rules and storage sizing. Only text is stored. |
| Speaker labels (diarization) | Needs a separate diarization model (e.g. pyannote, which requires PyTorch). Not feasible to do reliably here. |
| Summaries / meeting notes | Needs an LLM; a weak small model would produce misleading summaries. |
| Separate punctuation restoration | Whisper already punctuates; an extra model was not justified without measurements. |
| User accounts / profile | No authentication exists, so a profile area would be fake. Put the app behind an auth proxy before exposing it. |

---

## 3. Windows setup (PowerShell, VS Code terminal)

Requirements: **Python 3.11 or 3.12** (64-bit, from python.org; 3.13 also resolves), Git, Chrome or Edge.
Check: `py -0` should list `-V:3.11` or `-V:3.12`.

```powershell
# 1. get the code
git clone <your-repo-url> voxflow
cd voxflow

# 2. create and 3. activate a virtual environment
py -3.11 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # only if activation is blocked
.\.venv\Scripts\Activate.ps1

# 4. install dependencies (all are prebuilt wheels on Windows)
python -m pip install --upgrade pip
pip install -r requirements.txt

# 5. download a speech model once (into .\models)
python scripts\prepare_models.py --whisper base          # add "small" for better Indic accuracy: --whisper base small

# 6. (optional) translation model: one-time conversion, ~600 MB result
pip install -r requirements-convert.txt                    # installs PyTorch only for the conversion
python scripts\prepare_models.py --translation

# 7. create the database (optional: the server also does this on start)
python scripts\init_db.py

# 8. start the server
python -m uvicorn app.main:app --reload
```

**9. Open <http://localhost:8000>**. `localhost` may use the microphone over plain HTTP; any other address needs HTTPS.
The sidebar shows *Speech · Ready* once the model has loaded (a few seconds), and *Translation · Ready* if step 6 was done.

**Lightweight CPU configuration** (older laptops):

```powershell
python scripts\prepare_models.py --whisper tiny
$env:WHISPER_MODEL = "tiny"; $env:WHISPER_MODELS = "tiny,base"; $env:TRANSLATION_BEAM = "1"
python -m uvicorn app.main:app --reload
```

`WHISPER_MODELS` lists the models users may pick in Settings; each loads once, on first use.

**Tests:**

```powershell
pip install -r requirements-dev.txt
python -m pytest                                            # fast suite, no models needed
$env:RUN_REAL_MODEL_TESTS = "1"; python -m pytest tests\real -s -v   # real Whisper / NLLB (see §8)
python -m playwright install chromium                        # once, for the browser test
python tests\e2e\run_browser_e2e.py                          # screenshots in tests\e2e\shots
```

The browser E2E test verifies embedded PDF fonts with `pdffonts` (poppler). If poppler is not installed, that one check is skipped and reported; everything else still runs.

**macOS / Linux:** same steps with `python3 -m venv .venv && source .venv/bin/activate`, forward slashes, and
`WHISPER_MODEL=tiny python -m uvicorn ...` for environment variables.

---

## 4. Architecture

```
Browser                                              Server (FastAPI, one asyncio loop)
getUserMedia ─▶ AudioWorklet                         /ws/transcribe
  linear resampler → 16 kHz int16                      every binary frame → 32 ms Silero VAD frames (≈0.1 ms each)
  50 ms frames ───────── WebSocket ─────────────▶      pre-roll (300 ms) + hysteresis → utterance segment
  ping every 3 s ◀──── pong (round-trip time)          every 0.6 s of new speech: ONE partial decode at a time
                                                         of the uncommitted window only (≤ 12 s, never the whole recording)
                                                         faster-whisper, word timestamps, hotwords + context prompt
                                                         LocalAgreement-2: words agreed by 2 decodes are committed
   ◀── partial {stable, tentative} ─────────────────    committed audio is trimmed → decode cost stays bounded
                                                       600 ms of silence → final decode of the remainder (queued
   ◀── final {text, language, romanized, timings} ──     ahead of any later partial; stale partials are dropped)
   ◀── translation {text, romanized, latency} ──────   final sentence → NLLB in its own thread (cached, de-duplicated)
                                                       client saves to SQL through the REST API
```

* ASR and translation each run in a dedicated single-thread executor, so the event loop never blocks.
* Each Whisper model is loaded once and shared across sessions; models preload in the background at start-up.
* Only *final* sentences are translated, never partials. Identical sentences hit an LRU cache; concurrent
  identical requests share one inference.

**Latency, honestly.** Perceived latency is set by: the 50 ms audio frame, the network, the partial interval
(`STREAM_PARTIAL_INTERVAL_SEC`, default 0.6 s), Whisper's decode time on your hardware, and the end-of-speech
wait (`VAD_MIN_SILENCE_MS`, default 600 ms) before a sentence becomes final. On a modern CPU with `base` you
should expect first words in under a second or so, but **measure it**. Whisper is not a native streaming model,
so true word-by-word latency in the tens of milliseconds is not achievable with it.

**Measured metrics** (Analytics page, `/api/metrics`, and the live strip):

| Metric | Measured where | Meaning |
|---|---|---|
| WebSocket round trip | browser | ping → pong. Approximates mic-to-server transport (×½ for one way). |
| Audio-frame processing | server | time to run VAD/buffering on one received frame |
| Speech → first words | server | VAD speech onset → first partial sent |
| Partial update interval | server + browser | time between consecutive partial updates |
| Partial / final decode | server | Whisper inference time |
| Pause → final | server | end of speech detected → final sentence sent |
| Translation | server | NLLB time per sentence (cache hits excluded) |
| Speech → final | server | onset → final sentence |

`scripts/benchmark.py` measures the same end-to-end from a WAV file streamed in real time (§8).

**Code map**

```
app/
  main.py              app factory, security headers / CSP, CORS, static files
  config.py            every environment variable (§7)
  database.py          engine, UTC-aware DateTime type
  migrate.py           additive, idempotent schema upgrade (runs at start-up)
  models/              Transcription, TranscriptionVersion, VocabularyTerm
  schemas/             Pydantic request/response models
  api/                 transcriptions.py (CRUD + versions) · vocabulary.py · system.py · ws.py
  services/            speech_recognition.py · vad.py · agreement.py (LocalAgreement-2) · session.py (one stream)
                       translation.py · transliteration.py · vocabulary.py · metrics.py · languages.py
  static/              index.html · css/ (design system, fonts) · js/ (ES modules, views/) · fonts/ (Inter + Noto)
scripts/               prepare_models.py · init_db.py · benchmark.py
tests/                 fast suite · real/ (real models) · e2e/ (browser) · audio/ (dataset)
```

---

## 5. Languages and model choices

| Language | Speech recognition (Whisper) | Translation (NLLB-200) | Romanization |
|---|---|---|---|
| English | ✅ | ✅ | n/a |
| Telugu – తెలుగు | ✅ | ✅ | ✅ |
| Hindi – हिन्दी | ✅ | ✅ | ✅ |
| Tamil – தமிழ் | ✅ | ✅ | ✅ (approximate) |
| Kannada – ಕನ್ನಡ | ✅ | ✅ | ✅ |
| Malayalam – മലയാളം | ✅ | ✅ | ✅ |
| Bengali – বাংলা | ✅ | ✅ | ✅ |
| Marathi – मराठी | ✅ | ✅ | ✅ |
| Gujarati – ગુજરાતી | ✅ | ✅ | ✅ |
| Punjabi – ਪੰਜਾਬੀ | ✅ | ✅ | ✅ |
| Urdu – اردو | ✅ | ✅ | ❌ (not supported by the transliteration library) |
| Odia – ଓଡ଼ିଆ | ❌ **not in Whisper** | ✅ | ✅ |
| Assamese – অসমীয়া | ✅ | ✅ | ✅ |

"✅" means *supported by the model*, checked programmatically against the installed faster-whisper language table
(`tests/test_languages_and_text.py`) and NLLB's language tokens at load time. It does **not** mean accuracy was
measured. Whisper's accuracy on Indian languages is much lower than on English, especially for `tiny`/`base`;
`small` or larger is recommended for Telugu, Tamil, Kannada and Malayalam. Odia is shown as unavailable for speech in the UI.

**Mixed-language speech.** Whisper decodes one language per segment. With *Detect automatically*, each
utterance gets its own detected language, so pausing between languages works best. Hindi–English code-mixing
within a sentence often works (Whisper writes the English words in Latin script), but is not reliable for every
pair. This is shown in the UI badge ("English · detected").

**Speech recognition: why faster-whisper stays.** Alternatives considered: streaming transducer models via
sherpa-onnx / Vosk (true streaming, much lower latency, but few or no well-supported Indic models), and
AI4Bharat IndicConformer / NVIDIA NeMo models (Indic-specialised, but PyTorch + NeMo, which is heavy on Windows
and small hosts). Your brief said to replace the engine only with a measured benefit; no measurement was possible
here, so faster-whisper remains, with the streaming layer improved. The engine sits behind `WhisperEngine`, so a
replacement is a contained change.

**Translation: why NLLB-200 600M.** IndicTrans2 generally translates English ↔ Indic better, but needs PyTorch +
IndicTransToolkit and gated checkpoints, which is a heavy install on Windows and over the RAM of free hosting.
NLLB-200 distilled 600M converts to CTranslate2 (already a dependency), runs int8 on CPU with no PyTorch at
runtime, and translates directly between all 13 languages. It sits behind a `Backend` interface in
`services/translation.py`, so IndicTrans2 can be added later. Names: NLLB usually *transliterates* names
(Arya → ఆర్య), as in your example; brand names may occasionally be altered. No placeholder or replacement hacks are used.

**Transliteration ≠ translation.** The *Romanized* panel spells text in Latin letters (`నా పేరు ఆర్య.` →
`Na peru arya.`); it never changes the language. It is rule-based spelling (Hindi keeps the inherent final *a*:
`nama`, not `naam`).

---

## 6. Proper nouns and corrections

1. Add names and terms on the **Vocabulary** page (optionally only for one language, e.g. ఆర్య for Telugu).
2. While recording, the newest ~400 characters of matching terms are sent to Whisper as `hotwords`, plus the
   already-confirmed text as context.
3. If a word is still wrong, **correct the sentence inline** (or in History). VoxFlow lists the new words and lets
   you add them to the vocabulary for future recordings. Nothing in existing text is changed automatically.

Hints raise the odds of "Arya" instead of "Area"; they cannot guarantee it. `tests/real` prints the CER with
and without hints on your recordings, so you can see the actual effect.

---

## 7. Configuration (environment variables)

All optional. The same list with defaults is in `.env.example`.
PowerShell: `$env:NAME = "value"` before starting. Linux/macOS: `NAME=value python -m uvicorn ...`.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./transcriptions.db` | PostgreSQL: `postgresql://user:pass@host:5432/db` (`postgres://` accepted) |
| `CORS_ORIGINS` | *(empty)* | Comma-separated origins allowed cross-site; also gates the WebSocket `Origin`. Empty = same-origin only |
| `LOG_LEVEL` / `LOG_FORMAT` | `INFO` / `text` | `json` = one structured JSON line per event |
| `AUTO_MIGRATE` | `true` | Add missing tables/columns at start (never drops data) |
| `MODELS_DIR` | `models` | Where `prepare_models.py` stores models |
| `WHISPER_MODEL` | `base` | Default speech model (`tiny`, `base`, `small`, `medium`, …) |
| `WHISPER_MODELS` | = default | Models selectable in Settings |
| `WHISPER_DEVICE` | `auto` | `auto` = CUDA if available, else CPU · `cpu` · `cuda` |
| `WHISPER_COMPUTE` | `auto` | `int8` on CPU, `float16` on GPU, or explicit |
| `WHISPER_CPU_THREADS` | `0` | 0 = library default |
| `PRELOAD_MODELS` | `true` | Load models in the background at start-up |
| `TRANSLATION_ENABLED` | `true` | `false` turns translation off |
| `TRANSLATION_MODEL_DIR` | `models/nllb-200-distilled-600M-ct2` | Converted NLLB directory |
| `TRANSLATION_COMPUTE` / `_BEAM` / `_CPU_THREADS` / `_CACHE_SIZE` | `int8` / `2` / `0` / `512` | Quantisation, beam width (1 = fastest), threads, cache size |
| `VAD_THRESHOLD` | `0.5` | Silero speech probability (raise in noisy rooms) |
| `VAD_MIN_SILENCE_MS` | `600` | Pause that ends a sentence. Lower = faster finals, more splits |
| `VAD_MIN_SPEECH_MS` / `VAD_PREROLL_MS` | `96` / `300` | Speech needed to start / audio kept before onset |
| `STREAM_PARTIAL_INTERVAL_SEC` | `0.6` | Seconds of new speech between partial updates (lower = more responsive, more CPU) |
| `STREAM_MAX_WINDOW_SEC` | `12` | Max audio per decode; older unconfirmed words are force-committed |
| `STREAM_MAX_SEGMENT_SEC` | `30` | Longer utterances are split |
| `WS_MAX_SESSION_SEC` / `WS_MAX_FRAME_BYTES` | `3600` / `131072` | Session / frame limits |
| `MAX_VOCABULARY_TERMS` | `200` | Vocabulary size cap |
| `PORT` | `8000` | Docker only |

---

## 8. Real-model testing and latency measurement

1. Record the sentences listed in `tests/audio/README.md` (Telugu, Hindi, Tamil, Kannada, Malayalam, mixed).
   `jfk.wav` (English) is included.
2. `$env:RUN_REAL_MODEL_TESTS = "1"; python -m pytest tests\real -s -v` prints, for each file: transcript,
   detected language, decode time and **CER**, with and without vocabulary hints. It also runs EN→TE, EN→HI,
   EN→TA, TE→EN and code-mixed HI→EN translations, a full WebSocket session with the real model, and
   language detection.
3. Latency end to end, with the server running:

   ```powershell
   python scripts\benchmark.py tests\audio\jfk.wav --source en --target te
   ```

   This streams the file in real time over the WebSocket, in 50 ms frames like the browser, and prints
   median/p95 of first-partial, final-after-speech-end, translation and total latency **from that run only**.

---

## 9. API

| Method | Path | |
|---|---|---|
| GET | `/api/transcriptions?q=&language=&target_language=&created_from=&created_to=&sort=newest\|oldest&limit=&offset=` | list / search |
| POST | `/api/transcriptions` | create |
| GET / PUT / DELETE | `/api/transcriptions/{id}` | read / partial update (keeps a version) / delete |
| GET | `/api/transcriptions/{id}/versions` | edit history (newest first, max 20) |
| POST | `/api/transcriptions/{id}/versions/{vid}/restore` | restore (itself undoable) |
| GET / POST / DELETE | `/api/vocabulary`, `/api/vocabulary/{id}` | words `{term, language?}` |
| POST | `/api/translate` `{text, source, target}` | translation + romanized |
| POST | `/api/transliterate` `{text, language}` | Roman transliteration |
| GET | `/api/stats?days=14`, `/api/metrics`, `/api/capabilities`, `/healthz` | analytics, latency, UI capabilities, health |
| WS | `/ws/transcribe?source=auto&target=te&model=&translate=1` | streaming |

WebSocket: send binary 16 kHz mono int16 PCM and JSON `{"type": "config" | "flush" | "stop" | "ping" | "rtt"}`;
receive `ready`, `vad`, `partial`, `final`, `translation`, `pong`, `error` (friendly text + `fatal`), `stopped`.
Interactive docs: `/docs`.

---

## 10. Database

Tables: `transcriptions` (v1 column names kept: `text` = original, `language` = source; plus `translated_text`,
`target_language`, `romanized_text`), `transcription_versions` (pre-edit snapshots, FK with cascade delete),
`vocabulary_terms` (unique `term`, optional `language`). Timestamps are timezone-aware UTC.

`app/migrate.py` (run at start-up and by `scripts/init_db.py`) creates missing tables and adds missing nullable
columns. v1 and v2.0 databases upgrade in place; this is tested. It never drops or rewrites data. For future
non-additive changes, introduce Alembic.

---

## 11. Deployment

The microphone requires **HTTPS** (except on localhost), and the proxy must forward WebSockets.

**Memory and disk (approximate figures for planning, not measured here):**

| Component | Disk | RAM while running |
|---|---|---|
| App + Python deps | ~400 MB | ~150 MB |
| Whisper `tiny` / `base` / `small` (CTranslate2) | ~75 / ~145 / ~480 MB | roughly 0.3 / 0.5 / 1.2 GB with int8 on CPU |
| NLLB-200 600M, int8 | ~600 MB | ~1–1.5 GB |
| NLLB **conversion** (one-time, needs PyTorch) | ~2.5 GB download | ~6 GB |

* **Docker / docker-compose** (PostgreSQL included): `docker compose up --build`. Build args: `WHISPER_MODEL`,
  `WITH_TRANSLATION` (`1` converts NLLB during the build, which needs a large build machine). Health check: `/healthz`.
* **Render**: New → Blueprint → this repo (`render.yaml`: web service + PostgreSQL). The free 512 MB plan fits
  Whisper `base` **without** translation; the UI then states that translation is not installed. For translation
  use a ≥ 2 GB instance and `WITH_TRANSLATION=1`.
* **GPU**: a CUDA host with cuBLAS/cuDNN for CTranslate2, then `WHISPER_DEVICE=cuda` (translation follows automatically).

Not verified: the Docker build and a live deployment (§1). Nothing has been deployed.

**Security:** CSP and security headers, WebSocket Origin check, frame/session limits, validated input, escaped
LIKE wildcards, no secrets in code. **There is no authentication**: anyone who can open the URL can read and
delete history. Put it behind an authenticating proxy before sharing it publicly.

---

## 12. Known limitations

* Real-model accuracy and latency are unmeasured until you run §8.
* Whisper: one language per segment; Odia speech unsupported; small models are weak on Dravidian languages.
* Tentative words can still change before they are confirmed (that is what tentative means); confirmed words never change.
* One decode at a time per server process; many simultaneous speakers need more workers or a GPU.
* PDF export uses the browser's print dialog ("Save as PDF").
* Activity-per-day buckets are UTC days.

Third-party assets (vendored, licences in `app/static/`): Inter and Noto fonts (SIL OFL 1.1), Lucide icons (ISC).
`tests/audio/jfk.wav`: public domain, from the faster-whisper test data (MIT).

## VoxFlow 3.0 startup

Read [START_HERE.md](START_HERE.md) first for the optional online Indian-language streaming mode and offline setup. See VALIDATION_REPORT.txt for actual test results and limitations.
