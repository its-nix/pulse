"""Constants mirrored from the PRD (AU-2026-054) §9.2 and CONTEXT.md, not
imported from backend/ — this package has no runtime dependency on the
backend service (design spec §1). If these values change in the PRD/backend,
update here too; drift is a doc problem to catch in review, not something
this package can detect automatically.
"""

VIBRATION_WARNING_MM_S = 4.5  # PRD §9.2
VIBRATION_CRITICAL_MM_S = 7.1  # PRD §9.2, ISO 10816-3 Group II

LINE_FREQ_HZ = 50.0  # Israel grid frequency
