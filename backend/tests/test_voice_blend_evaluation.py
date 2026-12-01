from copy import deepcopy
import json
from pathlib import Path

import pytest

from voice_lab.audition import build_audition
from voice_lab.corpus import DEFAULT_TEXTS, cases, load_corpus
from voice_lab.evaluate import run_evaluation
from voice_lab.media import fingerprint
from voice_lab.qualify import summarize
from voice_lab.transcribe import word_errors


def manifest(tmp_path):
    sources = []
    for index in range(4):
        path = tmp_path / f"source-{index}.wav"
        path.write_bytes(f"distinct audio {index}".encode())
        sources.append({"id": f"source-{index}", "audio": path.name})
    data = {"schemaVersion": 1, "language": "en", "sources": sources,
            "reviewedSources": False, "seed": 42,
            "pairs": [{"id": f"pair-{i}", "a": "source-0", "b": f"source-{i}", "label": f"Pair {i}"} for i in (1, 2, 3)],
            "texts": [{"id": f"text-{i}", "text": text} for i, text in enumerate(DEFAULT_TEXTS)]}
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    return path


class FakeEngine:
    def render(self, a, b, weight_b, text, seed, output):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(f"{weight_b}:{text}:{seed}".encode())
        return {"sha256": fingerprint(output), "renderSeconds": 1., "durationSeconds": 15.,
                "sampleRateHz": 24000, "peak": .5, "rms": .1, "silent": False, "clippedSamples": 0}


@pytest.fixture
def fake_normalization(monkeypatch):
    def normalize(source, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())
        return {"originalSha256": fingerprint(source), "preparedSha256": fingerprint(destination)}
    monkeypatch.setattr("voice_lab.evaluate.normalize_source", normalize)


def run(tmp_path, limit=None, resume=False):
    return run_evaluation(tmp_path / "manifest.json", tmp_path / "runtime", "qwen-mlx", "evaluation",
                          limit=limit, resume=resume, engine_factory=lambda *args: FakeEngine())


def completed_report(tmp_path):
    manifest(tmp_path)
    path = run(tmp_path)
    report = json.loads(path.read_text())
    for item in report["records"]:
        item["asr"] = {"wer": 0., "audioSha256": item["sha256"]}
    return report


def review_for(report):
    return {"configurationFingerprint": report["configurationFingerprint"], "sourcesSuitable": True,
            "pairs": {pair: {field: True for field in ("intelligible", "coherent", "stable", "ratioMeaningful", "accepted")}
                      for pair in report["pairLabels"]}}


def test_grid_covers_all_pairs_passages_and_ratios(tmp_path):
    corpus = load_corpus(manifest(tmp_path))
    grid = cases(corpus)
    assert len(grid) == 45
    assert len({item["id"] for item in grid}) == 45
    assert {item["weightB"] for item in grid} == {0, .25, .5, .75, 1}


def test_evaluation_rejects_colliding_case_ids_before_rendering(tmp_path, fake_normalization):
    path = manifest(tmp_path)
    data = json.loads(path.read_text())
    data["pairs"][0]["id"], data["pairs"][1]["id"] = "a-b", "a"
    data["texts"][0]["id"], data["texts"][1]["id"] = "c", "b-c"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="case identifiers collide"):
        run(tmp_path)
    assert not list((tmp_path / "runtime").rglob("*.wav"))


def test_manifest_rejects_duplicate_pairs_and_path_like_ids(tmp_path):
    path = manifest(tmp_path)
    data = json.loads(path.read_text())
    data["pairs"][1]["a"], data["pairs"][1]["b"] = "source-1", "source-0"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Repeated"):
        load_corpus(path)
    data["pairs"][1]["id"] = "../escape"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="identifier"):
        load_corpus(path)


def test_partial_run_resumes_without_repeating_completed_audio(tmp_path, fake_normalization):
    manifest(tmp_path)
    path = run(tmp_path, limit=2)
    partial = json.loads(path.read_text())
    assert partial["status"] == "partial"
    first_audio = path.parent / partial["records"][0]["audio"]
    timestamp = first_audio.stat().st_mtime_ns
    run(tmp_path, resume=True)
    report = json.loads(path.read_text())
    assert report["status"] == "complete"
    assert len(report["records"]) == 45
    assert first_audio.stat().st_mtime_ns == timestamp
    assert len(report["processLoads"]) == 2


def test_resume_rejects_changed_source_without_overwriting_prepared_copy(tmp_path, fake_normalization):
    manifest(tmp_path)
    report_path = run(tmp_path, limit=1)
    prepared = report_path.parent / "sources/source-0.wav"
    original = prepared.read_bytes()
    (tmp_path / "source-0.wav").write_bytes(b"changed source")
    with pytest.raises(ValueError, match="source audio"):
        run(tmp_path, resume=True)
    assert prepared.read_bytes() == original


def test_resume_rejects_modified_generated_audio(tmp_path, fake_normalization):
    manifest(tmp_path)
    path = run(tmp_path, limit=1)
    report = json.loads(path.read_text())
    (path.parent / report["records"][0]["audio"]).write_bytes(b"modified")
    with pytest.raises(ValueError, match="audio file"):
        run(tmp_path, resume=True)


