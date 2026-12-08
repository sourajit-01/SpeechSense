"""Acquire bounded subsets from the original Google FLEURS audio and annotations."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import tarfile
from urllib.request import urlopen
import av

from ml.data.manifest import validate, summarize

REVISION = "e8902c08388808c03401f633b045795dfca3bfa4"
ROOT = f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/data"
LANGUAGES = {"en": "en_us", "hi": "hi_in", "bn": "bn_in", "ta": "ta_in",
             "te": "te_in", "mr": "mr_in", "gu": "gu_in", "kn": "kn_in", "ml": "ml_in",
             "pa": "pa_in", "ur": "ur_pk", "es": "es_419", "fr": "fr_fr", "de": "de_de", "ja": "ja_jp"}
OFFICIAL = {"train": "train", "validation": "dev", "test": "test"}

def subset(out: Path, language: str, split: str, count: int):
    code, original = LANGUAGES[language], OFFICIAL[split]
    base = f"{ROOT}/{code}"
    with urlopen(f"{base}/{original}.tsv", timeout=60) as response:
        table = csv.reader(io.StringIO(response.read().decode("utf-8")), delimiter="\t")
        lookup = {row[1]: row for row in table if len(row) >= 5}
    if not lookup:
        raise ValueError(f"Empty source metadata for {language}/{split}.")
    directory = out / "audio" / language / split
    directory.mkdir(parents=True, exist_ok=True)
    results, sentences = [], set()
    archive_url = f"{base}/audio/{original}.tar.gz"
    with urlopen(archive_url, timeout=120) as response, tarfile.open(fileobj=response, mode="r|gz") as archive:
        for entry in archive:
            name = PurePosixPath(entry.name).name
            if not entry.isfile() or name not in lookup or entry.size > 10_000_000:
                continue
            sentence, _, raw, normalized, _ = lookup[name][:5]
            if sentence in sentences:
                continue
            with archive.extractfile(entry) as item:
                audio = item.read()
            with av.open(io.BytesIO(audio), format="wav") as reader:
                track = reader.streams.audio[0]
                duration = float(track.duration * track.time_base)
            if not 1 <= duration <= 25:
                continue
            file = directory / name
            file.write_bytes(audio)
            sentences.add(sentence)
            results.append({"id": f"fleurs-{language}-{split}-{file.stem}",
                            "audio": file.relative_to(out).as_posix(), "duration": round(duration, 5),
                            "text": raw or normalized, "language": language, "speaker_id": None,
                            "source": "google/fleurs", "source_revision": REVISION, "source_archive": archive_url,
                            "license": "CC-BY-4.0", "split": split, "sentence_id": sentence,
                            "condition": "read speech", "accent": None, "noise": None, "code_switch": None,
                            "sha256": sha256(audio).hexdigest()})
            if len(results) == count:
                break
    if len(results) != count:
        raise ValueError(f"Only {len(results)} valid clips available for {language}/{split}.")
    print(f"Acquired {len(results)} clips for {language}/{split}.", flush=True)
    return results

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/fleurs"))
    parser.add_argument("--languages", nargs="+", choices=LANGUAGES, default=["en", "hi", "bn"])
    parser.add_argument("--train", type=int, default=12)
    parser.add_argument("--validation", type=int, default=3)
    parser.add_argument("--test", type=int, default=6)
    args = parser.parse_args()
    tasks = [(lang, split, getattr(args, split)) for lang in dict.fromkeys(args.languages) for split in OFFICIAL
             if getattr(args, split) > 0]
    if not tasks:
        parser.error("Select at least one split with a positive size.")
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as executor:
        futures = [executor.submit(subset, args.out, *task) for task in tasks]
        for future in futures:
            rows.extend(future.result())
    manifest = args.out / "manifest.jsonl"
    temporary = manifest.with_suffix(".part")
    temporary.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    verified = validate(temporary, True)
    temporary.replace(manifest)
    print(json.dumps(summarize(verified), indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()

