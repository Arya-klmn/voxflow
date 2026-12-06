"""Streaming pipeline: REAL audio + REAL Silero VAD + REAL windowing/agreement/WebSocket code,
with a FAKE recogniser (tests/fakes.py) standing in for Whisper. These tests prove the plumbing,
not recognition accuracy; see tests/real/ for the model tests."""
import time

import numpy as np

from app.services.audio_processing import float32_to_pcm16
from fakes import JFK_WORDS


def _norm(text: str) -> list[str]:
    return [w.strip(".,").lower() for w in text.split()]


def _stream(ws, audio, chunk_ms=100, pace=0.004):
    n = int(16000 * chunk_ms / 1000)
    for i in range(0, len(audio), n):
        ws.send_bytes(float32_to_pcm16(audio[i : i + n]))
        time.sleep(pace)


def _collect(ws):
    msgs = []
    while True:
        m = ws.receive_json()
        msgs.append(m)
        if m["type"] == "stopped":
            return msgs


def test_full_session_partials_then_finals_without_duplicates(client, jfk, fake_engine):
    with client.websocket_connect("/ws/transcribe?source=auto") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready" and ready["vad"] == "silero"
        _stream(ws, np.concatenate([jfk, np.zeros(16000 * 2, dtype=np.float32)]))
        ws.send_text('{"type":"stop"}')
        msgs = _collect(ws)

    types = [m["type"] for m in msgs]
    assert "partial" in types and "final" in types and types[-1] == "stopped"
    finals = [m for m in msgs if m["type"] == "final" and m["text"]]
    full = [w for f in finals for w in _norm(f["text"])]
    assert full == [w.strip(".,").lower() for w in JFK_WORDS]  # every word exactly once, in order

    partials = [m for m in msgs if m["type"] == "partial"]
    assert all(set(p) >= {"id", "stable", "tentative"} for p in partials)
    # decode windows are bounded: nothing ever re-decodes the whole 11 s recording
    assert max(c["seconds"] for c in fake_engine.calls) < 8.0


def test_decode_cost_is_bounded_by_the_window_not_the_recording(client, jfk, fake_engine):
    long_audio = np.concatenate([jfk, np.zeros(16000, dtype=np.float32)] * 3)  # ~36 s, fake engine only knows first clip
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.receive_json()
        _stream(ws, long_audio, pace=0.002)
        ws.send_text('{"type":"stop"}')
        try:
            _collect(ws)
        except AssertionError:
            pass  # fake engine can't locate repeated copies; irrelevant to this check
    # the first clip's windows never exceed max_window (12 s default) and are far below total length
    assert fake_engine.calls and max(c["seconds"] for c in fake_engine.calls) < 12.5


def test_silence_produces_no_transcript(client):
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.receive_json()
        _stream(ws, np.zeros(16000 * 3, dtype=np.float32), pace=0.0)
        ws.send_text('{"type":"stop"}')
        msgs = _collect(ws)
    assert [m["type"] for m in msgs] == ["stopped"]


def test_translation_is_async_per_final_and_never_for_partials(client, jfk, fake_translator):
    with client.websocket_connect("/ws/transcribe?source=en&target=te") as ws:
        assert ws.receive_json()["translation"] is True
        _stream(ws, np.concatenate([jfk, np.zeros(16000 * 2, dtype=np.float32)]))
        ws.send_text('{"type":"stop"}')
        msgs = _collect(ws)
    finals = [m for m in msgs if m["type"] == "final" and m["text"]]
    translations = [m for m in msgs if m["type"] == "translation"]
    assert len(translations) == len(finals) >= 1
    assert {t["id"] for t in translations} == {f["id"] for f in finals}
    assert all(t["text"].startswith("[tel_Telu]") and t["target"] == "te" for t in translations)
    backend_calls = fake_translator._backend.calls
    assert len(backend_calls) == len(finals)  # one translation per final segment, none per partial


def test_vocabulary_and_context_reach_the_recogniser(client, jfk, fake_engine):
    client.post("/api/vocabulary", json={"term": "Arya"})
    client.post("/api/vocabulary", json={"term": "Procucev"})
    with client.websocket_connect("/ws/transcribe?source=en") as ws:
        ws.receive_json()
        _stream(ws, np.concatenate([jfk, np.zeros(16000 * 2, dtype=np.float32)]))
        ws.send_text('{"type":"stop"}')
        _collect(ws)
    assert all(c["hotwords"] == "Procucev, Arya" for c in fake_engine.calls)
    assert all(c["language"] == "en" for c in fake_engine.calls)
    assert any(c["prompt"] for c in fake_engine.calls)  # later windows carry committed context


def test_rejects_unsupported_source_language_and_bad_model(client):
    with client.websocket_connect("/ws/transcribe?source=or") as ws:
        m = ws.receive_json()
        assert m["type"] == "error" and m["code"] == "unsupported_source" and m["fatal"]
    with client.websocket_connect("/ws/transcribe?model=gigantic") as ws:
        assert ws.receive_json()["code"] == "bad_model"


def test_abrupt_disconnect_is_harmless_and_server_keeps_working(client, jfk):
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.receive_json()
        ws.send_bytes(float32_to_pcm16(jfk[: 16000 * 2]))
    # connection dropped without "stop": a new session must work normally
    with client.websocket_connect("/ws/transcribe?source=en") as ws:
        assert ws.receive_json()["type"] == "ready"
        _stream(ws, np.concatenate([jfk, np.zeros(16000 * 2, dtype=np.float32)]))
        ws.send_text('{"type":"stop"}')
        assert any(m["type"] == "final" and m["text"] for m in _collect(ws))


def test_cross_origin_websocket_is_rejected(client):
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/transcribe", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_metrics_record_only_real_measurements(client, jfk):
    assert all(s["count"] == 0 for s in client.get("/api/metrics").json()["series"].values())
    with client.websocket_connect("/ws/transcribe?source=en&target=hi") as ws:
        ws.receive_json()
        _stream(ws, np.concatenate([jfk, np.zeros(16000 * 2, dtype=np.float32)]))
        ws.send_text('{"type":"stop"}')
        _collect(ws)
    series = client.get("/api/metrics").json()["series"]
    for key in ("first_partial_ms", "final_latency_ms", "translation_ms", "segment_total_ms"):
        assert series[key]["count"] >= 1 and series[key]["p50"] > 0, key


def test_same_source_and_target_sends_skipped_marker_so_client_never_waits(client, jfk):
    with client.websocket_connect("/ws/transcribe?source=en&target=en") as ws:
        ws.receive_json()
        _stream(ws, np.concatenate([jfk, np.zeros(16000 * 2, dtype=np.float32)]))
        ws.send_text('{"type":"stop"}')
        msgs = _collect(ws)
    finals = [m for m in msgs if m["type"] == "final" and m["text"]]
    marks = [m for m in msgs if m["type"] == "translation"]
    assert len(marks) == len(finals) and all(m["skipped"] and m["text"] is None for m in marks)
