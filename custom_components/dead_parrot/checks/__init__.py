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
# Updates of a device, one after the other; a setting only, no result yet
# (ADR-0013).
UPDATE = "update"
# One result per value sensor of the built-in table: `value:<key>` (#54).
VALUE = "value"
# One result per own check, `own:<id>` (#54).
OWN = "own"
