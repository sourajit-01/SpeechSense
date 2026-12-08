"""Optional local translation and diarization."""
from functools import lru_cache
import os
from pathlib import Path

TRANSLATION = "mydubber-org/m2m100-418M-ct2-int8"
TRANSLATION_REVISION = "71ff251591f41fa743595db5577a144460d77296"
M2M_LANGUAGES = frozenset(
    "af am ar ast az ba be bg bn br bs ca ceb cs cy da de el en es et fa ff fi fr fy ga gd gl gu "
    "ha he hi hr ht hu hy id ig ilo is it ja jv ka kk km kn ko lb lg ln lo lt lv mg mk ml mn mr ms my "
    "ne nl no ns oc or pa pl ps pt ro ru sd si sk sl so sq sr ss su sv sw ta th tl tn tr uk ur uz vi "
    "wo xh yi yo zh zu".split()
)

@lru_cache(maxsize=1)
def translator():
    import ctranslate2
    import sentencepiece
    from huggingface_hub import snapshot_download

    model = os.getenv("SPEECH_TRANSLATION_MODEL", TRANSLATION)
    if Path(model).is_dir():
        directory = Path(model)
    else:
        directory = Path(snapshot_download(
            model, local_files_only=os.getenv("SPEECH_OFFLINE") == "1",
            revision=TRANSLATION_REVISION if model == TRANSLATION else None,
            allow_patterns=["config.json", "model.bin", "*vocabulary.*", "sentencepiece.bpe.model"]))
    device = os.getenv("SPEECH_TRANSLATION_DEVICE", "cpu")
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(directory / "sentencepiece.bpe.model"))
    runtime = ctranslate2.Translator(str(directory), device=device, compute_type="int8",
                                   intra_threads=int(os.getenv("SPEECH_CPU_THREADS", "4")))
    return tokenizer, runtime

def translate(segments: list[dict], target: str, fallback: str | None = None) -> list[dict]:
    if target not in M2M_LANGUAGES:
        raise ValueError("This translation model does not support the requested target language.")
    sources = [segment.get("language") or fallback for segment in segments]
    if any(language not in M2M_LANGUAGES for language in sources):
        raise ValueError("Set a supported source language before translating these segments.")
    if not segments:
        return []
    tokenizer, model = translator()
    pieces = [([segment["text"]] if source == target else []) for source, segment in zip(sources, segments)]
    feeds, locations = [], []
    for index, (segment, source) in enumerate(zip(segments, sources)):
        if source == target:
            continue
        tokens = tokenizer.encode(segment["text"], out_type=str)
        for start in range(0, len(tokens), 350):
            feeds.append([f"__{source}__", *tokens[start:start + 350], "</s>"])
            locations.append(index)
    for start in range(0, len(feeds), 8):
        batch = feeds[start:start + 8]
        decoded = model.translate_batch(batch, target_prefix=[[f"__{target}__"]] * len(batch),
                                        beam_size=4, max_decoding_length=512)
        for index, output in zip(locations[start:start + 8], decoded):
            tokens = output.hypotheses[0]
            if tokens and tokens[0] == f"__{target}__":
                tokens = tokens[1:]
            pieces[index].append(tokenizer.decode(tokens))
    return [{**segment, "text": " ".join(text), "language": target} for segment, text in zip(segments, pieces)]

@lru_cache(maxsize=1)
def diarizer():
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    from pyannote.audio import Pipeline
    import torch
    identifier = os.getenv("SPEECH_DIARIZATION_MODEL", "pyannote/speaker-diarization-community-1")
    pipeline = Pipeline.from_pretrained(identifier, token=os.getenv("HF_TOKEN"))
    return pipeline.to(torch.device(os.getenv("SPEECH_DIARIZATION_DEVICE", "cpu")))

def diarize(values, segments: list[dict]):
    import torch
    from ml.preprocessing.audio import RATE
    result = diarizer()({"waveform": torch.from_numpy(values)[None, :], "sample_rate": RATE})
    turns = [*result.speaker_diarization]
    exclusive = [*result.exclusive_speaker_diarization]
    labels = {}
    timeline = []
    for turn, speaker in sorted(turns, key=lambda item: item[0].start):
        label = labels.setdefault(speaker, f"Speaker {len(labels) + 1}")
        timeline.append({"start": round(turn.start, 3), "end": round(turn.end, 3), "speaker": label})
    for segment in segments:
        overlaps = [(max(0, min(segment["end"], t.end) - max(segment["start"], t.start)), name)
                    for t, name in exclusive]
        overlap, name = max(overlaps, default=(0, ""))
        segment["speaker"] = labels.get(name) if overlap else None
    return timeline
