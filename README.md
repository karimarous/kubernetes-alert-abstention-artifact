# Experimental data and verification

This artifact accompanies *Alert Abstention for Kubernetes Incident Detection under Incomplete CPU and Memory Telemetry*. It contains the 24 audited CSV exports from [run 1](tables/lot-01), [run 2](tables/lot-02), and [run 4](tables/lot-04). Each run covers 580 consecutive 15-second windows on three services, with three fault injections and one benign interruption of resource telemetry.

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

## Exploratory post hoc RQ3 sensitivity analysis

The verifier also recomputes average precision (AP) from the paired Isolation Forest scores in `rq3_observations.csv` (comparison A4). It checks AP for both published populations against `rq3.csv`. In population A, the 27 fault-exposed windows and 360 healthy nominal windows provide the baseline for each run. Population B adds 12 HTTP-healthy windows from the benign telemetry interruption (N1) on `lab/svc-01`.

To hold exposure prevalence and service counts constant, the script replaces 12 consecutive nominal windows on that service with all 12 N1 windows from the same run. It evaluates each possible placement within the 120 nominal windows. Each comparison has 27 exposed windows out of 387. AP is computed at distinct score thresholds, with tied scores entering together.

For each run the script reports how many of the 109 placements favor median imputation and the minimum and maximum AP difference (median minus zero, rounded to eight decimal places). It checks these results against `rq3_sensitivity` in [reference.json](reference.json). The overlapping placements reuse one observed N1 episode per run and describe sensitivity to the choice of nominal block.
