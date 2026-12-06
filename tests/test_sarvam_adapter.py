import asyncio
import json
from types import SimpleNamespace
from app.services.sarvam import code, SarvamTranslation, stream
from app.services.metrics import MetricsRegistry


def test_language_mappings():
    assert code('te') == 'te-IN'
    assert code('auto') == 'auto'
    assert code('or') == 'or-IN'
    assert code('or', True) == 'od-IN'
    assert SarvamTranslation('test').supports('urd_Arab')


def test_mock_realtime_partial_final_translation(monkeypatch):
    from app.services import sarvam
    monkeypatch.setattr(sarvam.transliteration, 'romanize', lambda text, lang: None)
    async def run():
        sent=[]; provider_input=[]; events=asyncio.Queue(); finished=asyncio.Event()
        class Remote:
            async def send(self, raw):
                message=json.loads(raw); provider_input.append(message)
                if message['event']=='audio_input':
                    for event in [{'event':'vad.speech_start'}, {'event':'transcript.partial','text':'నా పేరు','language':'te-IN'}, {'event':'vad.speech_end'}, {'event':'transcript.final','text':'నా పేరు ఆర్య','language':'te-IN'}]:
                        await events.put(event)
                elif message['event']=='end': await events.put({'event':'session.end'})
            def __aiter__(self): return self
            async def __anext__(self): return json.dumps(await events.get())
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
        def connector(url, **kwargs):
            assert 'language_code=auto' in url
            assert kwargs['additional_headers']['api-subscription-key']=='test'
            return Remote()
        count=0
        async def receive():
            nonlocal count
            count+=1
            if count==1: return {'type':'websocket.receive','bytes':bytes(1600)}
            await finished.wait()
            return {'type':'websocket.receive','text':json.dumps({'type':'stop'})}
        async def send_json(payload):
            sent.append(payload)
            if payload['type']=='translation': finished.set()
        async def close(): pass
        async def translate(text,src,tgt):
            assert (text,src,tgt)==('నా పేరు ఆర్య','te','en')
            return SimpleNamespace(text='My name is Arya',latency_ms=4,cached=False)
        await asyncio.wait_for(stream(SimpleNamespace(receive=receive,send_json=send_json,close=close),'auto','en',True,key='test',translator=SimpleNamespace(translate=translate),metrics=MetricsRegistry(),connector=connector),5)
        assert any(m['type']=='partial' and m['language']=='te' for m in sent)
        assert any(m['type']=='final' and m['text']=='నా పేరు ఆర్య' for m in sent)
        assert any(m['type']=='translation' and m['text']=='My name is Arya' for m in sent)
        assert sent[-1]['type']=='stopped'
        assert provider_input[0]['event']=='audio_input'
    asyncio.run(run())
