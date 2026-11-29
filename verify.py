"""Verify the three complete Kubernetes test runs and their RQ1-RQ4 summary."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import io
import json
from math import fsum
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LOTS = (1, 2, 4)
SUPPORT = {"rq1_openings.csv", "rq2_reference_windows.csv",
           "rq3_observations.csv", "rq4_windows.csv"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def group_rows(rows, keys):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    for key, group in sorted(groups.items()):
        require(sorted(int(r["lot_index"]) for r in group) == list(LOTS), f"Missing or duplicate lot for {key}")
        yield dict(zip(keys, key)), group


def detection(rows):
    output = []
    for key, group in group_rows(rows, ("scenario_id", "model")):
        by_policy = {}
        for policy in ("raw", "qualified"):
            outcomes = Counter(r[policy + "_outcome"] for r in group)
            episodes = []
            for r in group:
                delay = [r[policy + f"_first_certain_delay_{side}_seconds"] for side in ("lower", "upper")]
                episodes.append({"lot": int(r["lot_index"]), "outcome": r[policy + "_outcome"],
                                 "observed_horizon": r["horizon_observed"] == "true",
                                 "delay_bounds_seconds": [float(x) for x in delay] if all(delay) else None})
            by_policy[policy] = {"outcomes": dict(outcomes), "episodes": episodes}
        output.append({**key, "denominator": sum(int(r["confirmed_episode_denominator"]) for r in group), **by_policy})
    return output


def false_openings(rows):
    output = []
    for key, group in group_rows(rows, ("condition", "resource_id", "model", "policy")):
        require(all(r["status"] == "complete_emission_coverage" for r in group), "Incomplete emission coverage")
        seconds = sum(int(r["eligible_reference_seconds"]) for r in group)
        windows = sum(int(r["eligible_reference_windows"]) for r in group)
        openings = sum(int(r["false_openings"]) for r in group)
        alert_s = fsum(float(r["observed_alert_seconds"]) for r in group)
        require(seconds == windows * 15 and seconds > 0 and all(abs(float(r["unobserved_state_seconds"])) < 1e-6
                for r in group), "Invalid eligible duration or unobserved alert state")
        output.append({**key, "openings_by_lot": {r["lot_index"]: int(r["false_openings"]) for r in group},
                       "false_openings": openings, "eligible_service_seconds": seconds,
                       "openings_per_hour": openings * 3600 / seconds, "alert_seconds": alert_s,
                       "fraction_in_alert": alert_s / seconds, "abstention_seconds": sum(int(r["abstention_seconds"]) for r in group),
                       "decision_coverage": sum(int(r["known_decision_windows"]) for r in group) / windows})
    return output


def ablation(rows):
    output = []
    for key, group in group_rows(rows, ("population", "ablation", "left_variant", "right_variant")):
        pairs = []
        for r in group:
            require(r["status"] == "estimable" and int(r["paired_rows"]) == int(r["positive_rows"]) + int(r["negative_rows"]),
                    "Missing class or inconsistent AP denominator")
            pairs.append({"lot": int(r["lot_index"]), **{k: int(r[k]) for k in
                          ("outside_reference_population", "excluded_unpaired_or_invalid", "paired_rows", "positive_rows", "negative_rows")},
                          **{k: float(r[k]) for k in ("prevalence", "left_ap", "right_ap", "ap_difference_left_minus_right")}})
        output.append({**key, "by_lot": pairs})
    return output


def impact(rows):
    keys = ("target_windows", "impact_windows", "normal_windows", "unknown_windows")
    output = []
    for key, group in group_rows(rows, ("scenario_id", "stratum")):
        counts = {k: sum(int(r[k]) for r in group) for k in keys}
        require(counts["target_windows"] == sum(counts[k] for k in keys[1:]), "HTTP reference counts differ")
        output.append({**key, **counts, "by_lot": {r["lot_index"]: {k: int(r[k]) for k in keys} for r in group}})
    return output


def verify():
    archive = json.loads((HERE / "reference.json").read_bytes())
    reducers = {"rq1": detection, "rq2": false_openings, "rq3": ablation, "rq4": impact}
    summaries = {question + ".csv" for question in reducers}
    names = summaries | SUPPORT
    root = HERE / "tables"
    expected = {f"lot-{lot:02d}/{name}" for lot in LOTS for name in names}
    actual = {path.relative_to(root).as_posix() for path in root.rglob("*.csv")}
    require(actual == expected, f"Unexpected or missing CSVs: {sorted(actual ^ expected)}")
    require([lot["lot"] for lot in archive["lots"]] == list(LOTS), "Unexpected run list")
    collected = defaultdict(list)
    for lot in archive["lots"]:
        number = lot["lot"]
        require(set(lot["csv_sha256"]) == names, f"Unexpected manifest for run {number}")
        for name, digest in lot["csv_sha256"].items():
            path = root / f"lot-{number:02d}" / name
            raw = path.read_bytes()
            require(sha256(raw).hexdigest() == digest, f"SHA-256 mismatch: {path}")
            rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
            require(all(row["lot_index"] == str(number) and row["native_run_id"] == lot["run"]
                        and row["study_split"] == "test" and row["synthetic"] == "false"
                        for row in rows), f"Unexpected test population: {path}")
            if name in summaries:
                collected[name].extend(rows)
    for question, reduce_rows in reducers.items():
        actual_summary = reduce_rows(collected[question + ".csv"])
        require(actual_summary == archive[question], f"Recalculated {question.upper()} summary differs")


if __name__ == "__main__":
    try:
        verify()
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        sys.exit(f"Verification failed: {exc}")
    print("Verified 24 CSV files from runs 1, 2, and 4 and all four RQ summaries.")
