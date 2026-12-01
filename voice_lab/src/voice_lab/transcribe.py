"""Offline ASR diagnostics; transcription error rates are not listening scores."""
from dataclasses import asdict
from pathlib import Path
import json
import math
import os
import re

from .catalog import WHISPER, prepared_path
from .evaluate import write_json
from .media import fingerprint


def word_errors(reference: str, hypothesis: str) -> dict:
    tokenize = lambda text: re.findall(r"\w+(?:'\w+)?", text.casefold())
    expected, actual = tokenize(reference), tokenize(hypothesis)
    table = [[0] * (len(actual) + 1) for _ in range(len(expected) + 1)]
    for i in range(len(expected) + 1):
        table[i][0] = i
    for j in range(len(actual) + 1):
        table[0][j] = j
    for i, left in enumerate(expected, 1):
        for j, right in enumerate(actual, 1):
            table[i][j] = min(table[i - 1][j] + 1, table[i][j - 1] + 1,
                              table[i - 1][j - 1] + (left != right))
    i, j = len(expected), len(actual)
    substitutions = insertions = deletions = 0
    while i or j:
        if i and j and table[i][j] == table[i - 1][j - 1] + (expected[i - 1] != actual[j - 1]):
            substitutions += expected[i - 1] != actual[j - 1]
            i, j = i - 1, j - 1
        elif i and table[i][j] == table[i - 1][j] + 1:
            deletions += 1
            i -= 1
        else:
            insertions += 1
            j -= 1
    return {"referenceWords": len(expected), "substitutions": substitutions, "insertions": insertions,
            "deletions": deletions, "wer": table[-1][-1] / len(expected) if expected else None}


def transcribe_report(report_path: Path, root: Path) -> None:
    path = prepared_path(root, WHISPER)
    os.environ["HF_HUB_OFFLINE"] = "1"
    from mlx_whisper import transcribe

    report = json.loads(report_path.read_text())
    for index, record in enumerate(report["records"]):
        if record["status"] != "success":
            continue
        audio = report_path.parent / record["audio"]
        if fingerprint(audio) != record["sha256"]:
            raise ValueError("Audio changed after synthesis; rerun the evaluation.")
        asr = record.get("asr")
        if (isinstance(asr, dict) and asr.get("modelRevision") == WHISPER.revision
                and asr.get("audioSha256") == record["sha256"] and isinstance(asr.get("text"), str)
                and type(asr.get("wer")) in (int, float) and math.isfinite(asr["wer"]) and asr["wer"] >= 0
                and all(type(asr.get(field)) is int and asr[field] >= 0
                        for field in ("referenceWords", "substitutions", "insertions", "deletions"))):
            continue
        print(f"Transcription: {index + 1}/{len(report['records'])}", flush=True)
        result = transcribe(str(audio), path_or_hf_repo=str(path), language="en",
                            temperature=0.0, condition_on_previous_text=False, verbose=None)
        record["asr"] = {**word_errors(record["text"], result["text"]), "text": result["text"],
                         "modelRevision": WHISPER.revision, "audioSha256": record["sha256"]}
        report["diagnosticModel"] = asdict(WHISPER)
        write_json(report_path, report)
