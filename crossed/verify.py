"""Reproduce the crossed study summaries using only the four published CSVs."""

from collections import Counter, defaultdict
import csv
import hashlib
import json
from math import fsum, isclose
from pathlib import Path
from statistics import median
import sys


HERE = Path(__file__).resolve().parent
FILES = ("f4_par_episode.csv", "f4_synthese.csv",
         "alertes_par_lot_service.csv", "alertes_synthese.csv")
POLICIES = ("raw", "qualified")
MODELS = ("rf_score", "if_score")
TARGETS = ("lab/svc-01", "lab/svc-04")
SERVICES = TARGETS + ("lab/svc-06",)
N1 = "n1_query_suppression"
NOMINAL = "dedicated_nominal"
REFERENCE = ("assigned_windows", "http_invalid_windows", "http_impact_windows",
             "controlled_absence_unverified_windows", "eligible_windows", "eligible_reference_seconds")
POLICY_TOTALS = ("false_openings", "alert_seconds", "known_windows", "abstention_windows",
                 "positive_windows", "assigned_abstention_windows")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_tables():
    hashes = json.loads((HERE / "sha256.json").read_text(encoding="utf-8"))
    require(set(hashes) == set(FILES), "Unexpected table names in sha256.json")
    tables = []
    for name in FILES:
        path = HERE / "tables" / name
        require(hashlib.sha256(path.read_bytes()).hexdigest() == hashes[name], f"SHA-256 mismatch: {name}")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            tables.append(list(csv.DictReader(handle)))
    return tables


def verify_design(episodes, alerts):
    lots = ("1", "2", "3", "4")
    expected_f4 = {(lot, service, model) for lot in lots
                   for service in TARGETS for model in MODELS}
    expected_alerts = {(lot, condition, service, model)
                       for lot in lots for condition in (NOMINAL, N1)
                       for service in (SERVICES if condition == NOMINAL else TARGETS) for model in MODELS}
    for rows, keys, expected in (
        (episodes, ("lot_index", "resource_id", "model"), expected_f4),
        (alerts, ("lot_index", "condition", "resource_id", "model"), expected_alerts),
    ):
        actual = [tuple(row[key] for key in keys) for row in rows]
        require(len(actual) == len(expected) and set(actual) == expected,
                f"Missing, foreign or duplicate detail rows for {keys}")
    for row in episodes:
        require(row["scenario_id"] == "F4" and row["confirmed_episode_denominator"] == "1"
                and row["horizon_observed"] == "True", f"Incomplete deletion episode: {row['episode_id']}")
    for row in alerts:
        n = int(row["eligible_windows"])
        require(15 * n == int(row["eligible_reference_seconds"]), "Eligible duration differs from window count")
        for policy in POLICIES:
            require(int(row[policy + "_known_windows"]) + int(row[policy + "_abstention_windows"]) == n,
                    f"Decision counts differ from eligible windows in run {row['run_id']}")


def f4_summary(rows):
    pairs = Counter()
    pair_label = {(True, True): "both", (True, False): "raw_only",
                  (False, True): "qualified_only", (False, False): "neither"}
    for row in rows:
        outcomes = [row[policy + "_outcome"] for policy in POLICIES]
        label = (pair_label[tuple(outcome == "detected" for outcome in outcomes)]
                 if all(x in ("detected", "not_detected") for x in outcomes) else "indeterminate")
        require(label == row["paired_outcome"], f"Paired outcome mismatch: {row['episode_id']}")
        pairs[label] += 1
    result = {key: pairs[key] for key in (*pair_label.values(), "indeterminate")}
    result["episodes"] = len(rows)
    for policy in POLICIES:
        prefix = policy + "_"
        hits = [r for r in rows if r[prefix + "outcome"] == "detected"]
        misses = sum(r[prefix + "outcome"] == "not_detected" for r in rows)
        unknown = len(rows) - len(hits) - misses
        result.update({prefix + "detected": len(hits), prefix + "not_detected": misses,
                       prefix + "indeterminate": unknown, prefix + "delay_n": len(hits),
                       prefix + "recall": None if unknown else len(hits) / len(rows)})
        for bound in ("lower_seconds", "upper_seconds"):
            delays = [float(r[prefix + "first_certain_delay_" + bound]) for r in hits]
            result[prefix + "median_delay_" + bound] = median(delays) if delays else None
    result["recall_difference_qualified_minus_raw"] = (
        None if pairs["indeterminate"] else (pairs["qualified_only"] - pairs["raw_only"]) / len(rows))
    common = [float(r["delay_difference_qualified_minus_raw_seconds"]) for r in rows if r["paired_outcome"] == "both"]
    result["paired_delay_n"] = len(common)
    result["median_paired_delay_difference_seconds"] = median(common) if common else None
    return result


