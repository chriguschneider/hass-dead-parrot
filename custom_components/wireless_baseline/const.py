"""Constants for Wireless Baseline."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "wireless_baseline"
# Keep in sync with manifest.json (guarded by tests/test_metadata.py).
VERSION = "0.0.1"

# How often every device is compared with its usual level. The daily history
# is read once a day and the 24-hour mean once an hour; see coordinator.py.
CHECK_INTERVAL = timedelta(minutes=5)

RADIO_WIFI = "wifi"
RADIO_BLUETOOTH = "bluetooth"

# docs/upstream.md, "Not a device's link quality": Bermuda tracks distance and
# a phone (mobile_app) moves. The Z-Wave controller's noise sensors have no
# `bluetooth` or `mac` connection and are never picked up.
EXCLUDED_PLATFORMS = frozenset({"bermuda", "mobile_app"})
