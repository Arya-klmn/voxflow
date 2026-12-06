"""Measure real end-to-end latency of a running VoxFlow server with a WAV file.

    python scripts/benchmark.py tests/audio/jfk.wav --url http://localhost:8000 --target te

The file is streamed over the real WebSocket at real-time speed in 100 ms chunks, exactly like the
browser does. Speech onsets/offsets come from the same Silero VAD the server uses, so every number
below is a measurement from this run; nothing is estimated or hard-coded.

Reported (milliseconds, client-side clock, includes network):
  first_partial    first voiced chunk sent        -> first partial text received
  final_after_end  last voiced chunk of utterance -> final text received
                   (includes the server's end-of-speech silence wait, VAD_MIN_SILENCE_MS)
  translation      final text received            -> translation received
  total            utterance onset                -> translation (or final if no translation) received
"""
import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import websockets  # noqa: E402

from app.services.audio_processing import float32_to_pcm16, read_wav_16k_mono  # noqa: E402
from app.services.vad import FRAME, new_vad  # noqa: E402

SR = 16000
CHUNK = 800  # 50 ms, same as the browser's AudioWorklet


def speech_spans(audio: np.ndarray, min_gap_s: float = 0.6):
    vad = new_vad()
    on = [vad(audio[i : i + FRAME]) >= 0.5 for i in range(0, len(audio) - FRAME + 1, FRAME)]
    spans, start, last = [], None, None
    for i, flag in enumerate(on):
        t = i * FRAME / SR
        if flag:
            if start is None:
                start = t
            elif last is not None and t - last >= min_gap_s:
                spans.append((start, last + FRAME / SR))
                start = t
            last = t
    if start is not None:
        spans.append((start, last + FRAME / SR))
    return spans


def summarize(values):
    if not values:
        return "n/a"
    v = sorted(values)
    p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
    return f"median {statistics.median(v):7.0f} ms   p95 {p95:7.0f} ms   n={len(v)}   (min {v[0]:.0f}, max {v[-1]:.0f})"


async def run(args):
    audio = read_wav_16k_mono(args.wav)
    audio = np.concatenate([audio, np.zeros(SR * 2, dtype=np.float32)])  # trailing silence ends the last utterance
    spans = speech_spans(audio)
    if not spans:
        sys.exit("No speech detected in the file.")
    u = urlparse(args.url)
    scheme = "wss" if u.scheme == "https" else "ws"
    q = urlencode({"source": args.source, "target": args.target or "", "translate": "1" if args.target else "0"})
    uri = f"{scheme}://{u.netloc}/ws/transcribe?{q}"

    events = []  # (kind, arrival_s_since_stream_start, payload)
    import httpx, getpass
    email = input('VoxFlow account email: ').strip()
    password = getpass.getpass('VoxFlow password: ')
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(args.url.rstrip('/') + '/api/auth/login', json={'email':email,'password':password})
        if response.status_code != 200: sys.exit('Sign-in failed; check account and password.')
        token = client.cookies.get('voxflow_session')
    async with websockets.connect(uri, max_size=2**22, additional_headers={'Cookie':f'voxflow_session={token}'}) as ws:
        ready = json.loads(await ws.recv())
        if ready.get("type") != "ready":
            sys.exit(f"Server refused: {ready}")
        t0 = time.perf_counter()
        sent_at = {}

        async def reader():
            async for raw in ws:
                m = json.loads(raw)
                events.append((m["type"], time.perf_counter() - t0, m))
                if m["type"] == "stopped":
                    return

        task = asyncio.create_task(reader())
        for i in range(0, len(audio), CHUNK):
            target_time = i / SR
            delay = target_time - (time.perf_counter() - t0)
            if delay > 0:
                await asyncio.sleep(delay)
            sent_at[i // CHUNK] = time.perf_counter() - t0
            await ws.send(float32_to_pcm16(audio[i : i + CHUNK]))
        await ws.send(json.dumps({"type": "stop"}))
        await asyncio.wait_for(task, timeout=120)

    def sent_time(sec):  # when the chunk containing audio-time `sec` was actually sent
        return sent_at[min(int(sec * SR) // CHUNK, max(sent_at))]

    first_partial, final_after_end, translation, total = [], [], [], []
    partials = [(t, m) for k, t, m in events if k == "partial"]
    finals = [(t, m) for k, t, m in events if k == "final" and m.get("text")]
    trans = {m["id"]: t for k, t, m in events if k == "translation" and m.get("text")}
    unused = list(spans)
    for t_final, m in finals:
        # the utterance this final belongs to: the latest span that ended before the final arrived
        cand = [s for s in unused if sent_time(s[1]) <= t_final]
        if not cand:
            continue
        span = cand[-1]
        for s in cand:
            unused.remove(s)
        t_onset, t_end = sent_time(span[0]), sent_time(span[1])
        seg_partials = [t for t, p in partials if p["id"] == m["id"]]
        if seg_partials:
            first_partial.append((min(seg_partials) - t_onset) * 1000)
        final_after_end.append((t_final - t_end) * 1000)
        if m["id"] in trans:
            translation.append((trans[m["id"]] - t_final) * 1000)
            total.append((trans[m["id"]] - t_onset) * 1000)
        else:
            total.append((t_final - t_onset) * 1000)

    print(f"\nfile: {args.wav}  ({len(audio) / SR - 2:.1f} s audio, {len(spans)} utterances detected by VAD)")
    print(f"server: {args.url}   source={args.source}   target={args.target or '-'}   finals received: {len(finals)}\n")
    print(f"first_partial    {summarize(first_partial)}")
    print(f"final_after_end  {summarize(final_after_end)}")
    print(f"translation      {summarize(translation)}")
    print(f"total            {summarize(total)}")
    print("\ntranscript:")
    for _, m in finals:
        print("  ", m["text"])
    if args.json:
        Path(args.json).write_text(json.dumps({"first_partial_ms": first_partial, "final_after_end_ms": final_after_end,
                                               "translation_ms": translation, "total_ms": total}, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wav", help="16 kHz mono 16-bit WAV")
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--source", default="auto")
    ap.add_argument("--target", default="")
    ap.add_argument("--json", help="write raw measurements to this file")
    asyncio.run(run(ap.parse_args()))
