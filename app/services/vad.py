"""Streaming voice activity detection.

Primary: Silero VAD (ONNX) -- the model file ships inside the faster-whisper wheel, so there is no
extra download and no PyTorch dependency. One 512-sample (32 ms) frame per call, with the LSTM
state carried between frames.
Fallback: a simple energy gate if onnxruntime or the model file is unavailable.
"""
import logging
import threading

import numpy as np

log = logging.getLogger("vad")

FRAME = 512  # samples @ 16 kHz = 32 ms
CONTEXT = 64
FRAME_MS = 32


class SileroModel:
    """Shared, thread-safe ONNX session (per-stream state lives in SileroVAD)."""

    def __init__(self, path: str) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self.session = ort.InferenceSession(path, providers=["CPUExecutionProvider"], sess_options=opts)


class SileroVAD:
    name = "silero"

    def __init__(self, model: SileroModel) -> None:
        self._session = model.session
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._ctx = np.zeros((1, CONTEXT), dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        frame = frame.reshape(1, FRAME).astype(np.float32, copy=False)
        x = np.concatenate([self._ctx, frame], axis=1)
        out, self._h, self._c = self._session.run(None, {"input": x, "h": self._h, "c": self._c})
        self._ctx = frame[:, -CONTEXT:]
        return float(out.reshape(-1)[0])


class EnergyVAD:
    name = "energy"

    def __init__(self, rms_threshold: float = 0.012) -> None:
        self.rms_threshold = rms_threshold

    def reset(self) -> None:
        pass

    def __call__(self, frame: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(np.square(frame, dtype=np.float32))))
        return 1.0 if rms >= self.rms_threshold else 0.0


_model_lock = threading.Lock()
_model: SileroModel | None = None
_model_failed = False


def _load_model() -> SileroModel | None:
    global _model, _model_failed
    with _model_lock:
        if _model is not None or _model_failed:
            return _model
        try:
            import os

            import faster_whisper

            path = os.path.join(os.path.dirname(faster_whisper.__file__), "assets")
            candidates = sorted(f for f in os.listdir(path) if f.startswith("silero_vad") and f.endswith(".onnx"))
            if not candidates:
                raise FileNotFoundError("no silero_vad*.onnx in faster_whisper assets")
            _model = SileroModel(os.path.join(path, candidates[-1]))
            log.info("silero vad loaded", extra={"file": candidates[-1]})
        except Exception:
            _model_failed = True
            log.warning("Silero VAD unavailable; falling back to energy gate", exc_info=True)
        return _model


def new_vad():
    """A fresh per-stream VAD instance."""
    model = _load_model()
    return SileroVAD(model) if model else EnergyVAD()
