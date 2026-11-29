"""Verify the three complete Kubernetes test runs and their RQ1-RQ4 summary."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import io
from itertools import groupby
import json
from math import fsum, isclose, isfinite
from operator import itemgetter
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


def average_precision(rows, score_key):
    ranked = sorted(((float(row[score_key]), int(row["label"])) for row in rows), reverse=True)
    positives = sum(label for _, label in ranked)
    require(positives > 0, "Cannot calculate AP without an exposed window")
    seen = true_positives = 0
    contributions = []
    for _, tied in groupby(ranked, key=itemgetter(0)):
        labels = [label for _, label in tied]
        hits = sum(labels)
        seen += len(labels)
        true_positives += hits
        contributions.append((hits / positives) * (true_positives / seen))
    return fsum(contributions)


def consecutive_15s_windows(rows):
    def parse(value):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    return (all(parse(r["window_end"]) - parse(r["timestamp"]) == timedelta(seconds=15) for r in rows)
            and all(a["window_end"] == b["timestamp"] for a, b in zip(rows, rows[1:])))


def fixed_prevalence(lot, paired, summaries):
    populations = {}
    for summary in summaries:
        population = summary["population"]
        rows = [r for r in paired if r["population"] == population]
        indexed = {r["observation_id"]: r for r in rows}
        require(len(rows) == len(indexed) == int(summary["paired_rows"]), f"Invalid A4 pairs in run {lot}")
        require(all(r["label"] in ("0", "1") and isfinite(float(r["left_score"]))
                    and isfinite(float(r["right_score"])) for r in rows), f"Invalid A4 score or label in run {lot}")
        require((summary["left_variant"], summary["right_variant"]) == ("if_score", "if_median_score"),
                f"Unexpected A4 comparison in run {lot}")
        for side in ("left", "right"):
            ap = average_precision(rows, side + "_score")
            require(isclose(ap, float(summary[side + "_ap"]), rel_tol=0, abs_tol=1e-12),
                    f"A4 observation scores do not reproduce {side} AP in run {lot}, population {population}")
        populations[population] = indexed

    a, b = populations["A"], populations["B"]
    require(a.keys() <= b.keys() and all(a[i][k] == b[i][k] for i in a for k in a[i] if k != "population"),
            f"Shared A4 observations differ between populations in run {lot}")
    exposed = sum(int(r["label"]) for r in a.values())
    require(len(a) == 387 and exposed == 27, f"Unexpected exposure prevalence in run {lot}")
    require(all((r["condition"], r["http_valid"], r["y_impact"]) == ("dedicated_nominal", "true", "0")
                for r in a.values() if r["label"] == "0"), f"Unexpected baseline negatives in run {lot}")
    n1 = sorted((b[i] for i in b.keys() - a.keys()), key=itemgetter("timestamp"))
    nominal = sorted((r for r in a.values() if r["resource_id"] == "lab/svc-01"
                      and r["condition"] == "dedicated_nominal"), key=itemgetter("timestamp"))
    require(len(n1) == 12 and all(r["condition"] == "n1_query_suppression" and r["resource_id"] == "lab/svc-01"
                                  for r in n1), f"Unexpected N1 replacement in run {lot}")
    require(len(nominal) == 120 and consecutive_15s_windows(nominal) and consecutive_15s_windows(n1),
            f"Expected consecutive 15-second nominal and N1 windows in run {lot}")
    require(all((r["label"], r["http_valid"], r["y_impact"]) == ("0", "true", "0") for r in nominal + n1),
            f"Replacement requires HTTP-healthy, unexposed windows in run {lot}")

    nominal_ids = {r["observation_id"] for r in nominal}
    retained = [r for i, r in a.items() if i not in nominal_ids] + n1
    differences = []
    for start in range(len(nominal) - len(n1) + 1):
        sample = retained + nominal[:start] + nominal[start + len(n1):]
        differences.append(average_precision(sample, "right_score") - average_precision(sample, "left_score"))
    return {"lot": lot, "paired_windows": len(a), "exposed_windows": exposed, "replaced_windows": len(n1),
            "placements": len(differences), "median_higher": sum(d > 0 for d in differences),
            "min_delta_ap": round(min(differences), 8), "max_delta_ap": round(max(differences), 8)}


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
    protocol_dir = HERE / "protocol"
    freeze = json.loads((protocol_dir / "freeze.json").read_bytes())
    protocol = (protocol_dir / "PROTOCOLE.md.txt").read_bytes()
    require(sha256(protocol).hexdigest() == freeze["protocol"]["sha256"],
            "Protocol SHA-256 differs from the approved study record")
    reducers = {"rq1": detection, "rq2": false_openings, "rq3": ablation, "rq4": impact}
    summaries = {question + ".csv" for question in reducers}
    names = summaries | SUPPORT
    root = HERE / "tables"
    expected = {f"lot-{lot:02d}/{name}" for lot in LOTS for name in names}
    actual = {path.relative_to(root).as_posix() for path in root.rglob("*.csv")}
    require(actual == expected, f"Unexpected or missing CSVs: {sorted(actual ^ expected)}")
    require([lot["lot"] for lot in archive["lots"]] == list(LOTS), "Unexpected run list")
    collected = defaultdict(list)
    if_pairs = {}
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
            elif name == "rq3_observations.csv":
                if_pairs[number] = [r for r in rows if r["ablation"] == "A4" and r["included"] == "true"]
    for question, reduce_rows in reducers.items():
        actual_summary = reduce_rows(collected[question + ".csv"])
        require(actual_summary == archive[question], f"Recalculated {question.upper()} summary differs")
    sensitivity = []
    for lot in LOTS:
        summaries_a4 = [r for r in collected["rq3.csv"] if int(r["lot_index"]) == lot and r["ablation"] == "A4"]
        sensitivity.append(fixed_prevalence(lot, if_pairs[lot], summaries_a4))
    require(sensitivity == archive["rq3_sensitivity"], "Recalculated RQ3 fixed-prevalence sensitivity differs")
    return sensitivity


if __name__ == "__main__":
    try:
        results = verify()
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        sys.exit(f"Verification failed: {exc}")
    print("Verified 24 CSV files from runs 1, 2, and 4 and all four RQ summaries.")
    print("Verified the protocol against its recorded SHA-256.")
    print("Exploratory post hoc RQ3 sensitivity at fixed exposure prevalence:")
    for r in results:
        print(f"Run {r['lot']}: median AP higher in {r['median_higher']}/{r['placements']} placements, "
              f"AP difference (median minus zero) {r['min_delta_ap']:+.8f} to {r['max_delta_ap']:+.8f}.")
