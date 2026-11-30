# Experimental data and verification

This artifact accompanies *Alert Abstention for Kubernetes Incident Detection under Incomplete CPU and Memory Telemetry*. The primary study contributes 24 audited CSV exports from [run 1](tables/lot-01), [run 2](tables/lot-02), and [run 4](tables/lot-04). Each run covers 580 consecutive 15-second windows on three services, with three fault injections and one benign interruption of resource telemetry.

The [crossed follow-up](crossed/) contributes four further tables and a separate verifier for the comparison of pod deletion and benign telemetry loss on two target services. Its four runs have their own identifiers and denominators.

| Research question | Results per run | Supporting observations |
| --- | --- | --- |
| RQ1. New alerts within 120 seconds of injection | `rq1.csv` | `rq1_openings.csv` |
| RQ2. False alerts and decision coverage | `rq2.csv` | `rq2_reference_windows.csv` |
| RQ3. Paired average precision under missing telemetry | `rq3.csv` | `rq3_observations.csv` |
| RQ4. HTTP impact during fault exposure | `rq4.csv` | `rq4_windows.csv` |

Download the revision cited in the article and run the following command from the directory containing [verify.py](verify.py). It uses the Python 3 standard library.

```sh
python -B verify.py
```

The verifier checks the SHA-256 fingerprint of every CSV and the run and test identifiers in its rows. It then applies the four aggregation functions from the study analysis to the per-run results and compares their outputs with [reference.json](reference.json). The reference contains the CSV fingerprints and RQ1–RQ4 results from the audited study synthesis.

In the tables, `raw` means the threshold alone and `qualified` means the same threshold with quality-based abstention. The native `local-dev-` session names were retained when the runs were prospectively registered for testing. The `study_split` and `synthetic` fields identify the physical test observations. Run 1 completed collection and recovery before an interruption during export. Its eight reconstructed tables were checked against the archived records.

## Protocol, MVP version and thresholds

The [original French protocol](protocol/PROTOCOLE.md.txt) defines the four planned run orders, the two RQ3 populations, and the rules for RQ1–RQ4. Its original heading says “fiche à valider”. The study's decision register records approval of those exact bytes on 28 November 2026. The verifier checks the protocol against its recorded SHA-256. The text copy retains the original relative references to the study workspace.

The [freeze record](protocol/freeze.json) publishes selected fields from the local study records. The team froze `mvp-local-rq-v1` at 10:26:23 UTC on 28 November 2026, before the first run enrolled at 11:07:02 UTC. The record identifies the 235-file working-tree archive by SHA-256 and also gives its Git base commit. The archive included files outside the Git index. The record lists enrollment times and fingerprints for the three reported runs. These timestamps describe the local study history. This public release followed data collection.

The models were fitted on campaign C9 data. Campaign C10 selected the operating thresholds in phase L4 and verified them in phase L6. Both policies used the same inclusive cutoff for each primary detector. The remaining three variants supplied paired scores for RQ3, which used average precision across score thresholds.

| Detector or variant | Score key | Frozen cutoff |
| --- | --- | ---: |
| Full RF (primary) | `rf_score` | 0.9865102031100591 |
| IF, zero imputation (primary) | `if_score` | 0.2508432670243782 |
| RF, values only | `rf_values_score` | 0.9865102031100589 |
| RF, availability indicators only | `availability_rf_score` | 0.5017244520394905 |
| IF, median imputation | `if_median_score` | 0.2508432670243782 |

The run 4 controller used daemon logs to confirm when F1 CPU stress began. All three reported runs used the frozen models and thresholds. The fixed-prevalence analysis below was added after collection.

## Exploratory post hoc RQ3 sensitivity analysis

The verifier also recomputes average precision (AP) from the paired Isolation Forest scores in `rq3_observations.csv` (comparison A4). It checks AP for both published populations against `rq3.csv`. In population A, the 27 fault-exposed windows and 360 healthy nominal windows provide the baseline for each run. Population B adds 12 HTTP-healthy windows from the benign telemetry interruption (N1) on `lab/svc-01`.

To hold exposure prevalence and service counts constant, the script replaces 12 consecutive nominal windows on that service with all 12 N1 windows from the same run. It evaluates each possible placement within the 120 nominal windows. Each comparison has 27 exposed windows out of 387. AP is computed at distinct score thresholds, with tied scores entering together.

For each run the script reports how many of the 109 placements favor median imputation and the minimum and maximum AP difference (median minus zero, rounded to eight decimal places). It checks these results against `rq3_sensitivity` in [reference.json](reference.json). The overlapping placements reuse one observed N1 episode per run and describe sensitivity to the choice of nominal block.
