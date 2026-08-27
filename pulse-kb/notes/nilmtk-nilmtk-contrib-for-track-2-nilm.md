---
type: finding
domain: engineering
tags: ["tech-stack", "build-vs-buy", "nilm", "nilm-track2", "nilmtk", "python-version-conflict", "defer"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://api.github.com/repos/nilmtk/nilmtk", "https://api.github.com/repos/nilmtk/nilmtk-contrib", "https://raw.githubusercontent.com/nilmtk/nilmtk/master/README.md", "https://raw.githubusercontent.com/nilmtk/nilmtk/master/pyproject.toml", "https://raw.githubusercontent.com/nilmtk/nilmtk-contrib/master/README.md", "https://raw.githubusercontent.com/nilmtk/nilmtk-contrib/master/pyproject.toml", "https://raw.githubusercontent.com/nilmtk/nilmtk-contrib/master/Dockerfile", "https://github.com/nilmtk/nilmtk-contrib/commits/master", "https://nilmtk.github.io/", "backend/pyproject.toml, backend/Dockerfile"]
---

# NILMTK / NILMTK-contrib for Track 2 NILM

## Related in-flight work

The Todoist task ["Create a literature survey of what is done in the PDM and NILM field"](https://app.todoist.com/app/task/create-a-literature-survey-of-what-is-done-in-the-pdm-and-nilm-field-6hHG4cP8wHcWJFXQ) (id `6hHG4cP8wHcWJFXQ`) covers NILM *datasets* (REDD/UK-DALE/PLAID) and *disaggregation algorithms* (seq2point/seq2seq, GAN-based) as a separate research thread. This note deliberately does not re-derive that — it evaluates NILMTK/nilmtk-contrib purely as a *tool* (maturity, licensing, integration cost), which is the natural target implementation for whatever algorithm that survey recommends.

## Current state

Pulse has no disaggregation pipeline today — Track 2 (NILM) is ~6 months out per the roadmap, and the live v0.1 prediction stack (deterministic rule engine + rolling-regression forecaster) is unrelated to load disaggregation. This evaluation is greenfield build-vs-buy for a future capability, not a migration off an existing custom NILM stack.

## Constrained pick (fits the 8GB VPS)

**NILMTK core** (the data/eval layer: dataset converters, lazy/chunked HDF5 meter access, resampling, accuracy metrics) **+ nilmtk-contrib's `classical` extra only** (AFHMM/AFHMM_SAC/TorchAFHMM/DSC via `hmmlearn`+`cvxpy`). **Explicitly exclude nilmtk-contrib's `torch` deep-learning extra** from the production VPS. NILMTK core is genuinely lightweight and designed for constrained memory: it is lazy and loads data in chunks so it "can work with arbitrarily large datasets… without choking your system" ([nilmtk.github.io](https://nilmtk.github.io/)), and its dependency list is just numpy/pandas/scipy/scikit-learn/tables/h5py/hmmlearn/networkx — no deep-learning runtime. The classical algorithms in nilmtk-contrib are CPU-cheap statistical models, not neural nets, so they're a safe production-inference add. The rest of nilmtk-contrib's model zoo (BERT, TSMixer, TimesNet, Reformer, NILMFormer, PatchTST, ConvLSTM — 30+ architectures per its README) pulls in a full PyTorch stack (`torch>=2.0,<2.7`) whose training footprint is not something to run on a shared 8GB box that also hosts the production API and TimescaleDB. **There's also a hard version conflict**: nilmtk-contrib's `pyproject.toml` pins `python>=3.11,<3.12` (Python 3.11 only), while Pulse's backend requires `python>=3.12` (confirmed in `backend/pyproject.toml` and `backend/Dockerfile`'s `python:3.12-slim` base) — nilmtk-contrib cannot be pip-installed into the existing monolith's environment; it needs its own isolated Python 3.11 container/venv even for the lightweight classical path.

## Unconstrained pick (best-in-class regardless of footprint)

**NILMTK + nilmtk-contrib's full `all` extra** (PyTorch backend, complete 30+-model zoo, plus the classical FHMM family), trained on separate GPU/CPU capacity outside the production VPS. Same tool family as the constrained pick — there is no better-maintained, broader open-source NILM data+model ecosystem to switch to instead. Evidence of health: `nilmtk` (945 stars, 486 forks, Apache-2.0) shows commits as recent as 2026-07-20 and a stated "deliberate modernization effort" that dropped legacy Python 3.6/Anaconda paths in favor of `uv`+Python 3.11+. `nilmtk-contrib` (142 stars) shows even more active 2026 development — commits through 2026-08-04 adding a solver-free TorchAFHMM adapter, deterministic WindowGRU training, CUDA-determinism fixes — and states "PyTorch is the maintained backend for neural and state-space models" with old TensorFlow implementations removed. Both repos are Apache-2.0, not archived.

## Migration cost

**Low-to-Medium.** Low because there is no existing bespoke Pulse NILM/disaggregation code to migrate away from — net-new integration, not rip-and-replace. Medium because of concrete integration friction: **(1)** nilmtk-contrib's hard Python-3.11-only pin forces a separate isolated container in docker-compose rather than a `pip install` into the existing monolith venv; **(2)** NILMTK's data layer is file-based (datasets converted to a local HDF5 store), so bridging TimescaleDB's ingested meter data into NILMTK's DataStore/meter-metadata model requires a custom conversion step; **(3)** the deep-learning half of nilmtk-contrib requires training off the production VPS (dev machine or a burst cloud GPU instance), meaning the deployment design must separate "train once, ship a small trained-model artifact for inference" from "the training toolchain itself," which never touches the 8GB box. None of this is architecturally risky (no Kafka/K8s/ThingsBoard-shaped infra involved — closer to "add one more optional container"), but it is real integration work, not a drop-in.

## Recommendation

**Defer.** Trigger: when Track 2 (NILM) work actually kicks off (~6 months out) and the dataset/algorithm-selection task has picked a target algorithm family. At that point: adopt NILMTK core + nilmtk-contrib's `classical` extra as day-one infrastructure on the VPS (mature — 2013-origin lineage, actively modernized in 2026, lightweight, lazy/chunked, no reason to hand-roll HDF5 converters, meter metadata, or NILM accuracy metrics) inside its own isolated Python 3.11 container to sidestep the version conflict with the 3.12 backend. Treat nilmtk-contrib's full PyTorch model zoo as an off-box, train-elsewhere dependency introduced only if/when classical FHMM-family baselines prove insufficient — never install the `torch` extra on the production 8GB VPS. **This is explicitly not a Kafka/ThingsBoard/K8s-shaped recommendation**: NILMTK's core footprint is a handful of Python packages and a local HDF5 file, so it doesn't reintroduce the infra-mismatch failure mode of the earlier rejected implementation.

## Sources

- https://api.github.com/repos/nilmtk/nilmtk
- https://api.github.com/repos/nilmtk/nilmtk-contrib
- https://raw.githubusercontent.com/nilmtk/nilmtk/master/README.md
- https://raw.githubusercontent.com/nilmtk/nilmtk/master/pyproject.toml
- https://raw.githubusercontent.com/nilmtk/nilmtk-contrib/master/README.md
- https://raw.githubusercontent.com/nilmtk/nilmtk-contrib/master/pyproject.toml
- https://raw.githubusercontent.com/nilmtk/nilmtk-contrib/master/Dockerfile
- https://github.com/nilmtk/nilmtk-contrib/commits/master
- https://nilmtk.github.io/
- backend/pyproject.toml, backend/Dockerfile (local repo files)

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[sense-home-energy-disaggregation]] [[bidgely-utilityai-nilm]] [[verdigris-electrical-ground-truth-for-data-centers]] [[mqtt-broker-choice-mosquitto-vs-emqx]]
