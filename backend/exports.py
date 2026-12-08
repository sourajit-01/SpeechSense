import csv
import io
import json
import textwrap
from html import escape

def stamp(seconds: float, separator=".") -> str:
    hours, remainder = divmod(round(seconds * 1000), 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, ms = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{ms:03}"

def spreadsheet_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value

def export(segments: list[dict], fmt: str, width: int = 42) -> tuple[str, str]:
    if fmt == "json":
        return json.dumps(segments, ensure_ascii=False, indent=2), "application/json"
    if fmt == "txt":
        return "\n".join(s["text"] for s in segments), "text/plain"
    if fmt == "csv":
        stream = io.StringIO(newline="")
        fields = ("id", "start", "end", "speaker", "language", "text")
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows([spreadsheet_cell(s.get(field, "")) for field in fields] for s in segments)
        return stream.getvalue(), "text/csv"
    srt = fmt == "srt"
    sep = "," if srt else "."
    blocks = []
    for segment in segments:
        text = " ".join(segment["text"].split())
        lines = textwrap.wrap(text, width=width)
        pages = [lines[i:i+2] for i in range(0, len(lines), 2)]
        duration_ms = round(segment["end"] * 1000) - round(segment["start"] * 1000)
        if not pages or duration_ms <= 0:
            continue
        if duration_ms < len(pages):
            pages = [lines]
        for index, page in enumerate(pages):
            start = segment["start"] + (segment["end"] - segment["start"]) * index / len(pages)
            end = segment["start"] + (segment["end"] - segment["start"]) * (index + 1) / len(pages)
            body = "\n".join(escape(line, quote=False) for line in page)
            prefix = str(len(blocks) + 1) + "\n" if srt else ""
            blocks.append(f"{prefix}{stamp(start, sep)} --> {stamp(end, sep)}\n{body}")
    return (("" if srt else "WEBVTT\n\n") + "\n\n".join(blocks) + "\n",
            "application/x-subrip" if srt else "text/vtt")

