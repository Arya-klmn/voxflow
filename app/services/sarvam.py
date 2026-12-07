"""Optional server-side Sarvam realtime adapter. Audio leaves the device only in this mode."""
import asyncio
import base64
import json
import logging
import time
import uuid
from urllib.parse import urlencode

from . import languages, transliteration
from .translation import TranslationUnavailable

log = logging.getLogger(__name__)
STOP_ACK_TIMEOUT_SECONDS = 15


def safe_romanize(text, lang):
    try:
        return transliteration.romanize(text, lang)
    except Exception:
        log.warning('Optional romanization unavailable')
        return None


def code(lang, translation=False):
    if lang == 'auto':
        return 'auto'
    return ('od' if translation and lang == 'or' else lang) + '-IN'


class SarvamTranslation:
    def __init__(self, key):
        self.key = key
        self.mapping = {l.nllb: code(l.code, True) for l in languages.LANGUAGES}

    def supports(self, nllb_code):
        return nllb_code in self.mapping

    def translate(self, sentences, src_nllb, tgt_nllb):
        import httpx
        results = []
        with httpx.Client(timeout=25) as client:
            for sentence in sentences:
                try:
                    response = client.post('https://api.sarvam.ai/translate', headers={'api-subscription-key': self.key}, json={'input': sentence, 'source_language_code': self.mapping[src_nllb], 'target_language_code': self.mapping[tgt_nllb], 'model': 'sarvam-translate:v1', 'mode': 'formal'})
                    response.raise_for_status()
                    payload = response.json()
                    text = payload.get('translated_text') if isinstance(payload, dict) else None
                    if not isinstance(text, str) or not text.strip():
                        raise ValueError('invalid translation response')
                    results.append(text.strip())
                except (httpx.HTTPError, KeyError, ValueError) as exc:
                    raise TranslationUnavailable('Cloud translation failed; check key, quota and network.') from exc
        return results


class SarvamSpeech:
    state = 'ready'  # configured; remote credentials checked at connection time
    def __init__(self, key):
        self.key = key
    def preload(self): pass
    def shutdown(self): pass
    def status(self):
        return {'state': self.state, 'provider': 'sarvam', 'device': 'cloud', 'compute_type': 'remote', 'default_model': 'saaras:v4', 'models': ['saaras:v4'], 'loaded': [], 'verification': 'credentials not verified until connection'}


