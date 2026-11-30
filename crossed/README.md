# Pod deletion and benign telemetry loss on two services

These four local Kubernetes test runs crossed pod deletion (F4) and a 180-second pause in CPU and memory collection (N1) with two targets, `svc-01` and `svc-04`. Each run applied all four combinations. Each combination occupied each slot position once across runs. HTTP probes continued during both interventions. A third service, `svc-06`, also contributed to the nominal reference. The study used the [frozen models and thresholds](../protocol/freeze.json) from the primary experiment.

| Published table | Unit |
| --- | --- |
| [F4 episodes](tables/f4_par_episode.csv) | One confirmed pod deletion and one model per row (16 rows, eight deletions) |
| [F4 summary](tables/f4_synthese.csv) | Per target and both targets, separately for RF and IF (six rows) |
| [N1 and nominal observations by run and service](tables/alertes_par_lot_service.csv) | One run, service, model, and observation condition per row (40 rows) |
| [N1 and nominal summaries](tables/alertes_synthese.csv) | Per service and pooled, separately by condition and model (14 rows) |

For each model, `raw` uses its fixed threshold. The `qualified` policy applies the same threshold when the original telemetry passes the quality checks. F4 detection requires a new alert on the target within 120 seconds. The delay bounds reflect uncertainty about the time of deletion. For N1, false openings, time in alert and decision coverage use the same eligible HTTP-healthy service time. Of 96 assigned target windows, 95 qualified for this reference (1,425 service-seconds). The dedicated nominal reference totals six service-hours.

From the repository root, run the following command with Python 3 and its standard library.

```sh
python -B crossed/verify.py
```

The [verifier](verify.py) checks the four files against their [SHA-256 fingerprints](sha256.json) and recalculates both summary tables from the episode and run-by-service tables. The detailed tables are the starting point for public reproduction. The original probe logs and individual service-window scores remain in the study archive.

Run 2 completed acquisition and export, but its inter-run backup missed its deadline. Its reconciled records come from the original registration. The verifier also reproduces the descriptive post hoc check excluding that run. For IF, the threshold alone then detected four of six deletions and opened six false alerts over 1,065 eligible N1 service-seconds. With abstention both counts were zero.
