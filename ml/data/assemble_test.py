"""Assemble complete public test manifests for a paired batch comparison."""
import argparse
import json
import os
from pathlib import Path
import shutil

from ml.data.manifest import digest, validate

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    clips = args.out / "audio"
    clips.mkdir(parents=True, exist_ok=True)
    rows, seen = [], set()
    for manifest in args.manifests:
        for row in validate(manifest, True):
            if row["split"] != "test" or row["id"] in seen:
                continue
            seen.add(row["id"])
            source = Path(row.pop("path"))
            target = clips / f"{len(rows) + 1:04d}{source.suffix}"
            if target.exists():
                if digest(target) != row["sha256"]:
                    raise ValueError("Use a clean output directory when changing the test sample.")
            else:
                try:
                    os.link(source, target)
                except OSError:
                    shutil.copyfile(source, target)
            rows.append({**row, "audio": target.relative_to(args.out).as_posix()})
    output = args.out / "manifest.jsonl"
    output.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    validate(output, True)
    print(f"Prepared {len(rows)} unique held-out recordings.")

if __name__ == "__main__":
    main()

