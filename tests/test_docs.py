"""The guides name what the code provides, and the dashboard example only reads
attributes that exist. Stdlib only, no Home Assistant required."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "dead_parrot"
GUIDES = {
    "README.md": ROOT / "README.md",
    "docs/de/anleitung.md": ROOT / "docs" / "de" / "anleitung.md",
}
DASHBOARD = ROOT / "examples" / "dashboard.yaml"
SENSOR = "sensor.dead_parrot_incidents"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _entities() -> set[str]:
    strings = json.loads(_read(COMPONENT / "strings.json"))
    return {
        f"{domain}.dead_parrot_{key}"
        for domain, items in strings["entity"].items()
        for key in items
    }


def _actions() -> set[str]:
    names = re.findall(r"^(\w+):", _read(COMPONENT / "services.yaml"), re.MULTILINE)
    return {f"dead_parrot.{name}" for name in names}


def _options() -> set[str]:
    return set(re.findall(r'^CONF_\w+ = "(\w+)"', _read(COMPONENT / "const.py"), re.M))


def test_code_provides_something_to_document() -> None:
    assert len(_entities()) == 4
    assert len(_actions()) == 11
    # `radios` is the field of the form, `radios_off` what is stored (#62).
    assert len(_options()) == 10


def test_guides_name_every_entity_action_and_option() -> None:
    for name, path in GUIDES.items():
        text = _read(path)
        for thing in sorted(_entities() | _actions() | _options()):
            assert f"`{thing}`" in text, f"{name} does not name `{thing}`"


def test_guides_name_the_same_things() -> None:
    known = _entities() | _actions() | _options()
    for name, path in GUIDES.items():
        text = _read(path)
        found = set(re.findall(r"`((?:sensor|event|button)\.\w+)`", text))
        found |= set(re.findall(r"`(dead_parrot\.\w+)`", text))
        assert found <= known, f"{name} names unknown {sorted(found - known)}"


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
