"""Surface review cues without treating detection scores as calibrated probabilities."""
import re
from unicodedata import category

SCRIPTS = {"hi": re.compile("[\u0904-\u0939\u0958-\u0961]"),
           "bn": re.compile("[\u0985-\u09b9\u09dc-\u09e1]")}
def review_issues(segment: dict, expected_language: str | None = None) -> list[str]:
    if segment.get("reviewed"):
        return []
    text = segment["text"]
    tokens = "".join(character if category(character)[0] in "LMN" else " "
                     for character in text.casefold()).split()
    flags = []
    script = SCRIPTS.get(expected_language or segment.get("language"))
    letters = sum(character.isalpha() for character in text)
    if script and len(tokens) >= 4 and letters >= 14 and len(script.findall(text)) < letters * 0.2:
        flags.append("unexpected_script")
    for width in (1, 2, 3, 4):
        if any(tokens[i:i + width] == tokens[i + width:i + width * 2] == tokens[i + width * 2:i + width * 3]
               for i in range(len(tokens) - width * 3 + 1)):
            flags.append("repetition")
            break
    score = segment.get("avg_logprob")
    if score is not None and score < -1.05:
        flags.append("low_confidence")
    return flags

