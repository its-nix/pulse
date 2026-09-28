"""Wire contract of `POST /api/ingest/v1/readings` (ingestion spec §4.1–4.2).

Envelope-level problems (not JSON, unknown fields, a naive `sent_at`, a
`quality` outside 0..2, a non-numeric `value`) fail the whole body with 422:
that is contract drift and must fail loudly (§9). Everything that can be wrong
with ONE reading while the adapter is otherwise healthy — an unmapped key, a
unit mismatch, a timestamp without an offset or out of bounds, a NaN — is
checked per reading by `app.ingest.service` and reported in `rejected`, so one
bad reading never holds up a device's whole buffer. That is why `ts` is a raw
string here, not a `datetime`.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

MAX_BODY_BYTES = 1_000_000
MAX_READINGS = 5_000


class RejectReason(StrEnum):
    UNKNOWN_POINT = "unknown_point"
    UNIT_MISMATCH = "unit_mismatch"
    BAD_TS = "bad_ts"
    TOO_OLD = "too_old"
    TOO_FAR_FUTURE = "too_far_future"
    NON_FINITE = "non_finite"
    SOURCE_MISMATCH = "source_mismatch"


class ReadingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point: str = Field(max_length=64)
    # RFC 3339 with an explicit offset; validated per reading (`bad_ts`).
    ts: str = Field(max_length=64)
    # Finite-checked per reading (`non_finite`); JSON `NaN`/`Infinity` parse.
    value: float
    unit: str = Field(max_length=16)
    # 0 good, 1 device-flagged suspect, 2 interpolated/estimated by gateway.
    quality: int = Field(default=0, ge=0, le=2)


class ReadingsBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The gateway's clock at send time; used only to measure skew (§4.6).
    sent_at: AwareDatetime
    readings: list[ReadingIn]


class Rejected(BaseModel):
    index: int
    reason: RejectReason
    point: str


class IngestResult(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[Rejected]


def parse_reading_ts(raw: str) -> datetime | None:
    """`raw` as an aware datetime, or None if unparseable or offset-less.

    An offset-less timestamp is rejected rather than assumed UTC: an Israeli
    device might be sending local time (§4.1).
    """
    try:
        ts = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if ts.tzinfo is None or ts.utcoffset() is None:
        return None
    return ts
