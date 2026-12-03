"""Test-wide environment guarantees.

Tests that exercise the real middleware build it explicitly (see
tests/integration/test_auth.py). The default FastAPI app imported from
schemadrift.main gets auth disabled here so contract tests can exercise
routers via dependency overrides; no test should rely on this for security
behavior.
"""

import os

os.environ.setdefault("SCHEMADRIFT_AUTH_MODE", "disabled")
