---
type: pattern
domain: engineering
tags: [nilm, synthetic-data, pdm, signal-generation]
task: "6hJ5jJRr77ffG7jx"
author: Lior-Nis
created: 2026-08-20
status: draft
sources: [docs/superpowers/specs/2026-08-20-synthetic-data-generator-design.md]
---

# Physics-Composed Synthetic Aggregate Pattern

When a synthetic dataset needs to train or validate a **disaggregation** model
(NILM-style — recovering per-load signals from one aggregate meter), generate
the aggregate signal by **simulating each individual load's physics and
summing them**, not by curve-fitting the aggregate directly.

This sounds obvious once stated but is easy to skip: the existing demo
simulator (`backend/app/simulator/`) is a good example of the *wrong* pattern
for this purpose — it curve-fits each measured parameter's value directly
against a demo timeline, which is correct for its purpose (presentable live
demos, engine regression fixtures) but produces an aggregate that was never
actually composed from anything, so it can't validly serve as
disaggregation-model training data. See [[nilm-mcsa-fault-detection-strategy]]
for why the aggregate needs to be genuinely compositional here.

The payoff of doing it the compositional way: you get `(aggregate,
per-load-ground-truth)` pairs for free, which is exactly the training/eval
shape a disaggregation model needs — and you get a free validation check
("is the target load's signature actually separable from what it's summed
into?") that a directly-curve-fit aggregate can't even ask.

**A second, related pattern from the same design**: when the ground truth is
a simulation and you know a trajectory's whole future in advance, don't force
a choice between label types (classification / regression / discrete-state).
Model one canonical continuous ground-truth state (e.g. fault severity 0→1)
and derive every requested label type — fault-type, remaining-useful-life,
threshold-state — as a computed *view* of that one state. Nearly free once
you have the trajectory, and keeps every label type mutually consistent by
construction.

Related: [[nilm-mcsa-fault-detection-strategy]], [[pdm-synth-compressor-bearing-dataset]]
