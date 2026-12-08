"""Timestamped offline Whisper inference with bounded, overlapping windows."""
from __future__ import annotations
from collections import defaultdict
from functools import lru_cache
import os
from pathlib import Path
from time import perf_counter

import numpy as np

from ml.preprocessing.audio import RATE, chunks, is_silent, prepare
from ml.configs.models import CT2_BASE_REVISION, CT2_REVISION, CT2_WHISPER, CT2_WHISPER_BASE

LANGUAGES = {
    "en": "English", "hi": "Hindi", "bn": "Bengali", "ta": "Tamil", "te": "Telugu",
    "mr": "Marathi", "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi",
    "ur": "Urdu", "es": "Spanish", "fr": "French", "de": "German", "ja": "Japanese",
}
DEFAULT_MODEL = CT2_WHISPER

@lru_cache(maxsize=2)
def model_for(identifier: str, device: str = "cpu", compute: str = "int8"):
    from faster_whisper import WhisperModel
    offline = os.getenv("SPEECH_OFFLINE") == "1"
    revisions = {CT2_WHISPER: CT2_REVISION, CT2_WHISPER_BASE: CT2_BASE_REVISION}
    if identifier in revisions:
        from huggingface_hub import snapshot_download
        identifier = snapshot_download(identifier, revision=revisions[identifier], cache_dir=os.getenv("HF_HUB_CACHE"),
                                       local_files_only=offline, allow_patterns=["config.json", "model.bin",
                                       "tokenizer.json", "vocabulary.*", "preprocessor_config.json"])
    return WhisperModel(identifier, device=device, compute_type=compute,
                        cpu_threads=int(os.getenv("SPEECH_CPU_THREADS", "4")),
                        download_root=os.getenv("HF_HUB_CACHE"), local_files_only=offline)

def transcribe(values: np.ndarray, language: str | None = None, denoise: bool = False,
               identifier: str | None = None, device: str | None = None,
               compute: str | None = None, offset: float = 0.0) -> dict:
    start = perf_counter()
    model_id = identifier or os.getenv("SPEECH_ASR_MODEL", DEFAULT_MODEL)
    model_name = (Path(model_id).name if Path(model_id).is_dir() else model_id)
    if identifier is None and (registry_path := os.getenv("SPEECH_MODEL_REGISTRY")):
        from ml.inference.registry import current
        if deployment := current(Path(registry_path)):
            model_id, model_name = deployment
    length = len(values) / RATE
    votes, segments = defaultdict(float), []
    weights = defaultdict(float)
    if not is_silent(values):
        values = prepare(values, denoise)
        model = model_for(model_id, device or os.getenv("SPEECH_ASR_DEVICE", "cpu"),
                          compute or os.getenv("SPEECH_ASR_COMPUTE", "int8"))
        for chunk in chunks(len(values)):
            window = values[chunk.start:chunk.stop]
            if is_silent(window):
                continue
            predictions, info = model.transcribe(
                window, task="transcribe", language=language, beam_size=3,
                vad_filter=True, vad_parameters={"min_silence_duration_ms": 350},
                condition_on_previous_text=False, word_timestamps=False,
            )
            shift = chunk.start / RATE
            contributed = 0.0
            for prediction in predictions:
                begin, end = prediction.start + shift, min(prediction.end + shift, length)
                midpoint = (begin + end) * RATE / 2
                text = prediction.text.strip()
                if not text or end <= begin or not chunk.keep_start <= midpoint < chunk.keep_stop:
                    continue
                begin = max(begin, segments[-1]["end"] - offset if segments else 0)
                if end <= begin:
                    continue
                contributed += end - begin
                segments.append({
                    "id": len(segments) + 1, "start": round(begin + offset, 3),
                    "end": round(end + offset, 3), "text": text,
                    "language": info.language, "avg_logprob": round(float(prediction.avg_logprob), 4),
                    "speaker": None,
                })
            if contributed:
                votes[info.language] += contributed * info.language_probability
                weights[info.language] += contributed
    detected = max(votes, key=votes.get) if votes else None
    latency = perf_counter() - start
    return {"segments": segments, "duration": round(length, 3), "language": detected,
            "language_probability": round(votes[detected] / weights[detected], 4) if detected and not language else None,
            "latency": round(latency, 4), "rtf": round(latency / length, 6) if length else None,
            "model": model_name}

