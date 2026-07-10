"""Generate a VAPID keypair for Web Push (Plan 5 Task 7, spec §4.4).

Run: `python -m app.notify.gen_vapid`. Prints `VAPID_PRIVATE_KEY=...` /
`VAPID_PUBLIC_KEY=...` lines ready to paste into `.env` / `deploy/.env`.

Keys are emitted as raw URL-safe-base64 EC scalars (32-byte private value /
65-byte uncompressed public point) rather than PEM — that's the exact string
form `pywebpush.webpush(vapid_private_key=...)` accepts directly (it detects
"not a file path" and calls `py_vapid.Vapid.from_string`, which round-trips
raw base64url for a 32-byte key), so `app.core.config.settings` just holds
these two strings verbatim with no PEM/file handling anywhere in the runtime
path. `VAPID_PUBLIC_KEY` is also what `GET /api/push/vapid-key` hands the
frontend to pass to `PushManager.subscribe({applicationServerKey: ...})`
(same raw-base64url convention the browser Push API expects).
"""

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from py_vapid.utils import b64urlencode


def generate_vapid_keypair() -> tuple[str, str]:
    """Pure: returns (private_key_b64url, public_key_b64url)."""
    vapid = Vapid02()
    vapid.generate_keys()
    private_raw = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    public_raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64urlencode(private_raw), b64urlencode(public_raw)


def main() -> None:
    private_key, public_key = generate_vapid_keypair()
    print(f"VAPID_PRIVATE_KEY={private_key}")
    print(f"VAPID_PUBLIC_KEY={public_key}")


if __name__ == "__main__":
    main()
