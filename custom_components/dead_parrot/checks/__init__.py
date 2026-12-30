"""The checks of a device, one file each (ADR-0008).

Pure Python on purpose: nothing here imports Home Assistant. A check turns
what the coordinator knows into a `levels.CheckResult`.
"""

from __future__ import annotations

BATTERY = "battery"
DROPOUTS = "dropouts"
# One result per fault sensor: `fault:<translation key or device class>`.
FAULT = "fault"
OFFLINE = "offline"
SIGNAL = "signal"
