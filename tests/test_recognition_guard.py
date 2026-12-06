import asyncio
from types import SimpleNamespace

import numpy as np

from app.services.agreement import Word, norm
from app.services.recognition_guard import script_mismatch, repeated_loop
from app.services.session import Segment, StreamParams, StreamSession
from app.services.speech_recognition import Recognition


def recognition(text, lang, probability=.95):
    return Recognition([Word(0, 1, text)], lang, probability)


def session(source):
    s = object.__new__(StreamSession)
    s.params = StreamParams(source=source)
    return s


def segment():
    return Segment('test', np.zeros(0, dtype=np.float32))


def test_telugu_rejects_urdu_and_allows_names():
    assert script_mismatch('ھا لیکن پلاغے راوز ہون', 'te')
    assert not script_mismatch('నా పేరు Arya', 'te')
    assert not script_mismatch('میرا نام آریہ ہے', 'ur')


def test_repeated_phrase_rejected():
    assert repeated_loop('لیکن پلاغے راوز ہون ' * 5)
    assert not repeated_loop('నా పేరు ఆర్య నా పేరు ఆర్య')


def test_manual_selection_and_wrong_language():
    s, seg = session('te'), segment()
    assert s._language_for(seg) == 'te'
    assert not s._valid_recognition(seg, recognition('ھا لیکن پلاغے', 'ur'), 2)
    assert s._valid_recognition(seg, recognition('నా పేరు ఆర్య', 'te'), 2)
    assert seg.language == 'te'


def test_auto_requires_consistent_observations():
    s, seg = session('auto'), segment()
    assert not s._observe_language(seg, recognition('test', 'ur', .3), .6)
    assert s._observe_language(seg, recognition('test', 'ur'), 1.2)
    assert seg.language is None
    assert s._observe_language(seg, recognition('test', 'te'), 1.8)
    assert seg.language is None
    assert s._observe_language(seg, recognition('test', 'te'), 2.4)
    assert seg.language == 'te'


def test_segment_snapshot_preserves_manual_language():
    s, seg = session('ur'), segment()
    seg.params = StreamParams(source='te')
    assert s._language_for(seg) == 'te'


def test_indic_vowel_marks_preserved():
    assert norm('కా') != norm('కి')


def test_manual_language_forwarded_and_foreign_context_not_reused():
    s, seg = session('te'), segment()
    s._history_language, s._history_tail = 'ur', 'ھا لیکن'
    s.vocab = SimpleNamespace(hotwords=lambda lang: None)
    async def transcribe(audio, **kwargs):
        assert kwargs['language'] == 'te'
        assert kwargs['prompt'] is None
        return recognition('నా పేరు ఆర్య', 'te')
    s.engine = SimpleNamespace(transcribe_async=transcribe)
    asyncio.run(s._recognise(seg, np.zeros(16000)))


def test_wrong_script_final_emits_warning_and_no_saved_text():
    from app.config import get_settings
    from app.services.metrics import MetricsRegistry
    sent = []
    async def send(payload):
        sent.append(payload)
    async def transcribe(audio, **kwargs):
        assert kwargs['language'] == 'te'
        return recognition('ھا لیکن پلاغے راوز ہون', 'te')
    async def run():
        s = StreamSession(SimpleNamespace(send_json=send), settings=get_settings(),
            engine=SimpleNamespace(transcribe_async=transcribe), translator=None,
            vocab=SimpleNamespace(hotwords=lambda lang: None), metrics=MetricsRegistry(),
            vad=None, params=StreamParams(source='te'))
        seg = Segment('test', np.zeros(16000, dtype=np.float32))
        await s._finalize(seg, seg.started)
    asyncio.run(run())
    assert any(m.get('code') == 'recognition_mismatch' for m in sent)
    assert any(m['type'] == 'final' and not m['text'] for m in sent)
