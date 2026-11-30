"""Generate a self-contained, local audition page; never embed private audio."""
import json
from pathlib import Path

from .catalog import artifacts_for
from .corpus import content_fingerprint
from .evaluate import write_json


def build_audition(run_directory: Path) -> Path:
    reports = sorted(run_directory.glob("*/report.json"))
    if not reports:
        raise ValueError("No evaluation reports found.")
    payload = []
    corpus_fingerprint = None
    for report_path in reports:
        report = json.loads(report_path.read_text())
        engine = report["configuration"]["engine"]
        artifacts_for(engine)
        identity = content_fingerprint({key: report["configuration"][key] for key in ("cases", "sourceFingerprints")})
        if corpus_fingerprint is not None and identity != corpus_fingerprint:
            raise ValueError("Cannot audition reports from different corpora together.")
        corpus_fingerprint = identity
        for item in [*report["sources"].values(), *report["records"]]:
            if item.get("audio"):
                media = (report_path.parent / item["audio"]).resolve()
                if not media.is_relative_to(report_path.parent.resolve()) or media.suffix != ".wav":
                    raise ValueError("Audition media must stay inside its local evaluation directory.")
        review = {"schemaVersion": 1, "configurationFingerprint": report["configurationFingerprint"], "sourcesSuitable": None,
                  "pairs": {pair: {field: None for field in
                             ("intelligible", "coherent", "stable", "ratioMeaningful", "accepted")}
                            for pair in report["pairLabels"]}}
        payload.append({"engine": engine, "report": report, "review": review})
        write_json(report_path.parent / "review-template.json", review)
    # Escape HTML-significant characters before embedding untrusted corpus text.
    data = json.dumps(payload).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = Path(__file__).with_name("audition.html").read_text()
    page = run_directory / "audition.html"
    page.write_text(template.replace("__EVALUATION_DATA__", data))
    return page
