---
type: dataset
domain: research
tags: [benchmark, bearing-fault, mcsa, vibration, iso-10816-3, huggingface, track2]
task: "6hH4fJfjm392xr9x"
author: Lior-Nis
created: 2026-09-05
status: evergreen
sources: ["https://huggingface.co/datasets/EitaNis/nln-emp-compressor-bearing", "https://doi.org/10.4121/2b61183e-c14f-4131-829b-cc4822c369d0.v4", "https://data.4tu.nl/datasets/2b61183e-c14f-4131-829b-cc4822c369d0"]
---

# NLN-EMP Compressor Bearing Benchmark

The **sensor-axis** real-data benchmark for Track 2: the only public bearing-fault dataset found that carries **motor phase current alongside vibration** on mains-fed (50 Hz) induction motors, so it can exercise MCSA, not just vibration. Published on Hugging Face as `EitaNis/nln-emp-compressor-bearing` on 2026-08-27.

## Origin and licence

- Royal Netherlands Navy / University of Twente, 4TU.ResearchData (Bruinsma, Geertsma, Loendersloot, Tinga 2024). **CC0 1.0** — verified via the record, DataCite SPDX, and the archive README. Commercial use and redistribution unconditional.
- Machines: 11 kW / 1470 rpm and 22 kW / 2950 rpm induction motors driving centrifugal pumps against a discharge valve. Three-phase current, three-phase voltage, five accelerometers, all synchronous at 20 kHz. Outer-race defects at three graded severities, plus non-bearing confounders (broken rotor bar, stator short, cavitation, misalignment, soft foot).

## What was published (subset, not cherry-picked)

- Motor-2 at 100% speed only (4-pole 1470 rpm is the closer compressor analogue; current is measured after the VFD so lower speeds shift the fundamental below 50 Hz). Motor-end accelerometers only. Outer race only, to match the BPFO-only synthetic generator.
- Configs: `benchmark` (8,748 windows, single `test` split) and `raw` (540 rows, includes confounders with `fault_type` null).
- Vibration converted to the product's measurand: ISO 10816-3 10–1000 Hz velocity RMS in mm/s via frequency-domain integration. Envelope-demodulation features (`envelope_snr`, `envelope_peak_hz`, `resonance_band_rms_g`) published alongside — see [[iso-velocity-rms-cannot-see-early-bearing-defects]] for why that matters.
- Label columns mirror the synthetic generator's schema (`fault_type`, `severity`, `rul_days`, `reaches_critical`) and are deliberately **null** where the concept does not exist in real data (no run-to-failure, no continuous severity).
- 6309 motor bearing: BPFO order 3.037, so 74.9 Hz at 1480 rpm; MCSA sidebands at roughly 24.9 Hz and 124.9 Hz. Recovered envelope peak ~75.4 Hz confirms the defect identity.

## Gotchas

- **Group any fine-tuning split by `source_file`.** Windows from one capture share a bearing and mounting; a row-level shuffle leaks the answer.
- **Use `motor_driven_end_vertical` as the primary channel.** Pooling all three channels dilutes envelope AUC from 0.998 to 0.813; the axial channel is weak on everything.
- ISO zone class balance is 100% "healthy" on this 11 kW set — a property of the machine size versus Group 2 limits, not evidence about compressor degradation.
- The conversion script `bench/scripts/build_nln_emp_repo.py` cited by the card is **not in the pulse repo** as of 2026-09-05; it lives only in the author's local checkout.

## What it does not validate

Pumps, not compressors; single-machine current, not panel aggregate; steady state only; machined defects, not grown ones. See [[no-public-dataset-pairs-panel-aggregate-current-with-fault-labels]] and [[compressor-bearing-benchmark-dataset-selection]].

Related: [[compressor-bearing-benchmark-dataset-selection]], [[iitk-compressor-bearing-acoustic-benchmark]], [[pdm-synth-compressor-bearing-dataset]], [[nilm-mcsa-fault-detection-strategy]]
