"""Adapt Whisper tiny with decoder LoRA using independently held-out FLEURS audio."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
from hashlib import sha256
import time

import numpy as np

from ml.configs.models import WHISPER, WHISPER_REVISION
from ml.data.manifest import summarize, validate
from ml.preprocessing.audio import RATE, augment, decode, prepare

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base", default=WHISPER)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--batch", type=int, default=2)
    parser.add_argument("--accumulate", type=int, default=2)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=8)
    parser.add_argument("--patience", type=int, default=2)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--tracking-uri")
    parser.add_argument("--experiment", default="speechsense-whisper-lora")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--no-augment", action="store_true")
    args = parser.parse_args()
    if min(args.epochs, args.batch, args.accumulate, args.rank, args.patience, args.threads) < 1 or args.lr <= 0:
        parser.error("Epochs, batch size, accumulation, rank, patience, threads and learning rate must be positive.")

    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import WhisperForConditionalGeneration, WhisperProcessor, get_linear_schedule_with_warmup

    torch.set_num_threads(args.threads)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    device = torch.device(("cuda" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device)
    dtype = torch.bfloat16 if device.type == "cuda" and torch.cuda.is_bf16_supported() else torch.float16
    scaler = torch.amp.GradScaler(device.type, enabled=device.type == "cuda" and dtype == torch.float16)
    args.output.mkdir(parents=True, exist_ok=True)
    rows = validate(args.manifest, True)
    train, dev = ([r for r in rows if r["split"] == name] for name in ("train", "validation"))
    if not train or not dev:
        parser.error("Training and validation splits must both have records.")
    files = {r["id"]: decode(Path(r["path"]), 30) for r in train + dev}
    revision = WHISPER_REVISION if args.base == WHISPER else None
    processor = WhisperProcessor.from_pretrained(args.base, revision=revision)
    base = WhisperForConditionalGeneration.from_pretrained(args.base, revision=revision, use_safetensors=True)
    base.generation_config.language = None
    base.generation_config.task = "transcribe"
    base.generation_config.forced_decoder_ids = None
    if args.resume:
        model = PeftModel.from_pretrained(base, args.output / "last", is_trainable=True)
    else:
        model = get_peft_model(base, LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.05,
                                               target_modules=r".*decoder.*\.(q_proj|v_proj)"))
    model.to(device)
    trainable, total = model.get_nb_trainable_parameters()
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=args.lr)
    per_epoch = (len(train) + args.batch * args.accumulate - 1) // (args.batch * args.accumulate)
    steps = args.epochs * per_epoch
    scheduler = get_linear_schedule_with_warmup(optimizer, min(10, max(0, steps // 10)), steps)
    best, stale, first_epoch, history = float("inf"), 0, 0, []
    fingerprint = sha256(args.manifest.read_bytes()).hexdigest()
    resume_key = {"manifest_sha256": fingerprint, "base": args.base, "seed": args.seed,
                  "lr": args.lr, "rank": args.rank, "batch": args.batch, "accumulate": args.accumulate,
                  "epochs": args.epochs, "augment": not args.no_augment}
    if args.resume:
        state = torch.load(args.output / "optimizer.pt", map_location=device, weights_only=True)
        if state["config"] != resume_key:
            parser.error("Resume requires the same manifest and training hyperparameters.")
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        scaler.load_state_dict(state["scaler"])
        best, stale, first_epoch, history = (state[k] for k in ("best", "stale", "epoch", "history"))

    def batch_for(records, rng=None):
        signals = []
        labels = []
        for row in records:
            signal = files[row["id"]]
            if rng is not None and not args.no_augment:
                signal = augment(signal, rng)
            signals.append(prepare(signal))
            token = processor.tokenizer
            token.set_prefix_tokens(language=row["language"], task="transcribe")
            labels.append(token(row["text"]).input_ids[1:])
        features = processor.feature_extractor(signals, sampling_rate=RATE,
                                               return_tensors="pt").input_features.to(device)
        padded = torch.full((len(labels), max(map(len, labels))), -100, dtype=torch.long, device=device)
        for index, ids in enumerate(labels):
            padded[index, :len(ids)] = torch.tensor(ids, device=device)
        return {"input_features": features, "labels": padded, "use_cache": False}

    tracking = None
    if args.tracking_uri:
        import mlflow
        tracking = mlflow
        tracking.set_tracking_uri(args.tracking_uri)
        tracking.set_experiment(args.experiment)
        tracking.start_run()
        tracking.log_params({**resume_key, "device": str(device), "trainable": trainable, "total": total})
    elapsed_start = time.perf_counter()
    try:
        for epoch in range(first_epoch, args.epochs):
            torch.manual_seed(args.seed + epoch)
            ordered = list(train)
            random.Random(args.seed + epoch).shuffle(ordered)
            rng = np.random.default_rng(args.seed + epoch)
            model.train()
            base.model.encoder.eval()
            epoch_losses = []
            step_size = args.batch * args.accumulate
            for start in range(0, len(ordered), step_size):
                optimizer.zero_grad(set_to_none=True)
                block = ordered[start:start + step_size]
                microbatches = [block[i:i + args.batch] for i in range(0, len(block), args.batch)]
                for micro in microbatches:
                    with torch.autocast(device_type=device.type, dtype=dtype, enabled=device.type == "cuda"):
                        loss = model(**batch_for(micro, rng)).loss
                    if not torch.isfinite(loss):
                        raise RuntimeError("Non-finite training loss.")
                    scaler.scale(loss / len(microbatches)).backward()
                    epoch_losses.append(float(loss.detach()))
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
                scheduler.step()
            model.eval()
            valid = []
            with torch.inference_mode():
                for start in range(0, len(dev), args.batch):
                    with torch.autocast(device_type=device.type, dtype=dtype, enabled=device.type == "cuda"):
                        loss = model(**batch_for(dev[start:start + args.batch])).loss
                    valid.append(float(loss))
            validation = float(np.mean(valid))
            if not np.isfinite(validation):
                raise RuntimeError("Non-finite validation loss.")
            metrics = {"epoch": epoch + 1, "train_loss": float(np.mean(epoch_losses)),
                       "validation_loss": validation, "lr": optimizer.param_groups[0]["lr"]}
            history.append(metrics)
            print(json.dumps(metrics), flush=True)
            if tracking:
                tracking.log_metrics({k: v for k, v in metrics.items() if k != "epoch"}, step=epoch + 1)
            if validation < best:
                best, stale = validation, 0
                model.save_pretrained(args.output / "best")
                processor.save_pretrained(args.output / "best")
            else:
                stale += 1
            model.save_pretrained(args.output / "last")
            temp = args.output / "optimizer.part"
            torch.save({"optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict(),
                        "scaler": scaler.state_dict(), "best": best, "stale": stale, "epoch": epoch + 1,
                        "history": history, "config": resume_key}, temp)
            temp.replace(args.output / "optimizer.pt")
            if stale >= args.patience:
                break
        report = {**resume_key, "name": "Whisper tiny decoder LoRA", "model_revision": revision or WHISPER_REVISION,
                  "data": summarize(rows), "device": str(device), "trainable_parameters": trainable,
                  "total_parameters": total, "best_validation_loss": best, "history": history,
                  "elapsed_seconds": round(time.perf_counter() - elapsed_start, 3)}
        (args.output / "training.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        if tracking:
            tracking.log_artifact(str(args.output / "training.json"))
            tracking.log_artifacts(str(args.output / "best"), artifact_path="adapter")
    finally:
        if tracking:
            tracking.end_run()

if __name__ == "__main__":
    main()

