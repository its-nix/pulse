---
type: gotcha
domain: research
tags: [nilm, mcsa, datasets, benchmark, track2, validation-gap]
task: "6hH4fJfjm392xr9x"
author: Lior-Nis
created: 2026-09-05
status: evergreen
sources: ["https://huggingface.co/datasets/EitaNis/nln-emp-compressor-bearing"]
---

# No Public Dataset Pairs Panel Aggregate Current With Fault Labels

The Track 2 claim is "recover a compressor bearing signature from the **panel-level aggregate** current". The 2026-08 dataset search established that **no public dataset can evidence that claim**, so a good score on [[nln-emp-compressor-bearing-benchmark]] licenses a narrower statement: the signature was recovered from *one motor's own* supply current.

## What was checked

- kHz-rate aggregate datasets (BLOND, UK-DALE, SustDataED2, PLAID): no fault labels.
- Building-aggregate datasets with real per-appliance fault labels: 8-second power, four orders of magnitude too slow to resolve a sideband, and the faults are behavioural, not mechanical.
- Industrial datasets that discarded the signal before release: IMDELD captures 8 kSps but publishes a 1 Hz downsample; SPARK samples at 12.8 kHz but publishes only harmonic orders 2–31. Bearing sidebands sit at `f_line ± BPFO`, which is not an integer harmonic, so that decomposition throws away exactly the needed component.
- A targeted DataCite query for compressor / chiller / heat-pump datasets with motor current returned a single hit, at 1 Hz, below Nyquist for the 50 Hz carrier itself.

## Three more gaps no public data closes

1. **Equipment class**: real benchmarks are pumps; a compressor's compression-cycle load ripple modulates stator current in the same low-order region as bearing sidebands, so the dominant nuisance is structurally absent.
2. **Duty cycle**: steady state only. MCSA resolution is 1/T and wants tens of seconds of stationary record; start transients and short runs are unmeasured.
3. **Degradation**: machined defects, not grown ones. RUL and time-to-threshold outputs stay unvalidated.

## Implication

The summation step is validated only against synthetic ground truth ([[pdm-synth-compressor-bearing-dataset]]) until the physical Arduino experiment (Todoist 6hHG4wmvJGfVQmCx) collects real aggregate current. Do not report benchmark scores as evidence for the aggregate claim.

Related: [[compressor-bearing-benchmark-dataset-selection]], [[nilm-mcsa-fault-detection-strategy]], [[physics-composed-synthetic-aggregate-pattern]]
