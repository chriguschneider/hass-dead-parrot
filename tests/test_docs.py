"""The guides name what the code provides, and the dashboard example only reads
attributes that exist. Stdlib only, no Home Assistant required."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "dead_parrot"
README = ROOT / "README.md"
# The README is short; these name every entity, action and option.
GUIDES = {
    "docs/reference.md": ROOT / "docs" / "reference.md",
    "docs/de/anleitung.md": ROOT / "docs" / "de" / "anleitung.md",
}
# The pages the README links to; none may name what the code lacks.
PAGES = (
    "checks.md",
    "settings.md",
    "messages.md",
    "signal.md",
    "reference.md",
    "updates.md",
)
ALL_DOCS = (
    {"README.md": README}
    | {f"docs/{page}": ROOT / "docs" / page for page in PAGES}
    | GUIDES
)
# Set in #64: a first-time reader gets about 1,500 words, the rest is linked.
README_MAX_WORDS = 1700
DASHBOARD = ROOT / "examples" / "dashboard.yaml"
SENSOR = "sensor.dead_parrot_incidents"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# Platforms whose entities sit on the device page of every watched device
# (ADR-0009): their ids begin with the device's name, so the guides name them
# as `select.<device>_when_offline`. Of the buttons only these do (#74, #95).
DEVICE_PLATFORMS = ("date", "number", "select", "switch")
DEVICE_BUTTONS = ("battery_replaced_now", "battery_change_yes", "battery_change_no")
# Entities on the page of each group (ADR-0010), named after the key of the
# group: the sensor of its own, and the two settings the device page has too.
GROUP_SENSORS = ("devices",)
GROUP_SETTINGS = frozenset(
    {
        "select.dead_parrot_<group>_when_offline",
        "number.dead_parrot_<group>_offline_after",
        "select.dead_parrot_<group>_updates",
        "number.dead_parrot_<group>_update_waiting_time",
    }
)
# On the page of a group only, never on a device (#128).
GROUP_ONLY = frozenset({("number", "update_waiting_time")})


def _entity(domain: str, key: str) -> str:
    if domain == "sensor" and key in GROUP_SENSORS:
        return f"{domain}.dead_parrot_<group>_{key}"
    if (domain, key) in GROUP_ONLY:
        return f"{domain}.dead_parrot_<group>_{key}"
    if domain in DEVICE_PLATFORMS or key in DEVICE_BUTTONS:
        return f"{domain}.<device>_{key}"
    return f"{domain}.dead_parrot_{key}"


def _entities() -> set[str]:
    strings = json.loads(_read(COMPONENT / "strings.json"))
    return GROUP_SETTINGS | {
        _entity(domain, key)
        for domain, items in strings["entity"].items()
        for key in items
    }


def _actions() -> set[str]:
    names = re.findall(r"^(\w+):", _read(COMPONENT / "services.yaml"), re.MULTILINE)
    return {f"dead_parrot.{name}" for name in names}


def _options() -> set[str]:
    return set(re.findall(r'^CONF_\w+ = "(\w+)"', _read(COMPONENT / "const.py"), re.M))


def test_code_provides_something_to_document() -> None:
    # Not empty: otherwise the guide tests below would pass on nothing.
    assert _entities()
    assert _actions()
    assert _options()


def test_guides_name_every_entity_action_and_option() -> None:
    for name, path in GUIDES.items():
        text = _read(path)
        for thing in sorted(_entities() | _actions() | _options()):
            assert f"`{thing}`" in text, f"{name} does not name `{thing}`"


def test_docs_name_nothing_unknown() -> None:
    known = _entities() | _actions() | _options()
    for name, path in ALL_DOCS.items():
        text = _read(path)
        found = set(re.findall(r"`((?:sensor|event|button)\.\w+)`", text))
        found |= set(
            re.findall(
                r"`((?:select|switch|number|text|date|button)\.<device>_\w+)`", text
            )
        )
        found |= set(re.findall(r"`(dead_parrot\.\w+)`", text))
        assert found <= known, f"{name} names unknown {sorted(found - known)}"


def test_readme_is_short_and_links_every_page() -> None:
    text = _read(README)
    assert len(text.split()) <= README_MAX_WORDS
    for page in PAGES:
        assert f"](docs/{page}" in text, f"README.md does not link docs/{page}"


def test_german_guide_uses_swiss_spelling() -> None:
    assert "ß" not in _read(GUIDES["docs/de/anleitung.md"])


def _attributes() -> set[str]:
    """Keys the sensor attributes are built from, read from the code."""
    entity = _read(COMPONENT / "entity.py")
    sensor = _read(COMPONENT / "sensor.py")
    keys = set(re.findall(r'^\s+"(\w+)":', entity, re.MULTILINE))
    keys |= set(re.findall(r'"(\w+)":', sensor)) - {"incidents"}
    return keys | {"incidents"}


def test_dashboard_reads_existing_attributes() -> None:
    text = _read(DASHBOARD)
    assert SENSOR in text
    assert SENSOR in _entities()
    allowed = _attributes()
    for attribute in re.findall(r"state_attr\('[\w.]+', '(\w+)'\)", text):
        assert attribute in allowed, f"unknown sensor attribute {attribute}"
    for variable in ("incident", "device"):
        for attribute in re.findall(rf"\b{variable}\.(\w+)", text):
            assert attribute in allowed, f"unknown {variable} attribute {attribute}"
