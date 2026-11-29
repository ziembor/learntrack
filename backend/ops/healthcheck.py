"""Container healthcheck without curl: `python -m backend.ops.healthcheck http://127.0.0.1:8000/healthz`."""

import sys
import urllib.request

try:
    with urllib.request.urlopen(sys.argv[1], timeout=3) as r:  # noqa: S310 (fixed local URL)
        sys.exit(0 if r.status == 200 else 1)
except Exception:  # noqa: BLE001
    sys.exit(1)