async def stream(ws, source, target, translate, *, key, translator, metrics, stream_type='balanced', connector=None):
    if connector is None:
        from websockets.asyncio.client import connect
        connector = connect
    params = urlencode({'language_code': code(source), 'model':'saaras:v4', 'mode':'transcribe', 'stream_type': stream_type, 'encoding':'linear16', 'sample_rate':16000, 'endpointing':'vad', 'silence_duration_ms':650})
    url = 'wss://api.sarvam.ai/speech-to-text-realtime/ws?' + params
    cid = uuid.uuid4().hex[:8]
    seq = 0
    audio_bytes = 0
    opened_at = time.monotonic()
    current = None
    started = ended = last_partial = None
    tasks = set()
    lock = asyncio.Lock()
    stopping = asyncio.Event()
    source_setting = source
    target_setting = target
    translate_setting = translate
    turn_target = target
    turn_translate = translate
    turn_source = source
    async def send(payload):
        async with lock:
            await ws.send_json(payload)
    async def translate_turn(sid, text, src, tgt):
        try:
            if not src or not tgt or src == tgt:
                await send({'type':'translation','id':sid,'text':None,'skipped':True}); return
            result = await translator.translate(text, src, tgt)
            if not result.cached: metrics.record('translation_ms', result.latency_ms)
            await send({'type':'translation','id':sid,'text':result.text,'romanized':safe_romanize(result.text,tgt),'latency_ms':result.latency_ms,'cached':result.cached,'target':tgt,'source':src})
        except Exception:
            await send({'type':'error','code':'translation_failed','message':'Cloud translation failed. Check API key, balance and connectivity.','fatal':False})
            await send({'type':'translation','id':sid,'text':None,'skipped':True})
    async def new_turn():
        nonlocal current,seq,started,ended,last_partial,turn_target,turn_translate,turn_source
        seq += 1; current = f'{cid}-{seq}'; started=time.perf_counter(); ended=last_partial=None
        turn_target,turn_translate,turn_source=target_setting,translate_setting,source_setting
        await send({'type':'vad','state':'speech','id':current})
    metrics.session_started()
    try:
        async with connector(url, additional_headers={'api-subscription-key':key}, open_timeout=12, close_timeout=3) as remote:
            await send({'type':'ready','connection':cid,'model':'saaras:v4','vad':'provider','engine_state':'ready','translation':bool(translate and target),'frame_bytes':3200})
            async def upstream():
                nonlocal source_setting,target_setting,translate_setting,audio_bytes
                while True:
                    msg = await ws.receive()
                    if msg['type']=='websocket.disconnect': return
                    if msg.get('bytes') is not None:
                        data=msg['bytes']
                        if len(data)>131072 or len(data)%2: raise ValueError('invalid audio frame')
                        audio_bytes += len(data)
                        # Prevent authenticated clients from uploading unlimited audio faster than realtime.
                        if audio_bytes > 32000 * (time.monotonic() - opened_at + 15) or audio_bytes > 32000 * 1800:
                            raise ValueError('audio rate limit exceeded')
                        for i in range(0,len(data),3200):
                            await remote.send(json.dumps({'event':'audio_input','audio':base64.b64encode(data[i:i+3200]).decode('ascii')}))
                    elif msg.get('text'):
                        m=json.loads(msg['text']); kind=m.get('type')
                        if kind=='stop':
                            stopping.set()
                            await remote.send(json.dumps({'event':'end'}))
                            return
                        if kind=='ping':
                            await send({'type':'pong','t':m.get('t')})
                            await remote.send(json.dumps({'event':'ping'}))
                        if kind=='flush':
                            # VAD mode finalizes on silence; send 800 ms of silence on pause.
                            for _ in range(8): await remote.send(json.dumps({'event':'audio_input','audio':base64.b64encode(bytes(3200)).decode('ascii')}))
                        if kind=='config':
                            new=m.get('source',source_setting)
                            if new=='auto' or languages.get(new):
                                if new!=source_setting: await remote.send(json.dumps({'event':'config.update','language_code':code(new)}))
                                source_setting=new
                            target_setting=m.get('target') if languages.get(m.get('target')) else None
                            translate_setting=bool(m.get('translate',translate_setting))
            async def downstream():
                nonlocal current,ended,last_partial
                async for raw in remote:
                    m=json.loads(raw); event=m.get('event')
                    if event=='vad.speech_start' and current is None: await new_turn()
                    elif event=='vad.speech_end' and current and ended is None:
                        ended=time.perf_counter(); await send({'type':'vad','state':'silence','id':current})
                    elif event in ('transcript.partial','transcript.final'):
                        if current is None: await new_turn()
                        src=turn_source if turn_source!='auto' else str(m.get('language') or '').split('-')[0]
                        if src=='od': src='or'
                        if not languages.get(src): src=None
                        text=str(m.get('text') or '').strip(); now=time.perf_counter()
                        if event=='transcript.partial':
                            if not text: continue
                            ms=(now-started)*1000
                            metrics.record('first_partial_ms' if last_partial is None else 'partial_interval_ms',ms if last_partial is None else (now-last_partial)*1000)
                            last_partial=now
                            await send({'type':'partial','id':current,'stable':'','tentative':text,'language':src,'since_onset_ms':round(ms)})
                        else:
                            if ended is None: await send({'type':'vad','state':'silence','id':current})
                            timing=(now-(ended or now))*1000; metrics.record('final_latency_ms',timing)
                            from .recognition_guard import script_mismatch
                            if script_mismatch(text,src):
                                await send({'type':'error','code':'recognition_mismatch','message':'Speech script did not match the selected language. Retry or use manual selection.','fatal':False}); text=''
                            sid=current; current=None
                            wants=bool(text and turn_translate and turn_target)
                            await send({'type':'final','id':sid,'text':text,'language':src,'romanized':safe_romanize(text,src) if src else None,'translation_pending':wants,'timings':{'final_latency_ms':round(timing)}})
                            if wants:
                                task=asyncio.create_task(translate_turn(sid,text,src,turn_target)); tasks.add(task); task.add_done_callback(tasks.discard)
                    elif event=='error':
                        fatal=bool(m.get('is_fatal'))
                        await send({'type':'error','code':'provider_error','message':'Speech provider reported '+str(m.get('code','an error'))+'. Check API key, quota and network.','fatal':fatal})
                        if fatal:
                            return 'fatal'
                    elif event=='session.end':
                        return 'acknowledged'
                return 'closed'
            a=asyncio.create_task(upstream()); b=asyncio.create_task(downstream())
            try:
                finished,_=await asyncio.wait({a,b},return_when=asyncio.FIRST_COMPLETED)
                for task in finished: task.result()
                if stopping.is_set() or b in finished:
                    # Only an explicit provider acknowledgement completes a requested stop.
                    # A normal transport close alone does not guarantee that the last
                    # utterance was transcribed. Fatal provider errors were already sent.
                    try:
                        outcome = await asyncio.wait_for(b, STOP_ACK_TIMEOUT_SECONDS)
                    except asyncio.TimeoutError:
                        await send({'type':'error','code':'provider_stop_timeout','message':'Speech provider did not finish. The last words may be missing; start a new recording to retry.','fatal':True})
                    else:
                        if outcome == 'acknowledged' and stopping.is_set():
                            if tasks:
                                await asyncio.wait_for(asyncio.gather(*list(tasks), return_exceptions=True), 30)
                            await send({'type':'stopped'})
                        elif outcome != 'fatal':
                            await send({'type':'error','code':'provider_closed','message':'Speech connection ended. The last words may be missing; start a new recording to retry.','fatal':True})
            finally:
                for task in (a,b,*tasks):
                    if not task.done(): task.cancel()
                await asyncio.gather(a,b,*tasks,return_exceptions=True)
    except Exception as exc:
        log.warning('Cloud speech session failed (%s)',type(exc).__name__)
        try: await send({'type':'error','code':'provider_connection','message':'Cannot complete cloud recognition. Verify internet, API key and credits.','fatal':True})
        except Exception: pass
    finally:
        try: await ws.close()
        except Exception: pass
