"""The automation blueprints under blueprints/.

People import them straight from main on GitHub, so nothing between this repo and
their Home Assistant checks them. The first half reads the YAML and holds each
blueprint to its metadata, its inputs and the pushward actions services.yaml
declares. The second half builds real automations from them and drives the
entities, against the integration with a mocked API client.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import quote, unquote

import pytest
import yaml
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.pushward.answer_stream import _event_data
from custom_components.pushward.api import PushWardApiError
from custom_components.pushward.const import (
    CONF_INTEGRATION_KEY,
    CONF_SERVER_URL,
    DEFAULT_SERVER_URL,
    DOMAIN,
    EVENT_NOTIFICATION_ACTION,
    SERVICE_TEMPLATES,
)

from .conftest import activity_updates, async_setup_with_api, make_quota_error, make_usage_payload
from .server_contract import assert_valid_activity_content, assert_valid_notification_request

_ROOT = Path(__file__).parent.parent
_BLUEPRINTS = _ROOT / "blueprints"
_SERVICES_YAML = _ROOT / "custom_components" / "pushward" / "services.yaml"
_SOURCE_BASE = "https://github.com/mac-lucky/pushward-hass/blob/main/"
_IMPORT_LINK = re.compile(r"https://my\.home-assistant\.io/redirect/blueprint_import/\?blueprint_url=([^)\s\"']+)")
# Other repos (pushward-web's Home Assistant page) link these exact paths.
_EXPECTED = ("washer_countdown", "ev_charging", "print_progress", "door_with_buttons")
_PATHS = [_BLUEPRINTS / "automation" / "pushward" / f"{name}.yaml" for name in _EXPECTED]


class _Input:
    """What `!input name` loads as."""

    def __init__(self, name: str) -> None:
        self.name = name


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor("!input", lambda loader, node: _Input(loader.construct_scalar(node)))


def _load(path: Path) -> dict:
    return yaml.load(path.read_text(), Loader=_Loader)


def _walk(node: object) -> Iterator[object]:
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _body(doc: dict) -> dict:
    """Everything but the blueprint block: the automation the inputs are substituted into."""
    return {key: value for key, value in doc.items() if key != "blueprint"}


def _declared_inputs(doc: dict) -> set[str]:
    names = set()
    for key, value in doc["blueprint"]["input"].items():
        if isinstance(value, dict) and "input" in value:  # a collapsible input section
            names.update(value["input"])
        else:
            names.add(key)
    return names


def _service_fields() -> dict[str, dict[str, dict]]:
    """Each service's fields with the UI sections flattened: a call's data is flat."""
    out = {}
    for name, service in yaml.safe_load(_SERVICES_YAML.read_text()).items():
        fields = {}
        for key, field in (service.get("fields") or {}).items():
            if isinstance(field, dict) and "fields" in field:
                fields.update(field["fields"])
            else:
                fields[key] = field or {}
        out[name] = fields
    return out


def _pushward_calls(doc: dict) -> list[dict]:
    return [
        node
        for node in _walk(_body(doc))
        if isinstance(node, dict) and isinstance(node.get("action"), str) and node["action"].startswith(f"{DOMAIN}.")
    ]


def _source_url(path: Path) -> str:
    return _SOURCE_BASE + path.relative_to(_ROOT).as_posix()


def test_the_four_blueprints_are_at_their_paths() -> None:
    assert sorted(_BLUEPRINTS.rglob("*.yaml")) == sorted(_PATHS)


@pytest.mark.parametrize("path", _PATHS, ids=_EXPECTED)
def test_blueprint_metadata(path: Path) -> None:
    meta = _load(path)["blueprint"]
    hacs_min = json.loads((_ROOT / "hacs.json").read_text())["homeassistant"]
    assert meta["name"].startswith("PushWard ")
    assert meta["description"].strip()
    assert meta["domain"] == "automation"
    assert meta["author"]
    assert meta["source_url"] == _source_url(path)
    # A blueprint cannot run where the integration does not install.
    assert meta["homeassistant"]["min_version"] == hacs_min == "2025.7.0"


@pytest.mark.parametrize("path", _PATHS, ids=_EXPECTED)
def test_every_input_is_declared_and_used(path: Path) -> None:
    doc = _load(path)
    used = {node.name for node in _walk(_body(doc)) if isinstance(node, _Input)}
    declared = _declared_inputs(doc)
    assert used - declared == set(), "referenced but not declared"
    assert declared - used == set(), "declared but never referenced"


@pytest.mark.parametrize("path", _PATHS, ids=_EXPECTED)
def test_pushward_actions_and_fields_exist(path: Path) -> None:
    services = _service_fields()
    calls = _pushward_calls(_load(path))
    assert calls
    for call in calls:
        service = call["action"].removeprefix(f"{DOMAIN}.")
        assert service in services, f"{call['action']} is not in services.yaml"
        assert service != "update_activity", "the deprecated alias raises a repair issue"
        if service.startswith("update_activity_"):
            assert service.removeprefix("update_activity_") in SERVICE_TEMPLATES
        data = call.get("data") or {}
        assert isinstance(data, dict), f"{call['action']}: data must be a mapping so its keys can be checked"
        fields = services[service]
        assert set(data) - set(fields) == set(), f"{call['action']}: not fields of the action"
        required = {key for key, field in fields.items() if field.get("required")}
        assert required - set(data) == set(), f"{call['action']}: required fields missing"


def test_door_waits_for_the_event_the_integration_fires() -> None:
    doc = _load(_BLUEPRINTS / "automation" / "pushward" / "door_with_buttons.yaml")
    waits = [
        trigger
        for node in _walk(_body(doc))
        if isinstance(node, dict) and "wait_for_trigger" in node
        for trigger in node["wait_for_trigger"]
        if trigger.get("trigger") == "event"
    ]
    keys = set(_event_data("entry", {"notification_id": 1}, dt_util.utcnow()))
    assert len(waits) == 2  # Close and Ignore
    for trigger in waits:
        assert trigger["event_type"] == EVENT_NOTIFICATION_ACTION
        assert set(trigger["event_data"]) <= keys


def test_readme_links_every_blueprint_for_import() -> None:
    readme = (_ROOT / "README.md").read_text()
    linked = _IMPORT_LINK.findall(readme)
    assert sorted(unquote(param) for param in linked) == sorted(_source_url(path) for path in _PATHS)
    for path in _PATHS:
        assert quote(_source_url(path), safe="") in linked


@pytest.mark.parametrize("path", _PATHS, ids=_EXPECTED)
def test_home_assistant_accepts_the_blueprint(path: Path) -> None:
    blueprint = Blueprint(load_yaml_dict(path), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    assert blueprint.validate() is None


# The card's state label while each blueprint's activity runs. The door one sends
# notifications only.
_RUNNING_LABEL = {"washer_countdown": "Running", "ev_charging": "Charging", "print_progress": "Printing"}


def _data(call: dict) -> dict:
    return call.get("data") or {}


def test_every_blueprint_with_an_activity_has_a_running_label() -> None:
    with_activity = {
        name
        for name, path in zip(_EXPECTED, _PATHS, strict=True)
        if any(call["action"] == f"{DOMAIN}.create_activity" for call in _pushward_calls(_load(path)))
    }
    assert with_activity == set(_RUNNING_LABEL)


@pytest.mark.parametrize("name", sorted(_RUNNING_LABEL))
def test_activity_ends_on_a_label_of_its_own(name: str) -> None:
    """end_activity sends only the completion message, so a card ended with it kept saying Running."""
    services = _service_fields()
    calls = _pushward_calls(_load(_BLUEPRINTS / "automation" / "pushward" / f"{name}.yaml"))
    assert f"{DOMAIN}.end_activity" not in [call["action"] for call in calls]
    running = [_data(call)["state_text"] for call in calls if _data(call).get("state") == "ongoing"]
    assert running
    ends = [call for call in calls if _data(call).get("state") == "ended"]
    assert ends
    for call in ends:
        service = call["action"].removeprefix(f"{DOMAIN}.")
        assert service in services
        assert "state_text" in services[service]
        label = _data(call).get("state_text")
        assert label, f"{call['action']} ends the card on its running label"
        assert _RUNNING_LABEL[name] not in label
        assert label not in running
        assert _data(call).get("completion_message")


# --- the automations, run --------------------------------------------------------

_POWER = {"device_class": "power", "unit_of_measurement": "W"}
_BATTERY = {"device_class": "battery", "unit_of_measurement": "%"}
_WASHER_DONE = {"template": "countdown", "state": "Done", "completion_message": "Done"}
_WASHER_LET_GO = {"template": "countdown", "state": "Stopped", "completion_message": "Lost track"}


def _gauge_end(level: float, label: str, message: str) -> dict:
    return {"template": "gauge", "value": float(level), "state": label, "completion_message": message}


def _print_end(progress: float, label: str, message: str) -> dict:
    return {"template": "generic", "progress": float(progress), "state": label, "completion_message": message}


@pytest.fixture
async def api(hass: HomeAssistant, tmp_path: Path) -> AsyncMock:
    """The integration set up on a mocked client, with the blueprints in the config dir."""
    shutil.copytree(_BLUEPRINTS, tmp_path / "blueprints")
    hass.config.config_dir = str(tmp_path)
    client = AsyncMock()
    client.get_me = AsyncMock(return_value=make_usage_payload())
    client.retract_notifications = AsyncMock(return_value=1)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="PushWard",
        data={CONF_SERVER_URL: DEFAULT_SERVER_URL, CONF_INTEGRATION_KEY: "test-key"},
        version=2,
        unique_id=DOMAIN,
    )
    await async_setup_with_api(hass, entry, client)
    return client


async def _use_blueprint(hass: HomeAssistant, name: str, inputs: dict) -> None:
    config = {"id": name, "alias": name, "use_blueprint": {"path": f"pushward/{name}.yaml", "input": inputs}}
    assert await async_setup_component(hass, "automation", {"automation": [config]})
    await hass.async_block_till_done()
    assert hass.states.get(f"automation.{name}").state == "on"


async def _settle(hass: HomeAssistant) -> None:
    """Run everything that can run now.

    Not async_block_till_done: that waits for the automation run too, and these runs
    sit in a wait_for_trigger for as long as the appliance runs. The loop has caught
    up once nothing is queued to run for a few turns in a row.
    """
    idle = 0
    for _ in range(10_000):
        await asyncio.sleep(0)
        idle = 0 if hass.loop._ready else idle + 1
        if idle == 3:
            return
    pytest.fail("the event loop never went idle")


async def _set(hass: HomeAssistant, entity_id: str, state: str, attributes: dict | None = None) -> None:
    hass.states.async_set(entity_id, state, attributes)
    await _settle(hass)


async def _wait(hass: HomeAssistant, freezer, **delta) -> None:
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await _settle(hass)


def _updates(api: AsyncMock, state: str) -> list[dict]:
    """activity_updates, with every ongoing frame checked against the server contract."""
    frames = activity_updates(api, state)
    if state == "ongoing":
        for content in frames:
            assert_valid_activity_content(content)
    return frames


def _hold(mock: AsyncMock, when=lambda *args, **kwargs: True) -> asyncio.Event:
    """Keep the calls `when` picks in flight until the returned event is set; the others return at once."""
    release = asyncio.Event()

    async def held(*args, **kwargs) -> None:
        if when(*args, **kwargs):
            await release.wait()

    mock.side_effect = held
    return release


def _ongoing(_slug, state, *_args, **_kwargs) -> bool:
    return state == "ongoing"


def _notifications(api: AsyncMock) -> list[dict]:
    out = []
    for call in api.create_notification.call_args_list:
        assert_valid_notification_request(call.kwargs)
        out.append(call.kwargs)
    return out


def _now() -> int:
    return int(dt_util.utcnow().timestamp())


async def test_washer_counts_down_and_says_when_done(hass: HomeAssistant, api: AsyncMock, freezer) -> None:
    hass.states.async_set("sensor.washer_power", "1.2", _POWER)
    await _use_blueprint(hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "cycle_minutes": 60})

    start = _now()
    await _set(hass, "sensor.washer_power", "480", _POWER)

    api.create_activity.assert_awaited_once_with(
        slug="ha-washer", name="Washer", priority=1, ended_ttl=None, stale_ttl=None, dismissal_ttl=None
    )
    [frame] = _updates(api, "ongoing")
    assert frame == {
        "template": "countdown",
        "start_date": start,
        "end_date": start + 3600,
        "progress": 0.0,
        "state": "Running",
        "icon": "mdi:washing-machine",
        "accent_color": "blue",
    }

    # A soak: quiet for less than the delay, then running again.
    await _set(hass, "sensor.washer_power", "2", _POWER)
    await _wait(hass, freezer, minutes=4)
    await _set(hass, "sensor.washer_power", "350", _POWER)
    await _wait(hass, freezer, minutes=30)
    assert _updates(api, "ended") == []
    assert len(_updates(api, "ongoing")) == 1  # nothing moved the finish time

    await _set(hass, "sensor.washer_power", "0.8", _POWER)
    await _wait(hass, freezer, minutes=4)
    assert _updates(api, "ended") == []
    await _wait(hass, freezer, minutes=1, seconds=1)

    assert _updates(api, "ended") == [_WASHER_DONE]
    [note] = _notifications(api)
    assert note["title"] == "Washer is done"
    assert note["body"] == "Ran for 34 min."


async def test_washer_ignores_short_spikes_and_dates_the_cycle_from_the_first_rise(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    hass.states.async_set("sensor.dryer_power", "1", _POWER)
    await _use_blueprint(
        hass,
        "washer_countdown",
        {"power_sensor": "sensor.dryer_power", "cycle_minutes": 60, "start_delay": 1, "appliance_name": "Dryer"},
    )

    # An anti-crease tumble: 20 s of power, then idle again.
    await _set(hass, "sensor.dryer_power", "180", _POWER)
    await _wait(hass, freezer, seconds=20)
    await _set(hass, "sensor.dryer_power", "1", _POWER)
    await _wait(hass, freezer, minutes=5)
    api.create_activity.assert_not_awaited()
    assert _notifications(api) == []

    # A real cycle: power stays up for the delay.
    start = _now()
    await _set(hass, "sensor.dryer_power", "900", _POWER)
    await _wait(hass, freezer, seconds=59)
    api.create_activity.assert_not_awaited()
    await _wait(hass, freezer, seconds=1)
    api.create_activity.assert_awaited_once()
    [frame] = _updates(api, "ongoing")
    assert frame["start_date"] == start
    assert frame["end_date"] == start + 3600


@pytest.mark.parametrize(
    ("state", "attributes"),
    [
        ("45", {"unit_of_measurement": "min"}),
        ("45", {}),
        ("2700", {"unit_of_measurement": "s"}),
        ("0.75", {"unit_of_measurement": "h"}),
        ("0:45:00", {}),
        ("finish", {"device_class": "timestamp"}),
    ],
    ids=["minutes", "no-unit-is-minutes", "seconds", "hours", "clock", "timestamp"],
)
async def test_washer_follows_the_remaining_time(
    hass: HomeAssistant, api: AsyncMock, freezer, state: str, attributes: dict
) -> None:
    if state == "finish":
        state = (dt_util.utcnow() + timedelta(minutes=45)).isoformat()
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    hass.states.async_set("sensor.washer_remaining", state, attributes)
    await _use_blueprint(
        hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "remaining_sensor": "sensor.washer_remaining"}
    )

    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)
    [frame] = _updates(api, "ongoing")
    assert frame["end_date"] == start + 2700


async def test_washer_moves_the_countdown_only_when_the_estimate_moves(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    hass.states.async_set("sensor.washer_remaining", "45", {"unit_of_measurement": "min"})
    await _use_blueprint(
        hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "remaining_sensor": "sensor.washer_remaining"}
    )
    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)

    # Ticking down with the clock keeps the same finish time: nothing is sent.
    await _set(hass, "sensor.washer_remaining", "43", {"unit_of_measurement": "min"})
    await _wait(hass, freezer, minutes=2, seconds=1)
    assert len(_updates(api, "ongoing")) == 1

    # The machine adds ten minutes: the next check sends the new finish time.
    await _set(hass, "sensor.washer_remaining", "53", {"unit_of_measurement": "min"})
    await _wait(hass, freezer, minutes=2)
    frames = _updates(api, "ongoing")
    assert len(frames) == 2
    assert frames[1]["start_date"] == start
    assert frames[1]["end_date"] == _now() + 53 * 60


async def test_washer_estimate_held_while_it_heats_costs_few_updates(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """A remaining time that stands still pushes the estimate out with the clock."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    hass.states.async_set("sensor.washer_remaining", "30", {"unit_of_measurement": "min"})
    await _use_blueprint(
        hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "remaining_sensor": "sensor.washer_remaining"}
    )
    await _set(hass, "sensor.washer_power", "600", _POWER)

    for _ in range(20):
        await _wait(hass, freezer, minutes=2, seconds=1)
        last = _updates(api, "ongoing")[-1]["end_date"]
        assert last > _now() + 120, "runs out before the next check"
        assert _now() + 30 * 60 - last < 10 * 60, "fell more than ten minutes behind the sensor"
    # 40 minutes held: about one update every ten minutes, not one every four.
    assert len(_updates(api, "ongoing")) <= 1 + 40 // 10


