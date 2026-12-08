"""Join licensed FLEURS test utterances for a controlled between-utterance switch stress test."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import wave

import numpy as np

from ml.data.manifest import validate
from ml.preprocessing.audio import RATE, decode

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--count", type=int, default=4)
    args = p.parse_args()
    if args.count < 1:
        p.error("Select a positive count.")
    eligible = [row for row in validate(args.manifest, True) if row["split"] == "test"]
    english = [row for row in eligible if row["language"] == "en"]
    args.out.mkdir(parents=True, exist_ok=True)
    reports = []
    for language in ("hi", "bn"):
        other = [row for row in eligible if row["language"] == language]
        count = 0
        for left, right in zip(english, other):
            if left["duration"] + right["duration"] > 29.5 or left["text"] == right["text"]:
                continue
            parts = [left, right] if count % 2 == 0 else [right, left]
            pcm = np.concatenate((decode(Path(parts[0]["path"]), 30), np.zeros(RATE // 4, dtype=np.float32),
                                  decode(Path(parts[1]["path"]), 30)))
            identifier = f"fleurs-controlled-{language}-{count + 1:02}"
            audio = args.out / (identifier + ".wav")
            with wave.open(str(audio), "wb") as audio_file:
                audio_file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                audio_file.writeframes((np.clip(pcm, -1, 32767 / 32768) * 32768).astype("<i2").tobytes())
            reports.append({"id": identifier, "audio": audio.name, "duration": len(pcm) / RATE,
                            "text": " ".join(row["text"] for row in parts), "language": language, "speaker_id": None,
                            "source": "google/fleurs", "license": "CC-BY-4.0", "split": "test",
                            "code_switch": "Hindi–English" if language == "hi" else "Bengali–English",
                            "condition": "constructed between-utterance switch", "noise": None, "accent": None,
                            "component_ids": [row["id"] for row in parts],
                            "sha256": sha256(audio.read_bytes()).hexdigest()})
            count += 1
            if count == args.count:
                break
        if count != args.count:
            p.error(f"Insufficient FLEURS pairs for {language}.")
    manifest = args.out / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in reports), encoding="utf-8")
    validate(manifest, True)
    print(f"Prepared {len(reports)} constructed samples from public human recordings.")

if __name__ == "__main__":
    main()

