"""Acquire a bounded test sample from the openly hosted MUCS Hinglish conversion."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from ml.data.manifest import validate
from ml.preprocessing.audio import RATE, decode

DATASET = "dianavdavidson/MUCS-Hinglish"
UPSTREAM = "https://openslr.org/104"

def fetch(url, max_bytes):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=18) as response:
                return response.read(max_bytes)
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            sleep(0.5 * (attempt + 1))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--count", type=int, default=8)
    args = p.parse_args()
    if not 1 <= args.count <= 30:
        p.error("Choose a count from one to 30.")
    args.output.mkdir(parents=True, exist_ok=True)
    results, seen, speakers = [], set(), Counter()
    for offset in range(0, 500, 20):
        query = urlencode({"dataset": DATASET, "config": "default", "split": "test", "offset": offset, "length": 20})
        rows = json.loads(fetch("https://datasets-server.huggingface.co/rows?" + query, 2 * 1024 * 1024))["rows"]
        for item in rows:
            source = item["row"]
            uid, text = str(source["segment_id"]), source["transcript"]
            speaker = source.get("speaker_id")
            if uid in seen or (speaker is not None and speakers[speaker] >= 2):
                continue
            if not re.search(r"[A-Za-z]", text) or not re.search(r"[\u0904-\u0939]", text):
                continue
            asset = source["audio"][0]
            if urlsplit(asset["src"]).scheme != "https":
                raise ValueError("A dataset audio URL must use HTTPS.")
            path = args.output / (re.sub(r"[^A-Za-z0-9_.-]", "_", uid) + ".wav")
            content = fetch(asset["src"], 4 * 1024 * 1024 + 1)
            if len(content) > 4 * 1024 * 1024:
                continue
            path.write_bytes(content)
            duration = len(decode(path, max_seconds=30)) / RATE
            if not 1 <= duration <= 25:
                continue
            results.append({"id": "mucs-hi-" + uid, "audio": path.name, "duration": duration,
                            "text": text, "language": "hi", "speaker_id": speaker, "source": "mucs2021/slr104",
                            "source_url": UPSTREAM, "distribution": DATASET, "distribution_row": item["row_idx"],
                            "license": "CC-BY-SA-4.0", "split": "test", "code_switch": "Hinglish",
                            "condition": "technical tutorial", "accent": None, "noise": None,
                            "sha256": sha256(content).hexdigest()})
            seen.add(uid)
            speakers[speaker] += 1
            if len(results) == args.count:
                break
        if len(results) == args.count:
            break
    if len(results) != args.count:
        p.error(f"Found only {len(results)} eligible clips.")
    manifest = args.output / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in results), encoding="utf-8")
    validate(manifest, True)
    print(f"Acquired {len(results)} mixed-script MUCS test clips.")

if __name__ == "__main__":
    main()

