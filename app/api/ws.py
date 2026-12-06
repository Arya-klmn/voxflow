from urllib.parse import urlparse
import asyncio
import os
from starlette.concurrency import run_in_threadpool
from ..auth import COOKIE, account_for_token
from ..services.metrics import account_metrics
from ..services.vocabulary import VocabularyService

from fastapi import APIRouter, WebSocket

from ..services import languages
from ..services.session import StreamParams, StreamSession
from ..services.vad import new_vad

router = APIRouter()


def _origin_allowed(ws: WebSocket) -> bool:
    """Block cross-site WebSocket hijacking: browsers always send Origin, so require a match."""
    origin = ws.headers.get("origin")
    if not origin:
        return True  # non-browser client (scripts, tests)
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    # A WebSocket carries the session cookie; CORS is not an authentication boundary.
    # Never allow a third-party origin to use that cookie.
    if parsed.scheme not in ('http', 'https') or parsed.username or parsed.password:
        return False
    public = os.getenv('VOXFLOW_PUBLIC','').lower() in ('true','1','yes') or os.getenv('RENDER') or os.getenv('RAILWAY_ENVIRONMENT')
    expected = 'https' if public or ws.url.scheme == 'wss' else 'http'
    return parsed.netloc.lower() == ws.headers.get('host','').lower() and parsed.scheme == expected


@router.websocket("/ws/transcribe")
async def ws_transcribe(
    ws: WebSocket,
    source: str = "auto",
    target: str = "",
    model: str = "",
    translate: int = 1,
):
    """Stream 16 kHz mono int16 PCM; receive ready / vad / partial / final / translation / stopped.

    Control messages (JSON text): {"type":"config",...}, {"type":"flush"}, {"type":"stop"}, {"type":"ping"}.
    """
    if not _origin_allowed(ws):
        await ws.close(code=1008)
        return
    token = ws.cookies.get(COOKIE)
    account = await run_in_threadpool(account_for_token, token)
    if account is None:
        await ws.close(code=1008)
        return
    app = ws.app
    if len(app.state.active_accounts) >= 4 or account.id in app.state.active_accounts or not app.state.auth_limiter.allow(('record', account.id), 15, 3600):
        await ws.close(code=1008)
        return
    app.state.active_accounts.add(account.id)
    try:
        await ws.accept()
        async def session_guard():
            while True:
                await asyncio.sleep(10)
                if await run_in_threadpool(account_for_token, token) is None:
                    return
        task = asyncio.create_task(_run_stream(ws, source, target, model, translate, account.id))
        guard = asyncio.create_task(session_guard())
        try:
            done, pending = await asyncio.wait({task, guard}, timeout=max(1, min(app.state.settings.ws_max_session_sec, 1800)), return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                task.result()
            else:
                try: await ws.send_json({'type':'error','code':'session_ended','message':'Recording time or login session expired. Start a new recording.','fatal':True})
                except Exception: pass
        finally:
            for t in (task, guard):
                if not t.done(): t.cancel()
            await asyncio.gather(task, guard, return_exceptions=True)
            try: await ws.close()
            except Exception: pass
    finally:
        app.state.active_accounts.discard(account.id)


async def _run_stream(ws, source, target, model, translate, account_id):
    app = ws.app
    settings = app.state.settings
    if app.state.cloud_key:
        from ..services.sarvam import stream
        if source != "auto" and not languages.get(source):
            await ws.send_json({"type":"error","code":"unsupported_source","message":"Unsupported language.","fatal":True})
            await ws.close(code=1008)
            return
        await stream(ws, source, target if languages.get(target) else None, bool(translate), key=app.state.cloud_key, translator=app.state.translator, metrics=account_metrics(app, account_id))
        return
    model = model or settings.whisper_model
    if model not in settings.whisper_models:
        await ws.send_json({"type": "error", "code": "bad_model", "message": "That model is not available.", "fatal": True})
        await ws.close(code=1008)
        return
    src = languages.get(source)
    if source != "auto" and not (src and src.stt):
        await ws.send_json(
            {
                "type": "error",
                "code": "unsupported_source",
                "message": "Speech recognition is not available for that language. Choose another or use auto-detect.",
                "fatal": True,
            }
        )
        await ws.close(code=1008)
        return
    session = StreamSession(
        ws,
        settings=settings,
        engine=app.state.whisper,
        translator=app.state.translator,
        vocab=VocabularyService(account_id=account_id),
        metrics=account_metrics(app, account_id),
        vad=app.state.vad_factory(),
        params=StreamParams(
            source=source,
            target=target if languages.is_valid_code(target) else None,
            model=model,
            translate=bool(translate),
        ),
    )
    await session.run()
