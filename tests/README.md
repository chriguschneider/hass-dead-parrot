# Tests

## How to run

```
pip install -r requirements_test.txt
ruff check custom_components tests
pytest -q
```

Integration tests use `pytest-homeassistant-custom-component` (`hass`
fixture) with an in-memory recorder (`recorder_mock`, `tests/conftest.py`).
The suite never touches the network.

## Fixtures

Upstream responses are replayed from `tests/fixtures/`. Fixtures are
**trimmed real files**, never hand-written:

- Keep the real header, column order, encoding and separator (a Latin-1,
  `;`-separated CSV stays exactly that; a JSON keeps its real nesting).
- Keep a handful of rows: enough for every code path a test exercises,
  including the odd ones (an empty value, a missing station, a gap).
- Stay under **~50 KB** per file. Cut rows, not columns.
- Add a row to the table below in the same PR: where the file was cut from,
  when, and what was kept. A fixture nobody can trace back cannot be
  refreshed when upstream changes.

| Fixture | Cut from (URL or device endpoint) | Date | What was kept |
|---|---|---|---|
| `daily_means.json` | Long-term statistics (daily `mean`) of a live Home Assistant 2026.12.4, 27 of 175 signal sensors | 2026-12-30 | 90 days from 2026-10-01, rounded to 0.1 dB, `null` = no value. Names replaced: `wifi_drop_*` lose signal when an access point starts failing (2026-12-09), `wifi_weak_*` have always been weak, `wifi_restless_*` vary a lot, `wifi_new_1` is a few days old, `bluetooth_drop_*` drop together on 2026-12-05 |

Optional: a stdlib-only `tests/tools/refresh_fixtures.py` that fetches the
live files and trims them the same way, so a refresh is one command and a
reviewed diff.
