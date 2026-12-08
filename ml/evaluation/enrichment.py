"""Evaluate local MT from aligned text pairs or diarization from RTTM references."""
import argparse
import json
from pathlib import Path

from ml.inference.enrichment import TRANSLATION, TRANSLATION_REVISION, diarize, translate
from ml.preprocessing.audio import decode

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=["translation", "diarization"])
    p.add_argument("manifest", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--asr-report", type=Path)
    args = p.parse_args()
    rows = [json.loads(line) for line in args.manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        p.error("An annotated manifest is required.")
    if args.task == "translation":
        from collections import defaultdict
        from sacrebleu.metrics import BLEU, CHRF
        groups = defaultdict(list)
        hypotheses = None
        if args.asr_report:
            predictions = json.loads(args.asr_report.read_text(encoding="utf-8"))["records"]
            hypotheses = {row["id"]: row["hypothesis"] for row in predictions}
        for row in rows:
            if hypotheses is None or row["id"] in hypotheses:
                groups[(row["source_language"], row["target"])].append(row)
        report = {"model": TRANSLATION, "revision": TRANSLATION_REVISION,
                  "input": "ASR hypotheses" if hypotheses is not None else "reference transcripts", "directions": {}}
        for (source, target), examples in groups.items():
            inputs = [{"text": hypotheses[row["id"]] if hypotheses is not None else row["source"],
                       "language": source} for row in examples]
            predictions = [item["text"] for item in translate(inputs, target)]
            references = [[row["reference"] for row in examples]]
            tok = "char" if target == "ja" else "intl"
            bleu, chrf = BLEU(tokenize=tok, effective_order=True), CHRF()
            report["directions"][f"{source}-{target}"] = {"bleu": bleu.corpus_score(predictions, references).score,
                              "chrf": chrf.corpus_score(predictions, references).score,
                              "bleu_signature": str(bleu.get_signature()), "chrf_signature": str(chrf.get_signature()),
                              "examples": [{**row, "input_text": item["text"], "hypothesis": pred}
                                           for row, item, pred in zip(examples, inputs, predictions)]}
    else:
        from pyannote.core import Annotation, Segment
        from pyannote.database.util import load_rttm
        from pyannote.metrics.diarization import DiarizationErrorRate
        metric = DiarizationErrorRate(collar=0, skip_overlap=False)
        scores = []
        for row in rows:
            anchor = args.manifest.parent
            ref = load_rttm(anchor / row["rttm"])[row["uri"]]
            hyp = Annotation(uri=row["uri"])
            for index, turn in enumerate(diarize(decode(anchor / row["audio"]), [])):
                hyp[Segment(turn["start"], turn["end"]), index] = turn["speaker"]
            scores.append({"uri": row["uri"], "der": metric(ref, hyp)})
        report = {"der": abs(metric), "collar": 0, "skip_overlap": False, "records": scores}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

if __name__ == "__main__":
    main()

