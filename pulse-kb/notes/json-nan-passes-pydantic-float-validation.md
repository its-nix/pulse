---
type: gotcha
domain: engineering
tags: [pydantic, fastapi, ingest, validation]
author: Lior-Nis
created: 2026-09-28
status: draft
---

# JSON NaN Passes Pydantic Float Validation

A device (or Python's `json.dumps`, which emits them by default) can send the
bare tokens `NaN`, `Infinity` and `-Infinity`. Both `json.loads` and pydantic v2's
`model_validate_json` accept them, and a plain `float` field validates them
without error (`allow_inf_nan` defaults to true). So a `value: float` field does
**not** guarantee a finite number.

The ingest endpoint (`app/ingest/service.py`) checks `math.isfinite` per reading
and rejects with `non_finite` rather than failing the whole batch, so one bad
sensor sample never holds up a gateway's buffer. Anywhere else that stores
device values needs the same explicit check (or `Field(allow_inf_nan=False)` when
a whole-body 422 is the behavior you want).

Related: [[deterministic-prediction-engine]]
