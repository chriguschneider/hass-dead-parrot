"""Constants for Wireless Baseline."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "wireless_baseline"
# Keep in sync with manifest.json (guarded by tests/test_metadata.py).
VERSION = "0.0.1"

# How often every device is compared with its usual level. The daily history
# is read once a day and the 24-hour mean once an hour; see coordinator.py.
CHECK_INTERVAL = timedelta(minutes=5)

# ADR-0003: gone = `unavailable` for 5 minutes, not counted in the first 10
# minutes after Home Assistant started or while the device's integration is
# not loaded.
GONE_AFTER = timedelta(minutes=5)
STARTUP_GRACE = timedelta(minutes=10)

# Dispatcher signal with one `incidents.Step`, sent once per step.
SIGNAL_STEP = f"{DOMAIN}_step"

RADIO_WIFI = "wifi"
RADIO_BLUETOOTH = "bluetooth"

# docs/upstream.md, "Not a device's link quality": Bermuda tracks distance and
# a phone (mobile_app) moves. The Z-Wave controller's noise sensors have no
# `bluetooth` or `mac` connection and are never picked up.
EXCLUDED_PLATFORMS = frozenset({"bermuda", "mobile_app"})
