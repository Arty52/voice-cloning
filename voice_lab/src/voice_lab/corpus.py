"""Strict local evaluation inputs and a complete, deterministic comparison grid."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

RATIOS = (0.0, 0.25, 0.5, 0.75, 1.0)
DEFAULT_TEXTS = (
    "The morning train arrived just as the rain began. I picked up my bag, checked the platform number, and hurried through the station before the doors closed.",
    "Are you sure this is the right address? I thought the entrance was around the corner. Let us check the map before we go any farther.",
    "Please bring three blue folders, twenty-seven paper clips, and a fresh notebook to the meeting. We will review the schedule together and finish before lunch.",
)


def identifier(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", value):
        raise ValueError("Use a short lowercase identifier containing letters, digits, and hyphens.")
    return value


@dataclass(frozen=True)
class Corpus:
    sources: dict[str, Path]
    pairs: tuple[dict, ...]
    texts: tuple[dict, ...]
    seed: int
    reviewed_sources: bool


def load_corpus(path: Path) -> Corpus:
    data = json.loads(path.read_text())
    if data.get("schemaVersion") != 1 or data.get("language") != "en":
        raise ValueError("Expected schemaVersion 1 and language en.")
    sources = {}
    for item in data.get("sources", []):
        key = identifier(item["id"])
        if key in sources:
            raise ValueError("Duplicate source identifier.")
        audio = (path.parent / item["audio"]).resolve()
        if not audio.is_file():
            raise ValueError(f"Source audio is missing for {key}.")
        sources[key] = audio
    pairs = data.get("pairs", [])
    seen = set()
    combinations = set()
    for pair in pairs:
        key = identifier(pair["id"])
        if key in seen or pair["a"] not in sources or pair["b"] not in sources or pair["a"] == pair["b"]:
            raise ValueError("Pairs must have unique identifiers and two distinct known sources.")
        combination = frozenset((pair["a"], pair["b"]))
        if combination in combinations:
            raise ValueError("Repeated source pairs cannot establish independent coverage.")
        combinations.add(combination)
        seen.add(key)
    texts = data.get("texts", [])
    seen = set()
    for item in texts:
        key = identifier(item["id"])
        text = item["text"]
        if key in seen or not isinstance(text, str) or not 10 <= len(text.strip()) <= 500 or "\n" in text:
            raise ValueError("Texts need unique identifiers and a single 10–500 character passage.")
        seen.add(key)
    if not pairs or not texts or len(sources) > 32 or len(pairs) > 16 or len(texts) > 10:
        raise ValueError("Provide a bounded corpus with at least one pair and one passage.")
    seed = data.get("seed", 42)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**32:
        raise ValueError("Seed must be an unsigned 32-bit integer.")
    return Corpus(sources, tuple(pairs), tuple(texts), seed, data.get("reviewedSources") is True)


def cases(corpus: Corpus) -> list[dict]:
    grid = [
        {"id": f"{pair['id']}-{text['id']}-b{round(ratio * 100)}",
         "pairId": pair["id"], "sourceA": pair["a"], "sourceB": pair["b"],
         "textId": text["id"], "text": text["text"], "weightB": ratio, "seed": corpus.seed}
        for pair in corpus.pairs for text in corpus.texts for ratio in RATIOS
    ]
    if len({case["id"] for case in grid}) != len(grid):
        raise ValueError("Evaluation case identifiers collide. Rename the pair or passage identifiers.")
    return grid


def content_fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