def test_unavailable_engine_persists_a_nonqualifying_report(tmp_path, fake_normalization):
    source = manifest(tmp_path)
    def unavailable(*args):
        raise RuntimeError("private failure details")
    with pytest.raises(RuntimeError):
        run_evaluation(source, tmp_path / "runtime", "qwen-mlx", "evaluation", engine_factory=unavailable)
    report = json.loads((tmp_path / "runtime/runs/evaluation/qwen-mlx/report.json").read_text())
    assert report["status"] == "unavailable"
    assert "private failure" not in json.dumps(report)
    assert not summarize(report)["passed"]


def test_gate_requires_real_matching_listening_feedback(tmp_path, fake_normalization):
    report = completed_report(tmp_path)
    assert not summarize(report)["passed"]
    review = review_for(report)
    assert summarize(report, review)["passed"]
    review["configurationFingerprint"] = "stale"
    assert not summarize(report, review)["passed"]


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "clipping", "nan", "missing_asr", "wrong_asr_audio", "slow"])
def test_gate_rejects_incomplete_or_invalid_measurements(tmp_path, fake_normalization, mutation):
    report = completed_report(tmp_path)
    review = review_for(report)
    record = report["records"][1]
    if mutation == "missing": report["records"].pop()
    elif mutation == "duplicate": report["records"].append(deepcopy(record))
    elif mutation == "clipping": record["clippedSamples"] = 1
    elif mutation == "nan": record["durationSeconds"] = float("nan")
    elif mutation == "missing_asr": del record["asr"]
    elif mutation == "wrong_asr_audio": record["asr"]["audioSha256"] = "changed"
    elif mutation == "slow":
        for item in report["records"]: item["renderSeconds"] = 60.
    assert not summarize(report, review)["passed"]


def test_public_summary_drops_private_paths_names_text_and_fingerprints(tmp_path, fake_normalization):
    report = completed_report(tmp_path)
    result = json.dumps(summarize(report))
    for secret in (str(tmp_path), DEFAULT_TEXTS[0], report["configurationFingerprint"], "source-0", "Pair 1"):
        assert secret not in result


def test_audition_escapes_script_injection_and_never_embeds_audio(tmp_path, fake_normalization):
    manifest(tmp_path)
    path = run(tmp_path, limit=1)
    report = json.loads(path.read_text())
    report["pairLabels"]["pair-1"] = '</script><script>alert("unsafe")</script>'
    path.write_text(json.dumps(report))
    page = build_audition(path.parent.parent).read_text()
    assert '<script>alert("unsafe")' not in page
    assert "\\u003c/script\\u003e" in page
    assert "data:audio" not in page


def test_word_error_diagnostics_flag_missing_repeated_and_changed_words():
    assert word_errors("Hello, world!", "hello world")["wer"] == 0
    assert word_errors("bring three folders", "bring folders")["deletions"] == 1
    assert word_errors("the train arrived", "the train train arrived")["insertions"] == 1
    assert word_errors("the blue folder", "the red folder")["substitutions"] == 1


def test_audition_rejects_remote_or_escaping_media(tmp_path, fake_normalization):
    manifest(tmp_path)
    path = run(tmp_path, limit=1)
    report = json.loads(path.read_text())
    report["records"][0]["audio"] = "../../private.wav"
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="inside"):
        build_audition(path.parent.parent)


def test_only_one_accepted_pair_does_not_qualify(tmp_path, fake_normalization):
    report = completed_report(tmp_path)
    review = review_for(report)
    review["pairs"]["pair-2"]["stable"] = False
    review["pairs"]["pair-3"]["accepted"] = None
    assert not summarize(report, review)["passed"]


@pytest.mark.parametrize("value", ["invalid", None, [], True, float("nan"), float("inf")])
def test_gate_fails_closed_on_invalid_warm_timings(value):
    report = {"records": [{"id": "one", "condition": "warm-process", "renderSeconds": value, "durationSeconds": value}]}
    result = summarize(report)
    assert not result["passed"] and result["invalidRenders"] == 1
    assert result["warmP95RealTimeFactor"] is None


@pytest.mark.parametrize("change,expected_calls", [({}, 0), ({"audioSha256": "stale"}, 1), ({"wer": None}, 1), ({"text": None}, 1)])
def test_transcription_reuses_only_complete_matching_diagnostics(tmp_path, monkeypatch, change, expected_calls):
    import sys
    from types import SimpleNamespace
    from voice_lab.catalog import WHISPER
    from voice_lab.media import fingerprint
    from voice_lab.transcribe import transcribe_report
    audio = tmp_path / "result.wav"
    audio.write_bytes(b"test-audio")
    calls = []
    def transcribe(*args, **kwargs):
        calls.append(args)
        return {"text": "hello"}
    monkeypatch.setitem(sys.modules, "mlx_whisper", SimpleNamespace(transcribe=transcribe))
    monkeypatch.setattr("voice_lab.transcribe.prepared_path", lambda *args: tmp_path)
    asr = {**word_errors("hello", "hello"), "text": "hello", "audioSha256": fingerprint(audio), "modelRevision": WHISPER.revision, **change}
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"records": [{"status": "success", "audio": audio.name, "sha256": fingerprint(audio), "text": "hello", "asr": asr}]}))
    transcribe_report(report, tmp_path)
    assert len(calls) == expected_calls
    assert json.loads(report.read_text())["records"][0]["asr"]["audioSha256"] == fingerprint(audio)