async def test_washer_remaining_time_refreshed_every_few_minutes_costs_few_updates(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """Between two refreshes the estimate drifts later, then snaps back: neither is news."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    hass.states.async_set("sensor.washer_remaining", "110", {"unit_of_measurement": "min"})
    await _use_blueprint(
        hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "remaining_sensor": "sensor.washer_remaining"}
    )
    await _set(hass, "sensor.washer_power", "600", _POWER)

    for minute in range(1, 110):
        await _wait(hass, freezer, minutes=1)
        if minute % 5 == 0:
            await _set(hass, "sensor.washer_remaining", str(110 - minute), {"unit_of_measurement": "min"})
    # The start, and the step past the end of the countdown just before the finish.
    assert len(_updates(api, "ongoing")) <= 3


async def test_washer_long_program_from_its_remaining_time_runs_to_the_end(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """A 5 h wash and dry with the expected length left at 90: the sensor's program counts, not the default."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    finish = dt_util.utcnow() + timedelta(hours=5)
    hass.states.async_set("sensor.washer_finish", finish.isoformat(), {"device_class": "timestamp"})
    await _use_blueprint(
        hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "remaining_sensor": "sensor.washer_finish"}
    )
    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)

    # A stale_ttl from the 90 minutes would have the server end it after 4.5 h
    # without an update; the countdown ends by itself if this run is lost.
    assert api.create_activity.call_args.kwargs["stale_ttl"] is None
    assert all(call.kwargs.get("stale_ttl") is None for call in api.update_activity.call_args_list)
    while _now() < start + 5 * 3600 - 60:
        await _wait(hass, freezer, minutes=2, seconds=1)
    assert _updates(api, "ended") == []
    assert _notifications(api) == []
    assert _updates(api, "ongoing")[0]["end_date"] == start + 5 * 3600

    await _set(hass, "sensor.washer_power", "0.5", _POWER)
    await _wait(hass, freezer, minutes=5, seconds=1)
    assert _updates(api, "ended") == [_WASHER_DONE]
    [note] = _notifications(api)
    assert note["title"] == "Washer is done"


