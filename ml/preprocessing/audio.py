"""Decode only supported containers, and keep all model times on the source clock."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
from dataclasses import dataclass

import numpy as np

RATE = 16_000

class AudioError(ValueError):
    """Input is not supported, decodable speech media within configured limits."""

def ffmpeg() -> str:
    if path := os.getenv("SPEECH_FFMPEG"):
        return path
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def container(path: Path) -> str:
    with path.open("rb") as handle:
        head = handle.read(32)
    if head[:4] in {b"RIFF", b"RF64"} and head[8:12] == b"WAVE":
        return "wav"
    if head.startswith(b"fLaC"):
        return "flac"
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 255 and head[1] & 224 == 224):
        return "mp3"
    if head.startswith(b"OggS"):
        return "ogg"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "matroska"
    if head[4:8] == b"ftyp":
        return "mov"
    raise AudioError("Use a supported WAV, MP3, FLAC, M4A, Ogg, MP4, WebM or Matroska file.")

def _decode_pyav(path: Path, demuxer: str, max_seconds: float) -> np.ndarray:
    """Reuse the bundled libav runtime on Vercel instead of a second FFmpeg binary."""
    import av
    from time import monotonic

    cap = round(max_seconds * RATE)
    deadline = monotonic() + 100
    segments = []
    count = 0
    options = {"protocol_whitelist": "file,pipe"}
    if demuxer == "mov":
        options.update({"enable_drefs": "0", "use_absolute_path": "0"})
    resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)

    def append(frames):
        nonlocal count
        for frame in frames:
            count += frame.samples
            if count > cap:
                raise AudioError("The decoded recording exceeds the duration limit.")
            segments.append(frame.to_ndarray().reshape(-1))

    try:
        with path.open("rb") as source, av.open(source, mode="r", format=demuxer, options=options) as reader:
            if not reader.streams.audio:
                raise AudioError("The container has no readable audio track.")
            for frame in reader.decode(audio=0):
                if monotonic() >= deadline:
                    raise AudioError("Audio decoding timed out.")
                append(resampler.resample(frame))
            if segments:
                append(resampler.resample(None))
    except (av.error.FFmpegError, OSError) as exc:
        raise AudioError("The container has no readable audio track.") from exc
    if not count:
        raise AudioError("The container has no readable audio track.")
    return np.concatenate(segments).astype(np.float32) / 32768

def decode(path: Path, max_seconds: float = 7200) -> np.ndarray:
    demuxer = container(path)
    if os.getenv("VERCEL") == "1":
        return _decode_pyav(path, demuxer, max_seconds)
    with tempfile.TemporaryDirectory(prefix="speechsense-decode-") as folder:
        pcm = Path(folder) / "audio.pcm"
        command = [ffmpeg(), "-nostdin", "-hide_banner", "-v", "error",
                   "-protocol_whitelist", "file,pipe", "-f", demuxer]
        if demuxer == "mov":
            command += ["-enable_drefs", "0", "-use_absolute_path", "0"]
        command += ["-i", str(path.resolve()), "-map", "0:a:0", "-vn", "-sn", "-dn",
                    "-t", str(max_seconds + 0.5), "-ac", "1", "-ar", str(RATE),
                    "-sample_fmt", "s16", "-f", "s16le", str(pcm)]
        try:
            result = subprocess.run(command, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=180, check=False)
        except subprocess.TimeoutExpired as exc:
            raise AudioError("Audio decoding timed out.") from exc
        if result.returncode or not pcm.exists() or not pcm.stat().st_size:
            raise AudioError("The container has no readable audio track.")
        if pcm.stat().st_size > round(max_seconds * RATE * 2):
            raise AudioError("The decoded recording exceeds the duration limit.")
        return np.fromfile(pcm, dtype="<i2").astype(np.float32) / 32768

def rms(values: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(values)))) if len(values) else 0.0

def is_silent(values: np.ndarray, threshold: float = 0.001) -> bool:
    centered = values - np.mean(values) if len(values) else values
    return all(rms(centered[i:i + 1600]) < threshold for i in range(0, len(centered), 1600))

def spectral_denoise(values: np.ndarray) -> np.ndarray:
    """Estimate stationary noise from the quietest frames with a conservative gain floor."""
    from numpy.lib.stride_tricks import sliding_window_view
    size, hop, block = 512, 256, 512
    if len(values) < size * 4:
        return values
    padded = np.pad(values, (hop, size))
    frames = sliding_window_view(padded, size)[::hop]
    window = np.hanning(size)
    step = max(1, len(frames) // 2000)
    sampled = np.abs(np.fft.rfft(frames[::step] * window, axis=1))
    quiet = sampled[np.sum(sampled ** 2, axis=1) <= np.quantile(np.sum(sampled ** 2, axis=1), 0.20)]
    noise = np.median(quiet, axis=0)
    output = np.zeros_like(padded)
    weights = np.zeros_like(padded)
    for offset in range(0, len(frames), block):
        spectra = np.fft.rfft(frames[offset:offset + block] * window, axis=1)
        mask = np.clip(1 - 1.4 * noise / (np.abs(spectra) + 1e-8), 0.25, 1)
        filtered = np.fft.irfft(spectra * mask, n=size, axis=1) * window
        for j, frame in enumerate(filtered, offset):
            start = j * hop
            output[start:start + size] += frame
            weights[start:start + size] += window ** 2
    return (output / np.maximum(weights, 1e-6))[hop:hop + len(values)]

def prepare(values: np.ndarray, denoise: bool = False) -> np.ndarray:
    if not len(values):
        return values
    values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
    values = values - np.mean(values)
    if is_silent(values):
        return np.zeros_like(values)
    if denoise:
        values = spectral_denoise(values)
    peak = float(np.max(np.abs(values)))
    gain = min(4.0, 0.95 / peak, 0.10 / max(rms(values), 1e-8)) if peak else 1
    return (values * gain).astype(np.float32)

@dataclass(frozen=True)
class Chunk:
    start: int
    stop: int
    keep_start: int
    keep_stop: int

def chunks(samples: int, seconds: int = 24, overlap: int = 4):
    width, context = int(seconds * RATE), int(overlap * RATE)
    if not 0 <= 2 * context < width:
        raise ValueError("Overlap must be less than half the chunk width.")
    stop = 0
    while stop < samples:
        start = max(0, stop - context)
        end = min(samples, start + width)
        keep_end = samples if end == samples else end - context
        yield Chunk(start, end, stop, keep_end)
        stop = keep_end

def log_mel(values: np.ndarray) -> np.ndarray:
    """Whisper-compatible log-Mel features. Used by the training processor and EDA."""
    from faster_whisper.feature_extractor import FeatureExtractor
    return FeatureExtractor()(values)

def augment(values: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Seeded mild speed perturbation, synthetic noise and room echo, and time masking."""
    speed = float(rng.choice([0.94, 1.0, 1.06]))
    positions = np.arange(0, len(values), speed)
    values = np.interp(positions, np.arange(len(values)), values).astype(np.float32)
    if not len(values):
        return values
    delay = int(rng.integers(180, 1100))
    if delay < len(values):
        values[delay:] += values[:-delay] * rng.uniform(0.03, 0.18)
    if rng.random() < 0.6:
        values += rng.normal(0, rms(values) * 10 ** (-rng.uniform(18, 32) / 20), len(values))
    if len(values) > 640 and rng.random() < 0.35:
        start = int(rng.integers(0, len(values) - 640))
        values[start:start + 640] = 0
    return np.clip(values, -1, 1)

