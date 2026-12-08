"""Run two validation-selected learning rates without inspecting the test split."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from ml.configs.models import WHISPER

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--base", default=WHISPER)
    p.add_argument("--rates", nargs="+", type=float, default=[0.0002, 0.0004])
    p.add_argument("--tracking-uri")
    args = p.parse_args()
    if any(rate <= 0 for rate in args.rates):
        p.error("Every rate must be positive.")
    results = []
    for rate in dict.fromkeys(args.rates):
        out = args.out / f"lr-{rate:g}"
        command = [sys.executable, "-m", "ml.training.train", str(args.manifest), "--output", str(out),
                   "--base", args.base, "--lr", str(rate)]
        if args.tracking_uri:
            command += ["--tracking-uri", args.tracking_uri]
        subprocess.run(command, check=True)
        report = json.loads((out / "training.json").read_text(encoding="utf-8"))
        results.append({"learning_rate": rate, "validation_loss": report["best_validation_loss"],
                        "relative_adapter": f"{out.name}/best"})
    chosen = min(results, key=lambda trial: trial["validation_loss"])
    (args.out / "selection.json").write_text(json.dumps({"trials": results, "selected": chosen}, indent=2), encoding="utf-8")
    print("Selected " + chosen["relative_adapter"])

if __name__ == "__main__":
    main()

