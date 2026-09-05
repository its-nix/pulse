---
type: decision
domain: research
tags: [benchmark, datasets, bearing-fault, track2, sim2real, huggingface]
task: "6hH4fJfjm392xr9x"
author: Lior-Nis
created: 2026-09-05
status: evergreen
sources: ["https://huggingface.co/datasets/EitaNis/nln-emp-compressor-bearing", "https://huggingface.co/datasets/EitaNis/iitk-compressor-bearing", "https://huggingface.co/datasets/EitaNis/pdm-synth-compressor-bearing"]
---

# Compressor Bearing Benchmark Dataset Selection

Closes Todoist "Find a benchmark dataset" (done by Eitan, 2026-08-27). The sim-to-real evaluation for [[nilm-mcsa-fault-detection-strategy]] uses **two complementary real benchmarks plus the published synthetic pretraining set**, all on Hugging Face under `EitaNis/`, because no single public dataset has both the right machine and the right sensors.

## Decision

| role | dataset | why |
| --- | --- | --- |
| sensor axis (current + vibration) | [[nln-emp-compressor-bearing-benchmark]] | only public bearing set with mains-fed motor current; CC0 |
| equipment axis (real compressor) | [[iitk-compressor-bearing-acoustic-benchmark]] | real reciprocating compressor with its load ripple; acoustic only |
| pretraining | [[pdm-synth-compressor-bearing-dataset]] | exact bytes the model saw, CC BY 4.0 |

## Rejected

- **CWRU, IMS, FEMTO/PRONOSTIA, MFPT, XJTU-SY**: vibration only, cannot exercise MCSA. CWRU is additionally known to be "too easy".
- **Paderborn KAt**: has current, but an inverter-fed 425 W PMSM whose fundamental is set by the VFD, not the grid; licensed CC BY-NC, incompatible with a commercial product.

## Conventions the benchmarks impose

- Label schema mirrors the synthetic generator (`fault_type`, `severity`, `rul_days`, `reaches_critical`) and is null where the concept has no real-data meaning. The evaluation harness must treat null as "unexercised", not as a class.
- Both real sets are single `test` splits. They score a model trained elsewhere; if fine-tuning, group by `source_file` (NLN-EMP) and accept that IITK cannot be grouped.
- Scores must be reported with the scope caveats in [[no-public-dataset-pairs-panel-aggregate-current-with-fault-labels]].

## Open follow-ups

- The dataset build scripts (`bench/scripts/build_nln_emp_repo.py` and the IITK equivalent) are not committed to the pulse repo. They should be, so the conversions are reproducible by the team.
- Downstream Todoist tasks now unblocked: "Evaluate on a small dataset" (6hGqv9v8M9QxC2CQ) and "Benchmark against pretrained models" (6hGqvGh6jCH97Cgx).

Related: [[nilm-mcsa-fault-detection-strategy]], [[iso-velocity-rms-cannot-see-early-bearing-defects]], [[physics-composed-synthetic-aggregate-pattern]]
