---
type: dataset
domain: research
tags: [benchmark, bearing-fault, compressor, acoustic, huggingface, track2]
task: "6hH4fJfjm392xr9x"
author: Lior-Nis
created: 2026-09-05
status: evergreen
sources: ["https://huggingface.co/datasets/EitaNis/iitk-compressor-bearing", "https://www.iitk.ac.in/idea/datasets/", "https://doi.org/10.1109/TR.2015.2459684"]
---

# IITK Compressor Bearing Acoustic Benchmark

The **equipment-axis** real-data benchmark for Track 2: acoustic recordings from a real single-stage reciprocating air compressor (5 HP / 415 V / 50 Hz / 1440 rpm belt-driven induction motor, pressure-switch duty cycling). Published on Hugging Face as `EitaNis/iitk-compressor-bearing` on 2026-08-27. It is the complement to [[nln-emp-compressor-bearing-benchmark]]: right machine, wrong sensor (one microphone, no current, no accelerometer).

## Origin and licence

- Verma, Sevakula, Dixit, Salour, "Intelligent Condition Based Monitoring using Acoustic Signals for Air Compressors", IEEE Trans. Reliability 65(1), 2016. Source: IITK IDEA lab.
- Licence is a **BSD-2-Clause-style grant** in the archive's `license.txt`: redistribution permitted with copyright notice and citation retained. Both are reproduced on the card, so the HF redistribution is compliant.

## Contents

- Eight classes at 225 recordings each (1,800 rows in `benchmark`, 320 in `raw`): healthy, bearing, and six compressor-native confounders (flywheel, piston ring, rider belt, leaking inlet valve, leaking outlet valve, non-return valve). Confounders carry `fault_type` null and `is_confounder` true.
- Features are deliberately **gain-invariant** (fractional band energies 0–200 through 2000–4000 Hz, kurtosis, crest factor, spectral centroid) to remove the recording-level shortcut.
- No severity grading, no run-to-failure, no session or microphone-position metadata, so no grouped split is possible.

## Why it matters

A reciprocating compressor imposes a strongly periodic load torque at the compression-cycle rate plus valve events. That nuisance structure is what will most likely break a bearing detector on the real product, and it is structurally absent from pump data. This dataset supplies the machine so that structure is exercised at least acoustically.

## Gotchas

- **Sample rate is unresolved**: paper says 50 kHz, files hold 50,000 samples, WAV headers say 16 kHz, no energy above ~4 kHz. `sample_rate_is_unverified` is true on every row. Published features do not depend on it; anything needing absolute frequencies must resolve it against 1440 rpm and the belt ratio first.
- **Separability is suspiciously high** (kurtosis AUC 0.961, `band_0_200_frac` 0.955). Same pattern that made CWRU "too easy". With no session metadata, a model may learn the sitting, not the fault. Treat a high score as necessary, not sufficient.

Related: [[compressor-bearing-benchmark-dataset-selection]], [[nln-emp-compressor-bearing-benchmark]], [[nilm-mcsa-fault-detection-strategy]]
