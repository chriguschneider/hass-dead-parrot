"""The checks of a device, one file each (ADR-0008).

Pure Python on purpose: nothing here imports Home Assistant. A check turns
what the coordinator knows into a `levels.CheckResult`.
"""

from __future__ import annotations

DROPOUTS = "dropouts"
OFFLINE = "offline"
SIGNAL = "signal"