def alert_summary(rows):
    totals = {key: sum(int(r[key]) for r in rows) for key in REFERENCE}
    totals.update(lots=len({r["lot_index"] for r in rows}), lot_service_pairs=len(rows))
    seconds, windows = totals["eligible_reference_seconds"], totals["eligible_windows"]
    policies = {}
    for policy in POLICIES:
        p = {}
        for key in POLICY_TOTALS:
            values = [r[policy + "_" + key] for r in rows]
            p[key] = fsum(map(float, values)) if key == "alert_seconds" else sum(map(int, values))
        p["false_openings_per_hour"] = 3600 * p["false_openings"] / seconds if seconds else None
        p["time_in_alert_pct"] = 100 * p["alert_seconds"] / seconds if seconds else None
        p["decision_coverage_pct"] = 100 * p["known_windows"] / windows if windows else None
        p["abstention_seconds"] = 15 * p["abstention_windows"]
        totals.update({policy + "_" + key: value for key, value in p.items()})
        policies[policy] = p
    for key, raw in policies["raw"].items():
        qualified = policies["qualified"][key]
        totals["delta_" + key] = None if raw is None or qualified is None else qualified - raw
    return totals


def verify_summary(details, published, keys, pooled, summarize):
    groups = defaultdict(list)
    for row in details:
        for service in (row["resource_id"], pooled):
            key = tuple(service if k == "resource_id" else row[k] for k in keys)
            groups[key].append(row)
    for row in published:
        key = tuple(row[k] for k in keys)
        require(key in groups, f"Unexpected or duplicate summary row: {key}")
        calculated = summarize(groups.pop(key))
        require(set(row) == set(keys) | set(calculated), f"Summary columns differ for {key}")
        for field, value in calculated.items():
            cell = row[field]
            matches = cell == "" if value is None else isclose(float(cell), value, abs_tol=1e-10, rel_tol=1e-12)
            require(matches, f"{key} {field}: published {cell!r}, recalculated {value!r}")
    require(not groups, f"Missing summary rows: {list(groups)}")


def main():
    episodes, f4, alerts, rates = read_tables()
    verify_design(episodes, alerts)
    verify_summary(episodes, f4, ("resource_id", "model"), "all", f4_summary)
    verify_summary(alerts, rates, ("condition", "resource_id", "model"), "all_services", alert_summary)
    # The paper reports this descriptive sensitivity check for the retrospectively reconciled backup.
    def retained(rows):
        return [r for r in rows if r["model"] == "if_score" and r["lot_index"] != "2"]

    d = f4_summary(retained(episodes))
    a = alert_summary([r for r in retained(alerts) if r["condition"] == N1])
    observed = (d["episodes"], d["raw_detected"], d["qualified_detected"],
                a["raw_false_openings"], a["qualified_false_openings"], a["eligible_reference_seconds"])
    require(observed == (6, 4, 0, 6, 0, 1065), f"Post hoc run-2 exclusion differs from the paper: {observed}")
    print(f"Verified four CSV fingerprints and all {len(f4)} F4 and {len(rates)} alert summary rows.")
    print("Excluding run 2 (IF): F4 detections 4/6 vs 0/6; N1 false openings 6 vs 0 in 1,065 service-seconds.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        sys.exit(f"Verification failed: {error}")
