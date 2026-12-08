"""Create aligned M2M100 evaluation pairs from FLEURS test-sentence IDs."""
import argparse
import csv
import io
import json
from pathlib import Path
from urllib.request import urlopen

from ml.data.acquire import LANGUAGES, ROOT
from ml.data.manifest import validate

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", nargs="+", choices=LANGUAGES, default=["en", "hi", "bn"])
    args = parser.parse_args()
    references = {}
    for language in args.target:
        with urlopen(f"{ROOT}/{LANGUAGES[language]}/test.tsv", timeout=40) as response:
            metadata = csv.reader(io.StringIO(response.read().decode("utf-8")), delimiter="\t")
            references[language] = {row[0]: row[2] for row in metadata if len(row) >= 4 and row[2]}
    rows = []
    for row in validate(args.manifest):
        if row["split"] != "test" or "sentence_id" not in row:
            continue
        for target, table in references.items():
            if target != row["language"] and (reference := table.get(row["sentence_id"])):
                rows.append({"id": row["id"], "source": row["text"], "source_language": row["language"],
                             "target": target, "reference": reference, "license": "CC-BY-4.0",
                             "source_dataset": "google/fleurs"})
    if not rows:
        parser.error("No paired held-out references were found.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print(f"Aligned {len(rows)} source/target pairs.")

if __name__ == "__main__":
    main()