async def test_washer_long_program_that_never_ends_is_let_go_past_its_reported_finish(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """The ceiling follows the finish the sensor first reported, so it still comes when the sensor runs out."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    finish = dt_util.utcnow() + timedelta(hours=5)
    hass.states.async_set("sensor.washer_finish", finish.isoformat(), {"device_class": "timestamp"})
    await _use_blueprint(
        hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "remaining_sensor": "sensor.washer_finish"}
    )
    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)
    await _wait(hass, freezer, minutes=20)
    await _set(hass, "sensor.washer_power", "6", _POWER)  # idles above the finished threshold

    ceiling = start + (5 * 60 + 180) * 60
    while not _updates(api, "ended"):
        assert _now() < ceiling + 2 * 60 + 5, "still moving the countdown past the ceiling"
        await _wait(hass, freezer, minutes=2, seconds=1)
    assert _now() >= ceiling
    assert _updates(api, "ended") == [_WASHER_LET_GO]
    [note] = _notifications(api)
    assert note["title"] == "Washer: countdown stopped"


async def test_washer_unreadable_estimate_keeps_the_countdown(hass: HomeAssistant, api: AsyncMock, freezer) -> None:
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    hass.states.async_set("sensor.washer_remaining", "unavailable")
    await _use_blueprint(
        hass,
        "washer_countdown",
        {"power_sensor": "sensor.washer_power", "remaining_sensor": "sensor.washer_remaining", "cycle_minutes": 30},
    )
    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)
    await _wait(hass, freezer, minutes=2, seconds=1)

    [frame] = _updates(api, "ongoing")
    assert frame["end_date"] == start + 1800


async def test_washer_running_long_never_lets_the_countdown_run_out(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """The server completes and ends a countdown whose end_date passed, machine running or not."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    await _use_blueprint(hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "cycle_minutes": 30})
    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)

    # An eco program runs three times the expected length.
    for _ in range(45):
        await _wait(hass, freezer, minutes=2, seconds=1)
        assert _updates(api, "ongoing")[-1]["end_date"] > _now() + 120, "runs out before the next check"
    frames = _updates(api, "ongoing")
    assert len(frames) < 45 / 3, "moved on in steps, not at every check"
    assert {frame["start_date"] for frame in frames} == {start}

    # Quiet at last: the countdown outlasts the finished delay too.
    await _set(hass, "sensor.washer_power", "0.5", _POWER)
    assert _updates(api, "ongoing")[-1]["end_date"] > _now() + 5 * 60
    await _wait(hass, freezer, minutes=5, seconds=1)
    assert _updates(api, "ended") == [_WASHER_DONE]
    assert _notifications(api)[0]["body"] == "Ran for 1 h 31 min."


