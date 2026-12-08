"""Deterministic extractive transcript analysis, derived only from the owned text."""
from collections import Counter
import re
import unicodedata

STOP = set("about after again also and are because been before between both from have into just more only other same some than that their them then there these they this those very was were what when where which will with would your".split())
ACTION = re.compile(r"\b(?:action item|need to|needs to|please|will|follow up|deadline|due by)\b", re.I)

def words(text: str) -> list[str]:
    cleaned = "".join(character if unicodedata.category(character)[0] in "LMN" else " " for character in text)
    return [word for word in cleaned.casefold().split() if len(word) >= 3 and word not in STOP]

def analyze(segments: list[dict]) -> dict:
    counts = Counter(word for segment in segments for word in words(segment["text"]))
    scored = sorted(enumerate(segments), key=lambda item: (
        -sum(counts[word] for word in set(words(item[1]["text"]))) / max(len(words(item[1]["text"])), 1) ** 0.5,
        item[0]))
    summary = [segment for _, segment in sorted(scored[:min(4, (len(segments) + 1) // 2)])]
    return {
        "method": "Extractive summary and keyword frequency. Action items use English-language cues.",
        "summary": [{"start": s["start"], "text": s["text"]} for s in summary],
        "keywords": [word for word, _ in counts.most_common(12)],
        "actions": [{"start": s["start"], "text": s["text"]} for s in segments if ACTION.search(s["text"])][:20],
    }

