"""JSONL manifests retain source, license, splits and audio integrity information."""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

SPLITS = {"train", "validation", "test"}
REQUIRED = {"id", "audio", "duration", "text", "language", "speaker_id", "source", "license", "split", "sha256"}

def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.casefold())
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())

def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return sha256(handle.read()).hexdigest()

def validate(path: Path, verify_audio: bool = False) -> list[dict]:
    rows, ids, hashes, speakers = [], set(), {}, {}
    with path.open(encoding="utf-8") as handle:
        for index, line in enumerate(handle, 1):
            row = json.loads(line)
            if not REQUIRED.issubset(row):
                raise ValueError(f"Line {index} is missing fields: {REQUIRED.difference(row)}")
            if not row["id"] or row["id"] in ids or row["split"] not in SPLITS:
                raise ValueError(f"Duplicate clip ID or unknown split on line {index}.")
            if (not normalize(row["text"]) or not 0 < float(row["duration"]) <= 30 or
                not row["license"] or not row["source"] or not re.fullmatch("[a-f0-9]{64}", row["sha256"])):
                raise ValueError(f"Invalid transcript, duration, attribution or checksum on line {index}.")
            split = row["split"]
            if hashes.setdefault(row["sha256"], split) != split:
                raise ValueError("Exact recording leaked across splits.")
            if row["speaker_id"] is not None:
                speaker = (row["source"], str(row["speaker_id"]))
                if speakers.setdefault(speaker, split) != split:
                    raise ValueError("Speaker leaked across splits.")
            audio = (path.parent / row["audio"]).resolve()
            if not audio.is_relative_to(path.parent.resolve()):
                raise ValueError("Audio path must stay inside the dataset directory.")
            if verify_audio and (not audio.is_file() or digest(audio) != row["sha256"]):
                raise ValueError(f"Missing audio or checksum mismatch on line {index}.")
            row["path"] = str(audio)
            rows.append(row)
            ids.add(row["id"])
    if not rows:
        raise ValueError("Manifest is empty.")
    return rows

def summarize(rows):
    grouped = defaultdict(lambda: {"count": 0, "seconds": 0.0, "speaker_ids_present": 0, "tokens": 0})
    for row in rows:
        tag = f"{row['language']}/{row['split']}"
        stat = grouped[tag]
        stat["count"] += 1
        stat["seconds"] += row["duration"]
        stat["speaker_ids_present"] += row["speaker_id"] is not None
        stat["tokens"] += len(normalize(row["text"]).split())
    return {key: {**value, "seconds": round(value["seconds"], 3)} for key, value in sorted(grouped.items())}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--verify-audio", action="store_true")
    args = parser.parse_args()
    print(json.dumps(summarize(validate(args.manifest, args.verify_audio)), indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()

