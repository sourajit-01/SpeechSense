"""Prepare a small test subset from the two official OpenSLR 104 test archives."""
from collections import defaultdict
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import random
import re
import tarfile
import wave

from ml.data.manifest import validate

SOURCE = "https://openslr.org/104"
NAMES = {"hi": ("Hindi", "Hinglish", re.compile(r"[\u0904-\u0939]")),
         "bn": ("Bengali", "Benglish", re.compile(r"[\u0985-\u09b9]"))}

def fields(archive, files, name):
    matches = files.get(name, [])
    texts = {}
    for file in matches:
        with archive.extractfile(file) as body:
            for line in body.read().decode("utf-8-sig").splitlines():
                parts = line.strip().split(maxsplit=1)
                if len(parts) == 2:
                    texts[parts[0]] = parts[1].strip()
    return texts

def sample(path, output, language, limit, seed):
    original, label, script = NAMES[language]
    with tarfile.open(path, "r:gz") as archive:
        metadata, audio = defaultdict(list), {}
        for member in archive:
            if not member.isfile():
                continue
            name = PurePosixPath(member.name)
            if name.suffix.casefold() == ".wav":
                audio[name.stem] = member
            elif name.name in {"text", "text.txt", "segments", "segments.txt", "utt2spk", "utt2spk.txt", "wav.scp"}:
                metadata[name.name].append(member)
        texts = fields(archive, metadata, "text") | fields(archive, metadata, "text.txt")
        times = fields(archive, metadata, "segments") | fields(archive, metadata, "segments.txt")
        speakers = fields(archive, metadata, "utt2spk") | fields(archive, metadata, "utt2spk.txt")
        wav_paths = fields(archive, metadata, "wav.scp")
        if not times or not texts:
            raise ValueError(f"The {label} archive must include the Kaldi text and segments files.")
        clips = []
        for utterance, text in sorted(texts.items()):
            if not script.search(text) or not re.search(r"[A-Za-z]", text):
                continue
            parts = times.get(utterance, "").split()
            if len(parts) != 3:
                continue
            recording = parts[0]
            start, end = map(float, parts[1:])
            if not 1 <= end - start <= 25:
                continue
            lookup = PurePosixPath(recording).stem
            if lookup not in audio:
                paths = re.findall(r"[^\s/|]+\.wav", wav_paths.get(recording, ""), re.I)
                lookup = PurePosixPath(paths[0]).stem if paths else lookup
            if lookup in audio:
                clips.append((utterance, text, lookup, start, end))
        rng = random.Random(seed)
        rng.shuffle(clips)
        selected, per_source = [], defaultdict(int)
        for clip in clips:
            speaker = speakers.get(clip[0], clip[2])
            if per_source[speaker] < 2:
                selected.append(clip)
                per_source[speaker] += 1
            if len(selected) == limit:
                break
        if len(selected) < limit:
            raise ValueError(f"Found only {len(selected)} eligible mixed-script samples for {label}.")

        out = output / language
        out.mkdir(parents=True, exist_ok=True)
        rows = []
        grouped = defaultdict(list)
        for clip in selected:
            grouped[clip[2]].append(clip)
        for source in sorted(grouped, key=lambda key: audio[key].offset):
            with archive.extractfile(audio[source]) as handle:
                recording = io.BytesIO(handle.read())
            with wave.open(recording, "rb") as reader:
                for utt, text, _, start, end in grouped[source]:
                    rate = reader.getframerate()
                    left, right = round(start * rate), min(round(end * rate), reader.getnframes())
                    if right <= left:
                        raise ValueError("A segment timestamp is outside its source recording.")
                    reader.setpos(left)
                    payload = reader.readframes(right - left)
                    name = re.sub(r"[^A-Za-z0-9_.-]", "_", utt)
                    file = out / (name + ".wav")
                    with wave.open(str(file), "wb") as writer:
                        writer.setparams(reader.getparams())
                        writer.writeframes(payload)
                    rows.append({"id": f"mucs-{language}-{utt}", "audio": file.relative_to(output).as_posix(),
                                 "text": text, "speaker_id": speakers.get(utt), "language": language, "split": "test",
                                 "source": "mucs2021/slr104", "source_url": SOURCE,
                                 "source_archive": original + "-English_test.tar.gz",
                                 "license": "CC-BY-SA-4.0", "code_switch": label, "condition": "technical tutorial",
                                 "duration": (right - left) / rate, "accent": None, "noise": None,
                                 "sha256": sha256(file.read_bytes()).hexdigest()})
    return sorted(rows, key=lambda row: row["id"])

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hindi", type=Path, required=True, help="Original Hindi-English_test.tar.gz")
    p.add_argument("--bengali", type=Path, required=True, help="Original Bengali-English_test.tar.gz")
    p.add_argument("--out", type=Path, default=Path("data/mucs-test"))
    p.add_argument("--count", type=int, default=8, help="Number of clips per language pair.")
    p.add_argument("--seed", type=int, default=17)
    args = p.parse_args()
    if args.count < 1:
        p.error("Select a positive count.")
    rows = sample(args.hindi, args.out, "hi", args.count, args.seed)
    rows.extend(sample(args.bengali, args.out, "bn", args.count, args.seed))
    manifest = args.out / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    validate(manifest, True)
    print(f"Prepared {len(rows)} verified mixed-script test clips.")

if __name__ == "__main__":
    main()

