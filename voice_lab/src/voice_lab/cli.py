"""Commands for preparing, rendering, auditioning, and qualifying local blends."""
import argparse
import json
import os
from pathlib import Path

from .catalog import ENGINE_ARTIFACTS, prepare


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("storage/voice-lab-evaluation"))
    commands = parser.add_subparsers(dest="command", required=True)
    preparation = commands.add_parser("prepare")
    preparation.add_argument("--engine", choices=[*ENGINE_ARTIFACTS, "diagnostics"], required=True)
    run = commands.add_parser("run")
    run.add_argument("manifest", type=Path)
    run.add_argument("--engine", choices=ENGINE_ARTIFACTS, required=True)
    run.add_argument("--run-id", required=True)
    run.add_argument("--limit", type=int)
    run.add_argument("--resume", action="store_true")
    audition = commands.add_parser("audition")
    audition.add_argument("run_directory", type=Path)
    transcription = commands.add_parser("transcribe")
    transcription.add_argument("reports", type=Path, nargs="+")
    qualification = commands.add_parser("qualify")
    qualification.add_argument("report", type=Path)
    qualification.add_argument("--review", type=Path)
    qualification.add_argument("--output", type=Path)
    args = parser.parse_args()
    args.root = args.root.resolve()
    os.environ.setdefault("HF_HOME", str(args.root / "huggingface"))
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("NUMBA_CACHE_DIR", str(args.root / "numba"))
    if args.command == "prepare":
        prepare(args.root, args.engine)
        print("Pinned models prepared.")
    elif args.command == "run":
        from .evaluate import run_evaluation
        print(run_evaluation(args.manifest, args.root, args.engine, args.run_id, limit=args.limit, resume=args.resume))
    elif args.command == "audition":
        from .audition import build_audition
        print(build_audition(args.run_directory))
    elif args.command == "transcribe":
        from .transcribe import transcribe_report
        for report in args.reports:
            transcribe_report(report, args.root)
    elif args.command == "qualify":
        from .evaluate import write_json
        from .qualify import summarize
        review = json.loads(args.review.read_text()) if args.review else None
        summary = summarize(json.loads(args.report.read_text()), review)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, summary)
        print(json.dumps(summary, indent=2))
        raise SystemExit(0 if summary["passed"] else 2)


if __name__ == "__main__":
    main()
