"""Measure held-out ASR and language ID with inspectable per-record predictions."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import threading
from time import perf_counter

import jiwer
import numpy as np
import psutil

from ml.configs.models import CT2_REVISION, CT2_WHISPER, WHISPER, WHISPER_REVISION, WAV2VEC, WAV2VEC_REVISION
from ml.data.manifest import normalize, validate
from ml.preprocessing.audio import RATE, decode, prepare

def aggregate(records):
    references = [normalize(row["reference"]) for row in records]
    hypotheses = [normalize(row["hypothesis"]) for row in records]
    words = jiwer.process_words(references, hypotheses)
    chars = jiwer.process_characters(references, hypotheses)
    lid = [r for r in records if r["lid_applicable"] and not r.get("code_switch")]
    substitutions, deletions, insertions = Counter(), Counter(), Counter()
    for ref, hyp, operations in zip(words.references, words.hypotheses, words.alignments):
        for operation in operations:
            original = ref[operation.ref_start_idx:operation.ref_end_idx]
            guessed = hyp[operation.hyp_start_idx:operation.hyp_end_idx]
            if operation.type == "substitute":
                substitutions[(" ".join(original), " ".join(guessed))] += 1
            elif operation.type == "delete":
                deletions.update(original)
            elif operation.type == "insert":
                insertions.update(guessed)
    seconds = sum(row["duration"] for row in records)
    return {
        "utterances": len(records), "audio_seconds": round(seconds, 3), "wer": words.wer, "cer": chars.cer,
        "substitutions": words.substitutions, "deletions": words.deletions, "insertions": words.insertions,
        "lid_accuracy": sum(r["detected_language"] == r["language"] for r in lid) / len(lid) if lid else None,
        "lid_samples": len(lid), "p50_seconds": float(np.quantile([r["elapsed_s"] for r in records], 0.5)),
        "p95_seconds": float(np.quantile([r["elapsed_s"] for r in records], 0.95)),
        "rtf": sum(row["elapsed_s"] for row in records) / seconds,
        "top_substitutions": [{"reference": ref, "hypothesis": hyp, "count": count}
                              for (ref, hyp), count in substitutions.most_common(12)],
        "top_deletions": deletions.most_common(12), "top_insertions": insertions.most_common(12),
    }

def predictor(args):
    if args.engine == "baseline":
        from huggingface_hub import snapshot_download
        from ml.inference.asr import model_for, transcribe
        if args.model:
            name = args.model
        else:
            name = snapshot_download(CT2_WHISPER, revision=CT2_REVISION, local_files_only=args.offline,
                                     allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*"])
        model_for(name, args.device, "int8" if args.device == "cpu" else "float16")
        def predict(values):
            result = transcribe(values, identifier=name, device=args.device, denoise=args.denoise,
                                compute="int8" if args.device == "cpu" else "float16")
            return " ".join(segment["text"] for segment in result["segments"]), result["language"]
        return predict, CT2_WHISPER if not args.model or Path(args.model).is_dir() else args.model, CT2_REVISION

    import torch
    torch.set_num_threads(args.threads)
    if args.engine == "wav2vec":
        from transformers import AutoModelForCTC, AutoProcessor
        name = args.model or WAV2VEC
        options = {"local_files_only": args.offline, "revision": WAV2VEC_REVISION if not args.model else None}
        processor = AutoProcessor.from_pretrained(name, **options)
        model = AutoModelForCTC.from_pretrained(name, use_safetensors=True, **options).to(args.device).eval()
        def predict(values):
            inputs = processor(prepare(values), sampling_rate=RATE, return_tensors="pt").to(args.device)
            with torch.inference_mode():
                token = model(**inputs).logits.argmax(dim=-1)
            return processor.batch_decode(token)[0], None
        return predict, WAV2VEC, WAV2VEC_REVISION

    from peft import PeftModel
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    if args.engine == "adapted" and not args.adapter:
        raise ValueError("Adapted evaluation requires --adapter PATH.")
    name = args.model or WHISPER
    options = {"local_files_only": args.offline, "revision": WHISPER_REVISION if not args.model else None}
    processor = WhisperProcessor.from_pretrained(name, **options)
    base = WhisperForConditionalGeneration.from_pretrained(name, use_safetensors=True, **options)
    model = (PeftModel.from_pretrained(base, args.adapter).merge_and_unload() if args.engine == "adapted" else base)
    model = model.to(args.device).eval()
    model.generation_config.language = None
    model.generation_config.task = "transcribe"
    model.generation_config.forced_decoder_ids = None
    codes = {token_id: token[2:-2] for token, token_id in model.generation_config.lang_to_id.items()}
    def predict(values):
        inputs = processor.feature_extractor(prepare(values), sampling_rate=RATE, return_tensors="pt",
                                             return_attention_mask=True).to(args.device)
        with torch.inference_mode():
            encoding = model.get_encoder()(inputs.input_features, return_dict=True)
            language = codes.get(int(model.detect_language(encoder_outputs=encoding)[0]))
            ids = model.generate(encoder_outputs=encoding, attention_mask=inputs.attention_mask,
                                 language=language, max_new_tokens=224, num_beams=3)
        return processor.batch_decode(ids, skip_special_tokens=True)[0], language
    return predict, "Whisper tiny decoder LoRA" if args.engine == "adapted" else WHISPER, WHISPER_REVISION

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--engine", choices=["baseline", "wav2vec", "hf-baseline", "adapted"], default="baseline")
    parser.add_argument("--adapter")
    parser.add_argument("--model")
    parser.add_argument("--model-label", help="Attribution for a specific checkpoint supplied via --model.")
    parser.add_argument("--model-revision", help="Pinned upstream revision for that checkpoint, if available.")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--noise-snr", type=float, help="Add reproducible white noise at this SNR in dB.")
    parser.add_argument("--denoise", action="store_true", help="Apply spectral denoising to the CTranslate2 baseline.")
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("--threads must be positive")
    os.environ["SPEECH_CPU_THREADS"] = str(args.threads)
    if args.offline:
        os.environ["SPEECH_OFFLINE"] = "1"
    rows = [r for r in validate(args.manifest, True) if r["split"] == "test"
            and (args.engine != "wav2vec" or r["language"] == "en")]
    if not rows:
        parser.error("No held-out rows for this model.")
    process = psutil.Process()
    maximum = [process.memory_info().rss]
    done = threading.Event()
    def rss():
        while not done.wait(0.02):
            maximum[0] = max(maximum[0], process.memory_info().rss)
    observer = threading.Thread(target=rss, daemon=True)
    observer.start()
    outputs = []
    try:
        load_start = perf_counter()
        predict, model, revision = predictor(args)
        model_load = perf_counter() - load_start
        predict(decode(Path(rows[0]["path"]), 30))
        if args.device.startswith("cuda") and args.engine != "baseline":
            import torch
            torch.cuda.reset_peak_memory_stats(args.device)
        rng = np.random.default_rng(17)
        for row in rows:
            started = perf_counter()
            samples = decode(Path(row["path"]), 30)
            if args.noise_snr is not None:
                scale = np.sqrt(np.mean(samples ** 2)) * 10 ** (-args.noise_snr / 20)
                samples = np.clip(samples + rng.normal(0, scale, len(samples)), -1, 1).astype(np.float32)
            text, language = predict(samples)
            result = {"id": row["id"], "reference": row["text"], "hypothesis": text,
                      "language": row["language"], "detected_language": language,
                      "lid_applicable": args.engine != "wav2vec", "duration": len(samples) / RATE,
                      "condition": row.get("condition"), "accent": row.get("accent"),
                      "noise": (f"white noise at {args.noise_snr:g} dB" if args.noise_snr is not None else row.get("noise")),
                      "code_switch": row.get("code_switch"), "elapsed_s": perf_counter() - started}
            outputs.append(result)
            print(f"{row['id']}: {result['elapsed_s']:.3f} s ({language or 'und'})", flush=True)
        gpu = (torch.cuda.max_memory_allocated(args.device) / 2**20
               if args.device.startswith("cuda") and args.engine != "baseline" else None)
    finally:
        done.set()
        observer.join()
    groups = defaultdict(list)
    for row in outputs:
        groups["all"].append(row)
        groups["language/" + row["language"]].append(row)
        label = {"en": "English", "hi": "Hindi", "bn": "Bengali"}.get(row["language"], row["language"])
        groups["cohort/" + (row["code_switch"] or label)].append(row)
        groups["duration/" + ("under 5s" if row["duration"] < 5 else "5-15s" if row["duration"] < 15 else "15s+")].append(row)
        for field in ("condition", "accent", "noise", "code_switch"):
            if row.get(field):
                groups[f"{field}/{row[field]}"].append(row)
    report = {"model": args.model_label or model, "revision": args.model_revision or revision,
              "engine": args.engine, "device": args.device,
              "platform": platform.platform(), "threads": args.threads, "model_load_seconds": model_load,
              "denoise": args.denoise, "synthetic_noise_snr_db": args.noise_snr,
              "peak_process_rss_mib": maximum[0] / 2**20, "peak_gpu_allocation_mib": gpu,
              "manifest_sha256": sha256(args.manifest.read_bytes()).hexdigest(),
              "metrics": {group: aggregate(values) for group, values in groups.items()}, "records": outputs}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["metrics"]["all"]))

if __name__ == "__main__":
    main()

