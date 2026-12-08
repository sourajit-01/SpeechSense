"""Select natural Bengali–English test clips from the authors' CoSTA release."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import html
import io
import json
from pathlib import Path
import random
import re
import wave

from ml.data.hinglish import fetch
from ml.data.manifest import validate


FOLDER = "1ntsOmh9QYLzFVODSI3llHxxdDmEAGIBE"
TRANSCRIPTS = "1ezdPrRPz7L1FdZv8ctD8yww9x77EzoGO"
SOURCE = "https://github.com/csalt-research/CoSTA"
AUDIO_ENTRY = re.compile(
    r'href="https://drive\.google\.com/file/d/([\w-]+)/[^"]*"'
    r'(?:(?!</a>).)*?<div class="flip-entry-title">([^<]+)</div>',
    re.DOTALL,
)


def download_url(identifier):
    return f"https://drive.google.com/uc?export=download&id={identifier}"


def load_clip(row, files, output):
    name = row["wavfile_snippet"]
    identifier = files[name]
    payload = fetch(download_url(identifier), max_bytes=8_000_000)
    with wave.open(io.BytesIO(payload)) as audio:
        duration = round(audio.getnframes() / audio.getframerate(), 3)
    if not 0 < duration <= 30:
        raise ValueError(f"Unexpected duration for {name}: {duration} seconds")
    target = output / name
    target.write_bytes(payload)
    return {
        "id": f"costa-bn-{target.stem}", "audio": name, "duration": duration,
        "language": "bn", "text": " ".join(row["modified_normalized_transcript"].split()),
        "split": "test", "source": SOURCE, "license": "CC-BY-4.0",
        "source_audio": download_url(identifier), "speaker_id": None,
        "condition": "CoSTA natural speech", "code_switch": "Bengali–English",
        "sha256": sha256(payload).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--count", type=int, default=12)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be positive")
    args.out.mkdir(parents=True, exist_ok=True)
    listing = fetch(f"https://drive.google.com/embeddedfolderview?id={FOLDER}", max_bytes=2_000_000)
    files = {html.unescape(name): identifier for identifier, name in AUDIO_ENTRY.findall(listing.decode("utf-8"))}
    transcript = fetch(download_url(TRANSCRIPTS), max_bytes=2_000_000).decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(transcript)))
    random.Random(17).shuffle(rows)
    chosen, sessions = [], set()
    for row in rows:
        name = row["wavfile_snippet"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.wav", name):
            continue
        text = row["modified_normalized_transcript"]
        session = name.split("_", 1)[0]
        if (name not in files or session in sessions or not re.search(r"[\u0980-\u09FF]", text)
            or len(re.findall(r"[A-Za-z]{2,}", text)) < 2):
            continue
        chosen.append(row)
        sessions.add(session)
        if len(chosen) == args.count:
            break
    if len(chosen) < args.count:
        raise ValueError(f"Only {len(chosen)} available clips matched the selection criteria.")
    with ThreadPoolExecutor(max_workers=4) as executor:
        records = list(executor.map(lambda row: load_clip(row, files, args.out), chosen))
    manifest = args.out / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf-8")
    validate(manifest, True)
    print(f"Prepared {len(records)} natural Bengali–English clips in {manifest}")


if __name__ == "__main__":
    main()
