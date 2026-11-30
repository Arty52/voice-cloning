"""Fail-closed gate: completed synthesis alone never establishes blend quality."""
import math
import statistics

from .corpus import RATIOS


def percentile(values: list[float], fraction: float):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def summarize(report: dict, review: dict | None = None) -> dict:
    records = report.get("records", [])
    configuration = report.get("configuration", {})
    expected = configuration.get("cases", [])
    reasons = []
    actual_ids = [item.get("id") for item in records]
    if (report.get("status") != "complete" or not expected or len(actual_ids) != len(set(actual_ids))
            or set(actual_ids) != {item["id"] for item in expected}):
        reasons.append("The comparison grid is incomplete.")
    pairs = {item["pairId"] for item in expected}
    texts = {item["textId"] for item in expected}
    if len(pairs) < 3 or len(texts) < 3 or len({item["text"] for item in expected}) < 3:
        reasons.append("Three source pairs and three distinct passages are required.")
    for pair in pairs:
        for text in texts:
            weights = {item["weightB"] for item in expected if item["pairId"] == pair and item["textId"] == text}
            if weights != set(RATIOS):
                reasons.append("Every pair and passage needs all five blend ratios.")
                break
    matching_review = review if review and review.get("configurationFingerprint") == report.get("configurationFingerprint") else {}
    if not configuration.get("reviewedSources") and matching_review.get("sourcesSuitable") is not True:
        reasons.append("Source identities and sample suitability need human review.")
    invalid = sum(item.get("status") != "success" or item.get("silent") is not False
                  or item.get("clippedSamples") != 0 or not isinstance(item.get("peak"), (int, float))
                  or not math.isfinite(item.get("peak", float("nan")))
                  or any(type(item.get(field)) not in (int, float) or not math.isfinite(item[field]) or item[field] <= 0
                         for field in ("renderSeconds", "durationSeconds", "sampleRateHz")) for item in records)
    if invalid:
        reasons.append("Some renders failed, were silent, clipped, or have missing measurements.")
    warm = [item["renderSeconds"] for item in records if item.get("condition") == "warm-process"
            and isinstance(item.get("renderSeconds"), (float, int)) and math.isfinite(item["renderSeconds"])
            and item["renderSeconds"] > 0]
    # Normalize the provisional 15-second/30-second target by output duration.
    warm_rates = [item["renderSeconds"] / item["durationSeconds"] for item in records
                  if item.get("condition") == "warm-process"
                  and all(type(item.get(field)) in (int, float) and math.isfinite(item[field]) and item[field] > 0
                          for field in ("renderSeconds", "durationSeconds"))]
    if not warm_rates or percentile(warm_rates, .95) > 2:
        reasons.append("The provisional warm rendering target is not met.")
    asr_coverage = sum(type(item.get("asr", {}).get("wer")) in (int, float)
                       and math.isfinite(item["asr"]["wer"]) and item["asr"]["wer"] >= 0
                       and item["asr"].get("audioSha256") == item.get("sha256") for item in records)
    if asr_coverage != len(expected) or not expected:
        reasons.append("Transcription diagnostics are incomplete.")
    accepted = 0
    if not review or review.get("configurationFingerprint") != report.get("configurationFingerprint"):
        reasons.append("Listening feedback is missing or belongs to a different run.")
    else:
        feedback = review.get("pairs", {})
        accepted = sum(all(feedback.get(pair, {}).get(field) is True for field in
                           ("intelligible", "coherent", "stable", "ratioMeaningful", "accepted")) for pair in pairs)
        if accepted < 2:
            reasons.append("At least two source pairs need accepted listening reviews.")
    # This is an allowlisted public summary: no source names, paths, hashes, or text.
    return {"schemaVersion": 1, "engine": configuration.get("engine"), "passed": not reasons,
            "reasons": list(dict.fromkeys(reasons)), "expectedCases": len(expected), "renderedCases": len(records),
            "sourcePairs": len(pairs), "passages": len(texts), "acceptedPairs": accepted,
            "invalidRenders": invalid, "transcribedCases": asr_coverage,
            "warmMedianSeconds": statistics.median(warm) if warm else None,
            "warmP95Seconds": percentile(warm, .95), "warmP95RealTimeFactor": percentile(warm_rates, .95),
            "processPeakRssBytes": report.get("processPeakRssBytes")}
