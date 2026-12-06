"""Small audio helpers shared by the streaming session, scripts and tests."""
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000


def pcm16_to_float32(data: bytes) -> np.ndarray:
    """Little-endian int16 PCM -> float32 in [-1, 1]. Odd trailing byte is dropped."""
    data = data[: len(data) - (len(data) % 2)]
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def float32_to_pcm16(audio: np.ndarray) -> bytes:
    return np.clip(np.round(audio * 32768.0), -32768, 32767).astype("<i2").tobytes()


def read_wav_16k_mono(path: str | Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        if wf.getframerate() != SAMPLE_RATE or wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise ValueError("expected 16 kHz mono 16-bit PCM WAV")
        return pcm16_to_float32(wf.readframes(wf.getnframes()))


def write_wav_16k_mono(path: str | Path, audio: np.ndarray) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(float32_to_pcm16(audio))