@pytest.mark.parametrize(
    ("power", "body"),
    [
        ("unavailable", "No power reading after {took}, so the countdown stopped."),
        (
            "6",
            "After {took} the power had still not stayed below the finished threshold. If it is done, set"
            " the threshold just above what it draws when idle.",
        ),
    ],
    ids=["plug-gone", "idles-above-the-threshold"],
)
async def test_washer_lets_go_of_a_cycle_that_never_ends(
    hass: HomeAssistant, api: AsyncMock, freezer, power: str, body: str
) -> None:
    """Moving the countdown on has a ceiling, or a reading that never drops spends the update quota for good."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    await _use_blueprint(hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "cycle_minutes": 30})
    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)
    await _wait(hass, freezer, minutes=20)
    await _set(hass, "sensor.washer_power", power, None if power == "unavailable" else _POWER)

    # Three times 30 minutes is under three hours past it, so it lets go at 3 h 30 min.
    ceiling = start + (30 + 180) * 60
    while not _updates(api, "ended"):
        assert _now() < ceiling + 2 * 60 + 5, "still moving the countdown past the ceiling"
        await _wait(hass, freezer, minutes=2, seconds=1)
    assert _now() >= ceiling

    assert _updates(api, "ended") == [_WASHER_LET_GO]
    frames = _updates(api, "ongoing")
    # The start, then one every eight minutes past the expected 30.
    assert len(frames) <= 1 + (ceiling - start - 30 * 60) // (8 * 60) + 1
    minutes = (_now() - start + 30) // 60
    [note] = _notifications(api)
    assert note["title"] == "Washer: countdown stopped"
    assert note["body"] == body.format(took=f"{minutes // 60} h {minutes % 60} min")

    # Nothing more goes out, and the next cycle gets a run of its own.
    await _wait(hass, freezer, hours=2)
    await _wait(hass, freezer, hours=2)
    assert len(_updates(api, "ongoing")) == len(frames)
    assert len(_notifications(api)) == 1
    await _set(hass, "sensor.washer_power", "1", _POWER)
    await _set(hass, "sensor.washer_power", "600", _POWER)
    assert api.create_activity.await_count == 2
    assert len(_updates(api, "ongoing")) == len(frames) + 1


async def test_washer_going_quiet_just_past_the_ceiling_still_ends_as_done(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    await _use_blueprint(hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "cycle_minutes": 30})
    start = _now()
    await _set(hass, "sensor.washer_power", "600", _POWER)
    ceiling = start + (30 + 180) * 60
    while _now() + 2 * 60 + 1 < ceiling:
        await _wait(hass, freezer, minutes=2, seconds=1)

    # The last check came under two minutes before the ceiling, and the power drops
    # past the ceiling before the next one: the quiet spell still gets its delay.
    assert ceiling - 2 * 60 < _now() < ceiling
    sent = len(_updates(api, "ongoing"))
    await _wait(hass, freezer, seconds=ceiling - _now() + 10)
    await _set(hass, "sensor.washer_power", "0.5", _POWER)
    await _wait(hass, freezer, minutes=5, seconds=1)

    assert len(_updates(api, "ongoing")) == sent, "nothing more is sent past the ceiling"
    assert _updates(api, "ended") == [_WASHER_DONE]
    [note] = _notifications(api)
    assert note["title"] == "Washer is done"


async def test_washer_resets_what_a_run_out_countdown_left_behind(hass: HomeAssistant, api: AsyncMock) -> None:
    """A countdown the server once ran out keeps progress 1 and its green accent through the merge patch."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    await _use_blueprint(hass, "washer_countdown", {"power_sensor": "sensor.washer_power"})
    await _set(hass, "sensor.washer_power", "600", _POWER)

    [frame] = _updates(api, "ongoing")
    assert (frame["progress"], frame["accent_color"]) == (0, "blue")


