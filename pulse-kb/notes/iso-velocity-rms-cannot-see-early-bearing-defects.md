---
type: finding
domain: research
tags: [bearing-fault, vibration, iso-10816-3, envelope-analysis, thresholds, track2, product-risk]
task: "6hH4fJfjm392xr9x"
author: Lior-Nis
created: 2026-09-05
status: evergreen
sources: ["https://huggingface.co/datasets/EitaNis/nln-emp-compressor-bearing"]
---

# ISO Velocity RMS Cannot See Early Bearing Defects

Building [[nln-emp-compressor-bearing-benchmark]] produced one result that matters more than the benchmark itself: **the ISO 10816-3 measurand our product actually reads does not separate seeded outer-race bearing defects at all**, while envelope demodulation of the 2–7 kHz resonance band separates them by 20–70×.

## Evidence (NLN-EMP, motor-2, 100% speed)

| condition | ISO velocity RMS (mm/s) | envelope SNR at BPFO |
| --- | --- | --- |
| healthy 1 / 2 / 3 | 0.76 / 0.98 / 0.79 | 7 / 4 / 4 |
| bpfo severity 1 / 2 / 3 | 0.64 / 0.71 / 0.67 | 119 / 282 / 158 |

Every window lands in ISO zone "healthy". Faulted conditions are marginally *lower* than healthy ones. Per-channel AUC on the driven-end vertical accelerometer: ISO RMS 0.046 (inverted, far below chance), envelope SNR 0.998.

## Why

A small raceway defect adds no low-frequency energy. Each rolling-element impact rings the structure at a few kHz, and it is the *rate* of impacts (BPFO, ~75 Hz here) that identifies the fault. Broadband 10–1000 Hz RMS integrates that away.

## Consequence for Pulse

- The deterministic engine ([[deterministic-prediction-engine]]) watching `vibration_rms_mm_s` against 4.5 / 7.1 mm/s **would not have raised anything** on any of these defects. ISO zones remain correct for late-stage, high-energy degradation, but they are not an early-warning signal.
- Any model evaluated on the ISO feature alone should be expected to score near chance, and that is a property of the measurand, not the model.
- Early bearing detection needs either envelope features from the kHz band (requires raw acceleration, not the RMS the sensor pipeline stores) or the MCSA sideband path of [[nilm-mcsa-fault-detection-strategy]]. This is the strongest argument yet for the MCSA track.

Related: [[nln-emp-compressor-bearing-benchmark]], [[deterministic-prediction-engine]], [[nilm-mcsa-fault-detection-strategy]]
