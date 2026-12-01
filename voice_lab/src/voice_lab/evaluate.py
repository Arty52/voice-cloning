"""Incremental, resumable measurements. Reports and audio are private runtime data."""
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import resource
import time

from .catalog import artifacts_for
from .corpus import cases, content_fingerprint, identifier, load_corpus
from .engines import create_engine
from .media import fingerprint, normalize_source


def write_json(path: Path, data) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def package_versions() -> dict:
    result = {}
    for name in ("mlx-audio", "mlx", "torch", "numpy", "librosa", "soundfile", "myshell-openvoice"):
        try:
            result[name] = version(name)
        except PackageNotFoundError:
            pass
    return result


def implementation_fingerprint() -> str:
    return content_fingerprint({p.name: fingerprint(p) for p in sorted(Path(__file__).parent.glob("*.py"))})


def run_evaluation(manifest: Path, root: Path, engine_id: str, run_id: str, *,
                   limit: int | None = None, resume: bool = False, engine_factory=create_engine) -> Path:
    identifier(run_id)
    artifacts = artifacts_for(engine_id)
    corpus = load_corpus(manifest)
    grid = cases(corpus)
    if limit is not None and limit < 1:
        raise ValueError("Limit must be positive.")
    directory = root / "runs" / run_id / engine_id
    directory.mkdir(parents=True, exist_ok=True)
    report_path = directory / "report.json"
    if report_path.exists() and not resume:
        raise ValueError("This run already exists. Use --resume or a new run ID.")
    previous = json.loads(report_path.read_text()) if report_path.exists() else None
    sources = {}
    for key, source in corpus.sources.items():
        destination = directory / "sources" / f"{key}.wav"
        if previous:
            stored = previous.get("sources", {}).get(key)
            if (not stored or stored["originalSha256"] != fingerprint(source)
                    or not destination.is_file() or stored["preparedSha256"] != fingerprint(destination)):
                raise ValueError("Cannot resume: source audio is missing or changed.")
            sources[key] = stored
        else:
            sources[key] = {"audio": str(destination.relative_to(directory)), **normalize_source(source, destination)}
    configuration = {
        "engine": engine_id, "models": [asdict(item) for item in artifacts],
        "versions": package_versions(), "implementationFingerprint": implementation_fingerprint(),
        "sourceFingerprints": {key: value["preparedSha256"] for key, value in sources.items()},
        "cases": grid, "reviewedSources": corpus.reviewed_sources,
        "preprocessing": "first-20s-mono-24khz-pcm16-v1",
    }
    identity = content_fingerprint(configuration)
    if resume and report_path.exists():
        report = previous
        if report.get("configurationFingerprint") != identity:
            raise ValueError("Cannot resume: corpus, implementation, model, or dependencies changed.")
    else:
        report = {"schemaVersion": 1, "configurationFingerprint": identity,
                  "configuration": configuration, "sources": sources, "records": [],
                  "expectedCaseCount": len(grid), "processLoads": [],
                  "pairLabels": {pair["id"]: pair.get("label", pair["id"]) for pair in corpus.pairs},
                  "hardware": {"system": platform.system(), "machine": platform.machine()},
                  "measurementScope": "Process load and per-render wall time; RSS is a process-lifetime high-water mark."}
    successful = {item["id"]: item for item in report["records"] if item["status"] == "success"}
    for item in successful.values():
        audio = directory / item["audio"]
        if not audio.is_file() or fingerprint(audio) != item["sha256"]:
            raise ValueError("Cannot resume: a completed audio file is missing or changed.")
    pending = [case for case in grid if case["id"] not in successful]
    if limit is not None:
        pending = pending[:limit]
    if not pending:
        return report_path
    report["status"] = "running"
    write_json(report_path, report)
    # Never download during inference, including indirect model-library calls.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    started = time.perf_counter()
    try:
        engine = engine_factory(engine_id, root)
    except Exception as exc:
        report.update(status="unavailable", loadErrorType=type(exc).__name__)
        write_json(report_path, report)
        raise
    load_seconds = time.perf_counter() - started
    report["processLoads"].append({"seconds": load_seconds, "python": platform.python_version()})
    try:
        for index, case in enumerate(pending):
            audio = directory / "audio" / f"{case['id']}.wav"
            print(f"{engine_id}: {len(successful) + 1}/{len(grid)}", flush=True)
            result = engine.render(
                directory / sources[case["sourceA"]]["audio"], directory / sources[case["sourceB"]]["audio"],
                case["weightB"], case["text"], case["seed"], audio,
            )
            record = {**case, **result, "status": "success", "audio": str(audio.relative_to(directory)),
                      "condition": "cold-process" if index == 0 else "warm-process",
                      "requestSeconds": result["renderSeconds"] + (load_seconds if index == 0 else 0)}
            successful[case["id"]] = record
            report["records"] = list(successful.values())
            report["processPeakRssBytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if platform.system() == "Darwin" else 1024)
            write_json(report_path, report)
    except BaseException as exc:
        report.update(status="interrupted" if isinstance(exc, KeyboardInterrupt) else "failed", errorType=type(exc).__name__)
        write_json(report_path, report)
        raise
    report["status"] = "complete" if len(successful) == len(grid) else "partial"
    write_json(report_path, report)
    return report_path