async def test_washer_says_done_when_its_live_activity_calls_are_refused(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """The done notification draws on its own quota, so the Live Activity one running out must not stop it."""
    api.create_activity.side_effect = make_quota_error()
    api.update_activity.side_effect = make_quota_error()
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    await _use_blueprint(hass, "washer_countdown", {"power_sensor": "sensor.washer_power"})

    await _set(hass, "sensor.washer_power", "600", _POWER)
    await _set(hass, "sensor.washer_power", "0.5", _POWER)
    await _wait(hass, freezer, minutes=5, seconds=1)

    [note] = _notifications(api)
    assert note["title"] == "Washer is done"


async def test_washer_power_back_while_an_update_is_out_is_not_done(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """The quiet wait starts after the update returns, so it never sees a rise that came during the call."""
    hass.states.async_set("sensor.washer_power", "1", _POWER)
    await _use_blueprint(hass, "washer_countdown", {"power_sensor": "sensor.washer_power", "cycle_minutes": 10})
    await _set(hass, "sensor.washer_power", "600", _POWER)
    await _wait(hass, freezer, minutes=6, seconds=1)

    # Quiet four minutes before the expected end: the countdown is moved past the
    # finished delay, and the soak is over before that update returns.
    release = _hold(api.update_activity, _ongoing)
    await _set(hass, "sensor.washer_power", "0.5", _POWER)
    assert len(_updates(api, "ongoing")) == 2
    await _set(hass, "sensor.washer_power", "300", _POWER)
    release.set()
    await _settle(hass)

    await _wait(hass, freezer, minutes=5, seconds=1)
    assert _updates(api, "ended") == []
    assert _notifications(api) == []


async def test_ev_gauge_ends_at_the_target(hass: HomeAssistant, api: AsyncMock) -> None:
    hass.states.async_set("sensor.car_battery", "60", _BATTERY)
    hass.states.async_set("binary_sensor.car_charging", "off")
    await _use_blueprint(
        hass, "ev_charging", {"battery_sensor": "sensor.car_battery", "charging_sensor": "binary_sensor.car_charging"}
    )

    await _set(hass, "binary_sensor.car_charging", "on")
    assert api.create_activity.call_args.kwargs["slug"] == "ha-ev-charging"
    assert api.create_activity.call_args.kwargs["name"] == "Car"
    [frame] = _updates(api, "ongoing")
    assert frame == {
        "template": "gauge",
        "value": 60.0,
        "min_value": 0.0,
        "max_value": 100.0,
        "unit": "%",
        "thresholds": [{"value": 80.0}],
        "state": "Charging",
        "icon": "mdi:car-electric",
    }

    await _set(hass, "sensor.car_battery", "63", _BATTERY)
    assert len(_updates(api, "ongoing")) == 1  # under the 5 point step
    await _set(hass, "sensor.car_battery", "66", _BATTERY)
    assert [frame["value"] for frame in _updates(api, "ongoing")] == [60.0, 66.0]

    await _set(hass, "sensor.car_battery", "80", _BATTERY)
    assert _updates(api, "ended") == [_gauge_end(80, "Charged", "Charged to 80%")]
    [note] = _notifications(api)
    assert (note["title"], note["body"]) == ("Car is at 80%", "Reached the 80% target.")

    # The run is over: the car stopping at its own limit sends nothing more.
    await _set(hass, "sensor.car_battery", "81", _BATTERY)
    await _set(hass, "binary_sensor.car_charging", "off")
    assert len(_updates(api, "ended")) == 1
    assert len(_notifications(api)) == 1


async def test_ev_says_where_charging_stopped(hass: HomeAssistant, api: AsyncMock) -> None:
    hass.states.async_set("sensor.car_battery", "60", _BATTERY)
    hass.states.async_set("binary_sensor.car_charging", "off")
    await _use_blueprint(
        hass,
        "ev_charging",
        {
            "battery_sensor": "sensor.car_battery",
            "charging_sensor": "binary_sensor.car_charging",
            "car_name": "Model 3",
            "level_step": 1,
        },
    )
    await _set(hass, "binary_sensor.car_charging", "on")
    await _set(hass, "sensor.car_battery", "65", _BATTERY)
    await _set(hass, "binary_sensor.car_charging", "unavailable")  # asleep, not stopped
    await _set(hass, "binary_sensor.car_charging", "off")

    assert [frame["value"] for frame in _updates(api, "ongoing")] == [60.0, 65.0]
    assert _updates(api, "ended") == [_gauge_end(65, "Stopped", "Stopped at 65%")]
    [note] = _notifications(api)
    assert (note["title"], note["body"]) == ("Model 3 stopped charging", "Battery at 65%, short of the 80% target.")


async def test_ev_starting_above_the_target_runs_until_it_stops(hass: HomeAssistant, api: AsyncMock) -> None:
    hass.states.async_set("sensor.car_battery", "90", _BATTERY)
    hass.states.async_set("binary_sensor.car_charging", "off")
    await _use_blueprint(
        hass, "ev_charging", {"battery_sensor": "sensor.car_battery", "charging_sensor": "binary_sensor.car_charging"}
    )
    await _set(hass, "binary_sensor.car_charging", "on")
    await _set(hass, "sensor.car_battery", "95", _BATTERY)
    await _set(hass, "binary_sensor.car_charging", "off")

    frames = _updates(api, "ongoing")
    assert [frame["value"] for frame in frames] == [90.0, 95.0]
    assert frames[0]["thresholds"] == []
    assert _updates(api, "ended") == [_gauge_end(95, "Stopped", "Stopped at 95%")]
    [note] = _notifications(api)
    assert note["body"] == "Battery at 95%."


async def _start_charging(hass: HomeAssistant, level: str = "60", inputs: dict | None = None) -> None:
    hass.states.async_set("sensor.car_battery", level, _BATTERY)
    hass.states.async_set("binary_sensor.car_charging", "off")
    await _use_blueprint(
        hass,
        "ev_charging",
        {"battery_sensor": "sensor.car_battery", "charging_sensor": "binary_sensor.car_charging", **(inputs or {})},
    )
    await _set(hass, "binary_sensor.car_charging", "on")


async def test_ev_charging_stopping_while_an_update_is_out_still_ends(hass: HomeAssistant, api: AsyncMock) -> None:
    await _start_charging(hass, inputs={"level_step": 1})
    release = _hold(api.update_activity, _ongoing)
    await _set(hass, "sensor.car_battery", "61", _BATTERY)
    assert len(_updates(api, "ongoing")) == 2

    # The car stops at its own limit before that update returns.
    await _set(hass, "binary_sensor.car_charging", "off")
    release.set()
    await _settle(hass)

    assert _updates(api, "ended") == [_gauge_end(61, "Stopped", "Stopped at 61%")]
    [note] = _notifications(api)
    assert note["title"] == "Car stopped charging"


async def test_ev_still_reports_when_a_gauge_update_fails(hass: HomeAssistant, api: AsyncMock) -> None:
    await _start_charging(hass)
    api.update_activity.side_effect = PushWardApiError("Service Unavailable", 503)
    await _set(hass, "sensor.car_battery", "65", _BATTERY)
    await _set(hass, "binary_sensor.car_charging", "off")

    assert _updates(api, "ended") == [_gauge_end(65, "Stopped", "Stopped at 65%")]
    [note] = _notifications(api)
    assert note["body"] == "Battery at 65%, short of the 80% target."


async def test_ev_charging_sensor_back_from_unavailable_is_no_new_session(hass: HomeAssistant, api: AsyncMock) -> None:
    """Target 80, the car's own limit 90: the cloud integration dropping out after the target starts nothing."""
    await _start_charging(hass, level="70")
    await _set(hass, "sensor.car_battery", "80", _BATTERY)
    assert len(_notifications(api)) == 1

    await _set(hass, "binary_sensor.car_charging", "unavailable")
    await _set(hass, "binary_sensor.car_charging", "on")
    await _set(hass, "sensor.car_battery", "90", _BATTERY)
    await _set(hass, "binary_sensor.car_charging", "off")

    api.create_activity.assert_awaited_once()
    assert len(_updates(api, "ended")) == 1
    assert len(_notifications(api)) == 1


async def _start_print(hass: HomeAssistant, inputs: dict | None = None) -> None:
    hass.states.async_set("sensor.p1s_print_status", "idle")
    hass.states.async_set("sensor.p1s_print_progress", "0", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.p1s_remaining_time", "125", {"unit_of_measurement": "min"})
    await _use_blueprint(
        hass,
        "print_progress",
        {
            "progress_sensor": "sensor.p1s_print_progress",
            "status_sensor": "sensor.p1s_print_status",
            "remaining_sensor": "sensor.p1s_remaining_time",
            **(inputs or {}),
        },
    )
    await _set(hass, "sensor.p1s_print_status", "running")


async def test_print_progress_until_it_finishes(hass: HomeAssistant, api: AsyncMock, freezer) -> None:
    await _start_print(hass, {"printer_name": "P1S"})
    assert api.create_activity.call_args.kwargs["slug"] == "ha-print"
    [frame] = _updates(api, "ongoing")
    assert frame == {
        "template": "generic",
        "progress": 0.0,
        "state": "Printing",
        "subtitle": "2 h 5 min left",
        "icon": "mdi:printer-3d-nozzle",
    }

    await _set(hass, "sensor.p1s_print_progress", "3", {"unit_of_measurement": "%"})
    assert len(_updates(api, "ongoing")) == 1  # under the 5 point step
    await _set(hass, "sensor.p1s_remaining_time", "40", {"unit_of_measurement": "min"})
    await _set(hass, "sensor.p1s_print_progress", "52.5", {"unit_of_measurement": "%"})
    frames = _updates(api, "ongoing")
    assert (frames[1]["progress"], frames[1]["subtitle"]) == (0.525, "40 min left")

    await _set(hass, "sensor.p1s_print_status", "pause")
    assert _updates(api, "ongoing")[-1]["state"] == "Pause"
    await _set(hass, "sensor.p1s_print_status", "running")
    assert _updates(api, "ongoing")[-1]["state"] == "Printing"

    await _wait(hass, freezer, minutes=95)
    await _set(hass, "sensor.p1s_print_progress", "100", {"unit_of_measurement": "%"})
    await _set(hass, "sensor.p1s_print_status", "finish")

    assert _updates(api, "ended") == [_print_end(1, "Finished", "Finished")]
    [note] = _notifications(api)
    assert (note["title"], note["body"]) == ("P1S finished the print", "Printed in 1 h 35 min.")


async def test_print_failure_says_where_it_stopped(hass: HomeAssistant, api: AsyncMock, freezer) -> None:
    await _start_print(hass)
    await _set(hass, "sensor.p1s_print_progress", "42", {"unit_of_measurement": "%"})
    await _wait(hass, freezer, minutes=50)
    await _set(hass, "sensor.p1s_print_status", "failed")

    assert _updates(api, "ended") == [_print_end(0.42, "Failed", "Failed")]
    [note] = _notifications(api)
    assert (note["title"], note["body"]) == ("3D printer: print failed", "Stopped at 42% after 50 min.")


async def test_print_without_remaining_time_leaves_the_subtitle_empty(hass: HomeAssistant, api: AsyncMock) -> None:
    hass.states.async_set("sensor.mk4", "idle")
    hass.states.async_set("sensor.mk4_progress", "0", {"unit_of_measurement": "%"})
    await _use_blueprint(
        hass,
        "print_progress",
        {
            "progress_sensor": "sensor.mk4_progress",
            "status_sensor": "sensor.mk4",
            "printing_states": ["printing"],
            "finished_states": ["finished"],
            "failed_states": ["stopped", "error"],
        },
    )
    await _set(hass, "sensor.mk4", "printing")
    await _set(hass, "sensor.mk4", "stopped")

    [frame] = _updates(api, "ongoing")
    assert frame["subtitle"] == ""
    assert _updates(api, "ended") == [_print_end(0, "Failed", "Failed")]


async def test_print_finishing_while_an_update_is_out_still_ends(hass: HomeAssistant, api: AsyncMock) -> None:
    await _start_print(hass)
    await _set(hass, "sensor.p1s_print_progress", "95", {"unit_of_measurement": "%"})
    release = _hold(api.update_activity, _ongoing)
    await _set(hass, "sensor.p1s_print_progress", "100", {"unit_of_measurement": "%"})
    assert len(_updates(api, "ongoing")) == 3

    # The printer reports the finish before that update returns.
    await _set(hass, "sensor.p1s_print_status", "finish")
    release.set()
    await _settle(hass)

    assert _updates(api, "ended") == [_print_end(1, "Finished", "Finished")]
    [note] = _notifications(api)
    assert note["title"] == "3D printer finished the print"


async def test_print_lets_go_of_a_printer_that_stops_printing_without_finishing(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    """Offline or idle never ends a print, so without a way out the run would take over the next one."""
    await _start_print(hass, {"printer_name": "P1S"})
    await _set(hass, "sensor.p1s_print_progress", "40", {"unit_of_measurement": "%"})

    # A Wi-Fi drop: back to printing within the hour, still the same print.
    await _set(hass, "sensor.p1s_print_status", "offline")
    await _wait(hass, freezer, hours=1)
    await _set(hass, "sensor.p1s_print_status", "running")
    assert _updates(api, "ended") == []

    # Switched off at 40%: let go once it has not printed for six hours.
    await _set(hass, "sensor.p1s_print_status", "offline")
    away = _now()
    for _ in range(80):
        if _updates(api, "ended"):
            break
        await _wait(hass, freezer, minutes=5)
    assert away + 6 * 3600 <= _now() <= away + 6 * 3600 + 5 * 60
    assert _updates(api, "ended") == [_print_end(0.4, "Stopped", "Offline")]
    [note] = _notifications(api)
    assert note["title"] == "P1S stopped printing"
    assert note["body"] == "Offline at 40% for 6 hours, so the activity ended."
    sent = len(_updates(api, "ongoing"))

    # Back on the next day: idle starts nothing, and the next print is a run of its own.
    await _wait(hass, freezer, hours=14)
    await _set(hass, "sensor.p1s_print_status", "idle")
    assert len(_updates(api, "ongoing")) == sent
    await _set(hass, "sensor.p1s_print_progress", "0", {"unit_of_measurement": "%"})
    await _set(hass, "sensor.p1s_print_status", "running")
    assert api.create_activity.await_count == 2
    await _wait(hass, freezer, hours=1)
    await _set(hass, "sensor.p1s_print_progress", "100", {"unit_of_measurement": "%"})
    await _set(hass, "sensor.p1s_print_status", "finish")
    assert _notifications(api)[-1]["body"] == "Printed in 1 h 0 min."


async def test_print_says_how_it_went_when_its_live_activity_calls_are_refused(
    hass: HomeAssistant, api: AsyncMock
) -> None:
    """At the activity limit (409) create_activity fails; the finished notification is a separate send."""
    api.create_activity.side_effect = PushWardApiError("Activity limit reached", 409)
    api.update_activity.side_effect = PushWardApiError("Activity limit reached", 409)
    await _start_print(hass)
    await _set(hass, "sensor.p1s_print_status", "finish")

    [note] = _notifications(api)
    assert note["title"] == "3D printer finished the print"


async def _open_too_long(hass: HomeAssistant, api: AsyncMock, freezer, entity_id: str, inputs: dict) -> dict:
    """Open the door for longer than it may stay open and return the notification it sent."""
    await _use_blueprint(hass, "door_with_buttons", {"door_entity": entity_id, **inputs})
    attributes = hass.states.get(entity_id).attributes
    await _set(hass, entity_id, "open" if entity_id.startswith("cover.") else "on", attributes)
    await _wait(hass, freezer, minutes=9)
    assert _notifications(api) == []
    await _wait(hass, freezer, minutes=1, seconds=1)
    [note] = _notifications(api)
    return note


async def test_door_close_button_closes_the_cover(hass: HomeAssistant, api: AsyncMock, freezer) -> None:
    closed = async_mock_service(hass, "cover", "close_cover")
    hass.states.async_set("cover.garage", "closed", {"friendly_name": "Garage"})
    note = await _open_too_long(hass, api, freezer, "cover.garage", {})

    assert note["title"] == "Garage is open"
    assert note["body"] == "Open for 10 minutes."
    assert note["level"] == "time-sensitive"
    assert note["collapse_id"] == "door-cover-garage"
    close, ignore = note["actions"]
    assert (close["title"], ignore["title"]) == ("Close", "Ignore")

    # Another notification's answer is not this one's.
    hass.bus.async_fire(EVENT_NOTIFICATION_ACTION, {"action": "close_someone-else", "action_id": "close_x"})
    await _settle(hass)
    assert closed == []

    answer = {"notification_id": 7, "action_id": close["id"]}
    hass.bus.async_fire(EVENT_NOTIFICATION_ACTION, _event_data("entry", answer, dt_util.utcnow()))
    await _settle(hass)
    assert [call.data["entity_id"] for call in closed] == [["cover.garage"]]
    api.retract_notifications.assert_not_awaited()


async def test_door_ignore_does_nothing(hass: HomeAssistant, api: AsyncMock, freezer) -> None:
    closed = async_mock_service(hass, "cover", "close_cover")
    hass.states.async_set("binary_sensor.garage_contact", "off")
    hass.states.async_set("cover.garage", "closed")
    note = await _open_too_long(hass, api, freezer, "binary_sensor.garage_contact", {"close_cover": "cover.garage"})
    _close, ignore = note["actions"]

    hass.bus.async_fire(EVENT_NOTIFICATION_ACTION, {"action": ignore["id"]})
    await _settle(hass)
    await _set(hass, "binary_sensor.garage_contact", "off")

    assert closed == []
    api.retract_notifications.assert_not_awaited()


async def test_door_closing_on_its_own_takes_the_notification_back(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    hass.states.async_set("binary_sensor.front_door", "off")
    note = await _open_too_long(
        hass, api, freezer, "binary_sensor.front_door", {"open_minutes": 10, "ignore_label": "Leave it"}
    )

    # A plain door sensor with no cover to close gets no Close button.
    assert [action["title"] for action in note["actions"]] == ["Leave it"]

    await _set(hass, "binary_sensor.front_door", "off")
    api.retract_notifications.assert_awaited_once_with("door-binary_sensor-front_door")


async def test_door_closing_while_the_alert_goes_out_takes_it_back(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    hass.states.async_set("binary_sensor.front_door", "off")
    await _use_blueprint(hass, "door_with_buttons", {"door_entity": "binary_sensor.front_door"})
    release = _hold(api.create_notification)
    await _set(hass, "binary_sensor.front_door", "on")
    await _wait(hass, freezer, minutes=10, seconds=1)
    assert api.create_notification.call_count == 1

    # Closed before the send returns: the wait for it starts too late to see it.
    await _set(hass, "binary_sensor.front_door", "off")
    release.set()
    await _settle(hass)

    api.retract_notifications.assert_awaited_once_with("door-binary_sensor-front_door")


async def test_door_unanswered_stops_waiting_and_alerts_again_next_time(
    hass: HomeAssistant, api: AsyncMock, freezer
) -> None:
    closed = async_mock_service(hass, "cover", "close_cover")
    hass.states.async_set("cover.garage", "closed", {"friendly_name": "Garage"})
    note = await _open_too_long(hass, api, freezer, "cover.garage", {"answer_minutes": 30})
    close, _ignore = note["actions"]
    await _wait(hass, freezer, minutes=30, seconds=1)

    # Past the wait time the button does nothing, and the door closing takes nothing back.
    hass.bus.async_fire(EVENT_NOTIFICATION_ACTION, {"action": close["id"]})
    await _settle(hass)
    await _set(hass, "cover.garage", "closed", {"friendly_name": "Garage"})
    assert closed == []
    api.retract_notifications.assert_not_awaited()

    # The run is over, so the next time it stays open it alerts again.
    await _set(hass, "cover.garage", "open", {"friendly_name": "Garage"})
    await _wait(hass, freezer, minutes=10, seconds=1)
    assert len(_notifications(api)) == 2
