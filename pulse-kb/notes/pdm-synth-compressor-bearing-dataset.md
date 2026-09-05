---
type: dataset
domain: research
tags: [synthetic-data, bearing-fault, mcsa, nilm, iso-10816-3, huggingface, track2, pretraining]
task: "6hH4fJfjm392xr9x"
author: Lior-Nis
created: 2026-09-05
status: evergreen
sources: ["https://huggingface.co/datasets/EitaNis/pdm-synth-compressor-bearing", "https://github.com/Lior-Nis/pulse/tree/main/synth"]
---

# PdM Synth Compressor Bearing Dataset

The published **pretraining half** of the sim-to-real study: the bulk Parquet export of the `synth` package (see [[physics-composed-synthetic-aggregate-pattern]]), pushed to Hugging Face as `EitaNis/pdm-synth-compressor-bearing` on 2026-08-27 under **CC BY 4.0**. Published so the transfer claim can be checked against the exact bytes the model saw, not a regeneration.

## Contents

- 2,000 randomised compressor instances (rated power, shaft speed, ball count, pitch and ball diameter, contact angle) each simulated over a randomised degradation trajectory (onset day, duration, accelerating-growth exponent). One canonical scalar `severity` 0→1 drives both channels.
- `scalar` config: 26,000 rows — ISO 10816-3 velocity RMS plus derived labels. 50.4% of rows carry a defect, 13.6% are at critical.
- `nilm` config: 5,200 rows — 50 Hz fundamental with `f_line ± BPFO` sidebands, summed with a background-load model (business-hours duty cycle, odd harmonics, broadband noise). `background_current` is not stored; it is `aggregate_current − compressor_current`. 99.9% of rows past severity 0.5 are `separable` under the harness SNR threshold.
- Labels are all views of the one trajectory: `fault_type`, `threshold_state` (ISO 4.5 / 7.1 mm/s applied to the *noisy* RMS), `rul_days` (closed-form crossing of the *noiseless* trajectory), `reaches_critical`.
- Splits 70/10/20 **grouped by instance index**, reproducible without an index file.

## Limitations to carry into any result

Parametric signal model, not an electromagnetic motor simulation; sideband-to-fundamental ratio is order-of-magnitude plausible, not calibrated; outer-race only; stand-in background load; 50 Hz throughout. The sim-to-real gap is exactly what [[nln-emp-compressor-bearing-benchmark]] and [[iitk-compressor-bearing-acoustic-benchmark]] exist to measure.

Related: [[physics-composed-synthetic-aggregate-pattern]], [[compressor-bearing-benchmark-dataset-selection]], [[nilm-mcsa-fault-detection-strategy]]
