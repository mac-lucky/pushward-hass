"""Tests for PushWard config flow and subentry flow."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData, section
from homeassistant.helpers.selector import EntitySelector
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pushward import _async_entry_updated, _heal_subentry_unique_ids
from custom_components.pushward.api import PushWardAuthError
from custom_components.pushward.config_flow import (
    ENTITY_SECTIONS,
    WIDGET_SECTIONS,
    _compose_steps_rows,
    _decompose_steps_rows,
    _details_schema,
    _entity_details_to_config,
    _entity_reconfigure_defaults,
    _entity_toplevel_fields,
    _flatten_section_input,
    _group_members,
    _hex_to_rgb,
    _kv_rows_to_map,
    _map_to_kv_rows,
    _parse_board_tiles,
    _parse_csv,
    _parse_entity_input,
    _parse_log_columns,
    _parse_run_while,
    _parse_series_entities,
    _parse_state_labels,
    _parse_thresholds,
    _parse_widget_input,
    _parse_widget_stat_rows,
    _primary_series_options,
    _resolve_series_entity_labels,
    _rgb_to_hex,
    _section_errors,
    _suggest_template,
    _suggest_widget_template,
    _thermostat_gauge_defaults,
    _timeline_series_labels,
    _validate_integration_key,
    _widget_details_defaults,
    _widget_details_schema,
)
from custom_components.pushward.const import (
    APP_STORE_URL,
    BOARD_MAX_TILES,
    BOARD_TILE_ICON_MAX,
    BOARD_TILE_LABEL_MAX,
    BOARD_TILE_UNIT_MAX,
    CALENDAR_LEAD_MINUTES_MAX,
    CALENDAR_SUBTITLE_MAX,
    CONF_ACCENT_COLOR,
    CONF_ACCENT_COLOR_ATTRIBUTE,
    CONF_ACTIVITY_NAME,
    CONF_ALARM,
    CONF_BACKGROUND_COLOR,
    CONF_BACKGROUND_COLOR_ATTRIBUTE,
    CONF_BATTERY_DEVICES,
    CONF_CALENDAR_LEAD_MINUTES,
    CONF_CALENDAR_SUBTITLE_BEFORE,
    CONF_CALENDAR_SUBTITLE_DURING,
    CONF_COMPACT_LABEL,
    CONF_COMPACT_TRAILING_ICON,
    CONF_COMPACT_TRAILING_LABEL,
    CONF_COMPLETION_MESSAGE,
    CONF_CURRENT_STEP_ATTR,
    CONF_CURRENT_STEP_ENTITY,
    CONF_DECIMALS,
    CONF_DISMISSAL_TTL,
    CONF_END_DATE_ATTRIBUTE,
    CONF_END_STATES,
    CONF_ENDED_TTL,
    CONF_ENTITY_ID,
    CONF_EXPIRED_TEXT,
    CONF_FIRED_AT_ATTRIBUTE,
    CONF_FIRED_AT_ENTITY,
    CONF_FLOW_NODES,
    CONF_HEATMAP_AGGREGATE,
    CONF_HEATMAP_WEEKS,
    CONF_HISTORY_PERIOD,
    CONF_ICON,
    CONF_ICON_ATTRIBUTE,
    CONF_IMAGE_SHAPE,
    CONF_IMAGE_THUMBHASH,
    CONF_IMAGE_URL,
    CONF_INTEGRATION_KEY,
    CONF_LABEL,
    CONF_LIVE_PROGRESS,
    CONF_LOG_COLUMNS,
    CONF_LOG_LEVEL_ATTRIBUTE,
    CONF_MAX_VALUE,
    CONF_MEDIA_CONTROLS,
    CONF_MEDIA_FAVORITE_SCRIPT,
    CONF_MEDIA_TOKEN,
    CONF_MIN_VALUE,
    CONF_PRIMARY_SERIES,
    CONF_PRIORITY,
    CONF_PROGRESS_ATTRIBUTE,
    CONF_PROGRESS_ENTITY,
    CONF_REMAINING_TIME_ATTR,
    CONF_REMAINING_TIME_ENTITY,
    CONF_REMOVE_ON_END,
    CONF_RUN_WHILE,
    CONF_RUN_WHILE_STATES,
    CONF_SCALE,
    CONF_SCHEDULE_ATTRIBUTES,
    CONF_SCHEDULE_HIGH_MIN,
    CONF_SCHEDULE_LOW_MAX,
    CONF_SCHEDULE_START_KEY,
    CONF_SCHEDULE_VALUE_KEY,
    CONF_SECONDARY_URL,
    CONF_SECONDARY_URL_FOREGROUND,
    CONF_SECONDARY_URL_TITLE,
    CONF_SERIES,
    CONF_SERIES_ENTITIES,
    CONF_SERVER_URL,
    CONF_SEVERITY,
    CONF_SEVERITY_LABEL,
    CONF_SLUG,
    CONF_SMOOTHING,
    CONF_SOUND,
    CONF_STALE_TTL,
    CONF_START_STATES,
    CONF_STAT_ROWS,
    CONF_STATE_LABELS,
    CONF_STATUS_CHECKS,
    CONF_STEP_COLORS,
    CONF_STEP_LABELS,
    CONF_STEP_ROWS,
    CONF_STEP_WEIGHTS,
    CONF_STEPS_EDITOR,
    CONF_SUBTITLE_ATTRIBUTE,
    CONF_SUBTITLE_ENTITY,
    CONF_SUBTITLE_TIMER_STYLE,
    CONF_TAP_ACTION_FOREGROUND,
    CONF_TAP_ACTION_URL,
    CONF_TARGET_ATTRIBUTE,
    CONF_TARGET_ENTITY,
    CONF_TEMPLATE,
    CONF_TEXT_COLOR,
    CONF_TEXT_COLOR_ATTRIBUTE,
    CONF_THRESHOLDS,
    CONF_TILES,
    CONF_TOTAL_STEPS,
    CONF_UNIT,
    CONF_UNITS,
    CONF_UPDATE_INTERVAL,
    CONF_URL,
    CONF_URL_FOREGROUND,
    CONF_URL_TITLE,
    CONF_VALUE_ATTRIBUTE,
    CONF_VALUE_ENTITY,
    CONF_VALUE_SCALE,
    CONF_WARNING_THRESHOLD,
    CONF_WIDGET_DENSITY,
    CONF_WIDGET_NAME,
    CONF_WIDGET_POLL_INTERVAL,
    CONF_WIDGET_SEGMENTS,
    CONF_WIDGET_STALE_AFTER,
    CONF_WIDGET_STYLE,
    CONF_WIDGET_TEMPLATE,
    CONF_WIDGET_TRIGGER_MODE,
    DEFAULT_CALENDAR_LEAD_MINUTES,
    DEFAULT_IMAGE_SHAPE,
    DEFAULT_SCHEDULE_START_KEY,
    DEFAULT_SCHEDULE_VALUE_KEY,
    DEFAULT_SERVER_URL,
    DEFAULT_SUBTITLE_TIMER_STYLE,
    DEFAULT_VALUE_SCALE,
    DEFAULT_WIDGET_POLL_INTERVAL,
    DOMAIN,
    GAUGE_THRESHOLDS_MAX,
    HISTORY_PERIOD_MAX,
    IMAGE_TEMPLATES,
    IMAGE_THUMBHASH_MAX,
    LIVE_PROGRESS_TEMPLATES,
    LOG_COLUMN_LABEL_MAX,
    LOG_MAX_COLUMNS,
    MAX_COMPACT_LABEL_LEN,
    MAX_COMPACT_TRAILING_LABEL_LEN,
    MAX_SEVERITY_LABEL_LEN,
    MAX_URL_LEN,
    PLAY_STORE_URL,
    RUN_WHILE_MAX,
    SUBENTRY_TYPE_ENTITY,
    SUBENTRY_TYPE_WIDGET,
    TEMPLATES,
    THRESHOLD_LABEL_MAX,
    THRESHOLDS_MAX,
    TIMELINE_SERIES_LABEL_MAX,
    VALUE_SCALE_PERCENT,
    WIDGET_DENSITIES,
    WIDGET_LOOK_UNSET,
    WIDGET_MAX_CHECKS,
    WIDGET_MAX_STAT_ROWS,
    WIDGET_STALE_AFTER_MAX,
    WIDGET_STALE_AFTER_MIN,
    WIDGET_STAT_LABEL_MAX,
    WIDGET_STAT_UNIT_MAX,
    WIDGET_STYLES,
    WIDGET_TEMPLATE_BATTERY,
    WIDGET_TEMPLATE_COUNTDOWN,
    WIDGET_TEMPLATE_FLOW,
    WIDGET_TEMPLATE_GAUGE,
    WIDGET_TEMPLATE_HEATMAP,
    WIDGET_TEMPLATE_PROGRESS,
    WIDGET_TEMPLATE_SCHEDULE,
    WIDGET_TEMPLATE_STAT_LIST,
    WIDGET_TEMPLATE_STATUS,
    WIDGET_TEMPLATE_TREND,
    WIDGET_TEMPLATE_VALUE,
    WIDGET_TEMPLATES,
    WIDGET_TRIGGER_EVENT,
    WIDGET_TRIGGER_POLL,
    validate_url,
    widget_look_keys,
)
from custom_components.pushward.content_mapper import map_content

from .conftest import (
    IMAGE_THUMBHASH,
    IMAGE_URL,
    make_entity_config,
    make_mock_state,
    make_usage_payload,
    make_widget_config,
)

MOCK_INTEGRATION_KEY = "test-key-123"


# --- section() helpers: the detail forms now nest fields into collapsible
# sections, so a flat submission must be reshaped into {section: {field: val}}
# before it validates, and schema introspection must recurse into sections. ---


def _nest_for_schema(schema: vol.Schema, flat: dict) -> dict:
    """Reshape a flat {field: value} dict into the nested shape `schema` expects.

    Every section key present in the schema is included (empty dict when the flat
    input sets none of its fields); fields with no section stay top-level.
    """
    field_to_section: dict[str, str] = {}
    section_keys: list[str] = []
    for key, value in schema.schema.items():
        if isinstance(value, section):
            sec = key.schema if isinstance(key, vol.Marker) else key
            section_keys.append(sec)
            for inner_key in value.schema.schema:
                name = inner_key.schema if isinstance(inner_key, vol.Marker) else inner_key
                field_to_section[name] = sec
    nested: dict = {sec: {} for sec in section_keys}
    for name, value in flat.items():
        sec = field_to_section.get(name)
        if sec is not None:
            nested[sec][name] = value
        else:
            nested[name] = value
    return nested


def _nest_entity(template: str, flat: dict) -> dict:
    """Nest flat entity detail input per the section layout of `template`."""
    return _nest_for_schema(_details_schema("binary_sensor.washer", template, defaults={}), flat)


def _nest_widget(template: str, flat: dict) -> dict:
    """Nest flat widget detail input per the section layout of `template`."""
    return _nest_for_schema(_widget_details_schema("sensor.users", template, defaults={}), flat)


def _flow_schema_keys(schema: vol.Schema) -> set[str]:
    """All field names in a schema, recursing into section() groups."""
    names: set[str] = set()
    for key, value in schema.schema.items():
        if isinstance(value, section):
            names |= _flow_schema_keys(value.schema)
        else:
            names.add(key.schema if isinstance(key, vol.Marker) else key)
    return names


def _all_field_defaults(schema: vol.Schema) -> dict:
    """Flatten every field's baked-in default, recursing into section() groups."""
    out: dict = {}
    for key, value in schema.schema.items():
        if isinstance(value, section):
            out.update(_all_field_defaults(value.schema))
        else:
            default = getattr(key, "default", vol.UNDEFINED)
            if default is not vol.UNDEFINED:
                out[key.schema if isinstance(key, vol.Marker) else key] = default()
    return out


def _omit_fields(details: dict, *fields: str) -> None:
    """Drop each field from a nested submission, wherever it sits (top-level or a section).

    Simulates the user clearing a selector: HA omits that key from the section it lives in.
    """
    targets = set(fields)
    for key in list(details):
        if key in targets:
            del details[key]
        elif isinstance(details[key], dict):
            for name in targets:
                details[key].pop(name, None)


def _mock_core_input(**overrides) -> dict:
    """Build step-1 (entity + template) form input."""
    data = {
        CONF_ENTITY_ID: "binary_sensor.washer",
        CONF_TEMPLATE: "generic",
    }
    data.update(overrides)
    return data


def _mock_details_input(template: str = "generic", **overrides) -> dict:
    """Build step-2 (details) form input based on template."""
    data: dict = {}

    # States (list format from SelectSelector)
    data[CONF_START_STATES] = ["on"]
    data[CONF_END_STATES] = ["off"]

    # Template-specific fields
    if template in ("generic", "steps"):
        data[CONF_PROGRESS_ATTRIBUTE] = ""
    if template in ("generic", "countdown"):
        data[CONF_REMAINING_TIME_ATTR] = ""
    if template == "steps":
        data[CONF_TOTAL_STEPS] = 1
        data[CONF_CURRENT_STEP_ATTR] = ""
    if template == "alert":
        data[CONF_SEVERITY] = "info"
    if template == "gauge":
        data[CONF_VALUE_ATTRIBUTE] = ""
        data[CONF_MIN_VALUE] = 0.0
        data[CONF_MAX_VALUE] = 100.0
        data[CONF_UNIT] = ""
    if template == "timeline":
        data[CONF_SERIES] = []
        data[CONF_VALUE_ATTRIBUTE] = ""
        data[CONF_UNIT] = ""
        data[CONF_SCALE] = "linear"
        data[CONF_DECIMALS] = 1
        data[CONF_SMOOTHING] = False
        data[CONF_THRESHOLDS] = []
        data[CONF_HISTORY_PERIOD] = 0

    # Identity fields
    data[CONF_SLUG] = "ha-washer"
    data[CONF_ACTIVITY_NAME] = "Washer"
    data[CONF_ICON] = "circle.fill"
    data[CONF_ICON_ATTRIBUTE] = ""
    data[CONF_PRIORITY] = 1
    data[CONF_UPDATE_INTERVAL] = 5

    # Common optional fields
    data[CONF_SUBTITLE_ATTRIBUTE] = ""
    data[CONF_STATE_LABELS] = []
    if template == "countdown":
        data[CONF_COMPLETION_MESSAGE] = ""
    data[CONF_ACCENT_COLOR_ATTRIBUTE] = ""
    if template in ("steps", "alert"):
        data[CONF_URL] = ""
        data[CONF_SECONDARY_URL] = ""

    # overrides address flat field names; nest into sections afterwards so the
    # submission matches the sectioned schema the flow validates against.
    data.update(overrides)
    return _nest_entity(template, data)


def _entity_subentry_data(**overrides) -> ConfigSubentryData:
    """Build a ConfigSubentryData for pre-loading subentries."""
    data = make_entity_config(**{CONF_ICON: "circle.fill", **overrides})
    return ConfigSubentryData(
        data=data,
        subentry_type=SUBENTRY_TYPE_ENTITY,
        title=data[CONF_ACTIVITY_NAME],
        unique_id=data[CONF_ENTITY_ID],
    )


def _mock_entry(**kwargs) -> MockConfigEntry:
    """Build a MockConfigEntry with sensible defaults."""
    defaults = {
        "domain": DOMAIN,
        "title": "PushWard",
        "data": {
            CONF_SERVER_URL: DEFAULT_SERVER_URL,
            CONF_INTEGRATION_KEY: MOCK_INTEGRATION_KEY,
        },
        "version": 2,
        "unique_id": DOMAIN,
    }
    defaults.update(kwargs)
    return MockConfigEntry(**defaults)


async def _add_entity_subentry(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    core_overrides: dict | None = None,
    details_overrides: dict | None = None,
    template: str = "generic",
) -> dict:
    """Run both steps of the entity subentry add flow."""
    core = _mock_core_input(**{CONF_TEMPLATE: template, **(core_overrides or {})})
    details = _mock_details_input(template, **(details_overrides or {}))

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Step 1 → Step 2
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=core,
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "details"

    # Step 2 → Create
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=details,
    )
    return result


@pytest.fixture
def mock_api_client():
    """Mock PushWardApiClient whose key reads back account user-123 ("Test")."""
    with patch(
        "custom_components.pushward.config_flow.PushWardApiClient",
    ) as mock_cls:
        instance = mock_cls.return_value
        instance.get_me = AsyncMock(return_value=make_usage_payload())
        yield instance


@pytest.fixture(autouse=True)
def mock_session():
    """Mock async_get_clientsession for all tests."""
    with patch(
        "custom_components.pushward.config_flow.async_get_clientsession",
        return_value=MagicMock(),
    ):
        yield


@pytest.fixture(autouse=True)
def mock_setup_entry():
    """Prevent actual setup when config entry is created during tests."""
    with patch(
        "custom_components.pushward.async_setup_entry",
        return_value=True,
    ):
        yield


# --- Config flow tests ---


async def test_user_step_success(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """Test successful user setup step."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["description_placeholders"] == {"app_store_url": APP_STORE_URL, "play_store_url": PLAY_STORE_URL}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_INTEGRATION_KEY: MOCK_INTEGRATION_KEY,
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "PushWard (Test)"
    assert result["result"].unique_id == "user-123"
    assert result["data"] == {
        CONF_SERVER_URL: DEFAULT_SERVER_URL,
        CONF_INTEGRATION_KEY: MOCK_INTEGRATION_KEY,
    }
    # One try, so an unreachable API shows cannot_connect instead of a long spinner.
    mock_api_client.get_me.assert_awaited_once_with(attempts=1)


async def _submit_user_step(hass: HomeAssistant, key: str = MOCK_INTEGRATION_KEY) -> dict:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input={CONF_INTEGRATION_KEY: key})


async def test_user_step_invalid_auth(hass: HomeAssistant, mock_api_client) -> None:
    """Test user step with invalid auth."""
    mock_api_client.get_me.side_effect = PushWardAuthError("bad key")
    result = await _submit_user_step(hass, "bad-key")

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_step_cannot_connect(hass: HomeAssistant, mock_api_client) -> None:
    """Test user step with connection failure."""
    mock_api_client.get_me.side_effect = OSError("timeout")
    result = await _submit_user_step(hass)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_same_account_already_configured(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """A second key for an account that already has an entry aborts."""
    _mock_entry(unique_id="user-123").add_to_hass(hass)

    result = await _submit_user_step(hass, "another-key-same-account")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_second_account_gets_its_own_entry(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """A family member's key (another account) adds a second entry beside the first."""
    _mock_entry(unique_id="user-123").add_to_hass(hass)
    mock_api_client.get_me.return_value = make_usage_payload(id="user-456", nickname="Anna")

    result = await _submit_user_step(hass, "anna-key")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "PushWard (Anna)"
    assert result["result"].unique_id == "user-456"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


@pytest.mark.parametrize(
    ("overrides", "title"),
    [
        ({"nickname": None, "integration_key": {"id": "k1", "name": "Home Assistant"}}, "PushWard (Home Assistant)"),
        ({"nickname": None}, "PushWard"),
    ],
)
async def test_title_falls_back_to_key_name_then_brand(
    hass: HomeAssistant, mock_api_client, overrides: dict, title: str
) -> None:
    mock_api_client.get_me.return_value = make_usage_payload(**overrides)

    result = await _submit_user_step(hass)
    assert result["title"] == title


async def test_same_key_as_unmigrated_entry_aborts(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """An entry from before several accounts were allowed learns its account only once it
    loads; until then re-adding its own key must not create a duplicate."""
    _mock_entry().add_to_hass(hass)

    result = await _submit_user_step(hass, MOCK_INTEGRATION_KEY)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_step_without_account_id_cannot_connect(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """An /auth/me without an id cannot key the entry, so setup does not go ahead."""
    mock_api_client.get_me.return_value = make_usage_payload(id=None)

    result = await _submit_user_step(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


# --- Reconfigure flow tests ---


async def test_reconfigure_success(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """Test successful reconfiguration of integration key."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    new_key = "new-key-456"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_INTEGRATION_KEY: new_key,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_SERVER_URL] == DEFAULT_SERVER_URL
    assert entry.data[CONF_INTEGRATION_KEY] == new_key
    # An entry from before several accounts were allowed adopts the key's account.
    assert entry.unique_id == "user-123"


async def test_reconfigure_same_account_keeps_entry(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    entry = _mock_entry(unique_id="user-123")
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_INTEGRATION_KEY: "rotated-key"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_INTEGRATION_KEY] == "rotated-key"
    assert entry.unique_id == "user-123"


async def test_reconfigure_moves_entry_to_another_account(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """Reconfigure may switch accounts, e.g. an organization key for a personal one."""
    entry = _mock_entry(unique_id="org-1", title="PushWard (Acme)")
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_INTEGRATION_KEY: "personal-key"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_INTEGRATION_KEY] == "personal-key"
    assert entry.unique_id == "user-123"
    assert entry.title == "PushWard (Test)"


async def test_reconfigure_onto_another_entrys_account_aborts(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """Two entries never hold the same account."""
    _mock_entry(unique_id="user-123", title="PushWard (Test)").add_to_hass(hass)
    entry = _mock_entry(unique_id="user-456", title="PushWard (Anna)")
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_INTEGRATION_KEY: "key-for-user-123"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.unique_id == "user-456"
    assert entry.data[CONF_INTEGRATION_KEY] == MOCK_INTEGRATION_KEY


async def test_reconfigure_legacy_entry_to_configured_account_aborts(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """A legacy entry cannot adopt an account another entry already has."""
    _mock_entry(unique_id="user-123", title="PushWard (Test)").add_to_hass(hass)
    legacy = _mock_entry()
    legacy.add_to_hass(hass)

    result = await legacy.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_INTEGRATION_KEY: "key-for-user-123"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert legacy.unique_id == DOMAIN


async def test_reconfigure_invalid_auth(hass: HomeAssistant, mock_api_client) -> None:
    """Test reconfigure with invalid auth shows error."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    mock_api_client.get_me.side_effect = PushWardAuthError("bad key")
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_INTEGRATION_KEY: "bad-key",
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


# --- Reauth flow tests ---


async def test_reauth_success(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    """Test successful reauthentication with a new key."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    new_key = "new-valid-key-789"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_INTEGRATION_KEY: new_key},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_INTEGRATION_KEY] == new_key
    assert entry.data[CONF_SERVER_URL] == DEFAULT_SERVER_URL
    assert entry.unique_id == "user-123"


async def test_reauth_other_account_aborts(
    hass: HomeAssistant,
    mock_api_client,
) -> None:
    entry = _mock_entry(unique_id="user-123")
    entry.add_to_hass(hass)
    mock_api_client.get_me.return_value = make_usage_payload(id="user-456")

    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_INTEGRATION_KEY: "someone-elses-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert entry.data[CONF_INTEGRATION_KEY] == MOCK_INTEGRATION_KEY


async def test_reauth_invalid_key(hass: HomeAssistant, mock_api_client) -> None:
    """Test reauth with an invalid key shows error."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    mock_api_client.get_me.side_effect = PushWardAuthError("bad key")
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_INTEGRATION_KEY: "still-bad-key"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reauth_cannot_connect(hass: HomeAssistant, mock_api_client) -> None:
    """Test reauth when server is unreachable shows error."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    mock_api_client.get_me.side_effect = OSError("timeout")
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_INTEGRATION_KEY: "some-key"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


# --- URL validation tests ---


@pytest.mark.parametrize(
    "url",
    [
        "https://pushward.example.com",
        "http://192.168.1.100:8080",
        "http://localhost:8080",
    ],
)
def test_validate_url_accepts_http_https(url: str) -> None:
    """Test that validate_url accepts http and https URLs."""
    assert validate_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "ftp://evil.example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "gopher://evil.example.com",
        "not-a-url",
    ],
)
def test_validate_url_rejects_non_http_schemes(url: str) -> None:
    """Test that validate_url rejects non-http/https schemes."""
    with pytest.raises(vol.Invalid):
        validate_url(url)


# --- _validate_integration_key helper tests ---


async def test_validate_integration_key_success(hass: HomeAssistant, mock_api_client) -> None:
    """Successful validation returns no errors and the account profile."""
    errors, me = await _validate_integration_key(hass, "valid-key", "test")
    assert errors == {}
    assert me["id"] == "user-123"


async def test_validate_integration_key_auth_error(hass: HomeAssistant, mock_api_client) -> None:
    """Auth error returns invalid_auth."""
    mock_api_client.get_me.side_effect = PushWardAuthError("bad key")
    errors, _ = await _validate_integration_key(hass, "bad-key", "test")
    assert errors == {"base": "invalid_auth"}


async def test_validate_integration_key_unexpected_error(hass: HomeAssistant, mock_api_client) -> None:
    """Unexpected error returns cannot_connect."""
    mock_api_client.get_me.side_effect = OSError("timeout")
    errors, _ = await _validate_integration_key(hass, "some-key", "test")
    assert errors == {"base": "cannot_connect"}


# --- Subentry flow tests (add entity — two-step) ---


async def test_subentry_add_entity(hass: HomeAssistant) -> None:
    """Test adding an entity through the two-step subentry flow."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Washer"

    subentries = list(entry.subentries.values())
    assert len(subentries) == 1
    assert subentries[0].data[CONF_ENTITY_ID] == "binary_sensor.washer"
    assert subentries[0].data[CONF_SLUG] == "ha-washer"
    assert subentries[0].data[CONF_START_STATES] == ["on"]
    assert subentries[0].data[CONF_END_STATES] == ["off"]


async def test_subentry_add_entity_sanitizes_slug(hass: HomeAssistant) -> None:
    """Test that user-provided slugs are sanitized."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_SLUG: "My--Slug!@#$%"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_SLUG] == "my-slug"


async def test_subentry_add_entity_empty_slug_auto_generates(hass: HomeAssistant) -> None:
    """Test that empty slug falls back to auto-generated slug."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_SLUG: ""})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_SLUG] == "ha-binary_sensor-washer"


async def test_subentry_add_steps_entity(hass: HomeAssistant) -> None:
    """Test adding a steps entity persists total_steps and current_step_attribute."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={CONF_TOTAL_STEPS: 5, CONF_CURRENT_STEP_ATTR: "step"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_TEMPLATE] == "steps"
    assert subentries[0].data[CONF_TOTAL_STEPS] == 5
    assert subentries[0].data[CONF_CURRENT_STEP_ATTR] == "step"


async def test_subentry_add_alert_entity(hass: HomeAssistant) -> None:
    """Test adding an alert entity persists severity."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="alert",
        details_overrides={CONF_SEVERITY: "critical"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_TEMPLATE] == "alert"
    assert subentries[0].data[CONF_SEVERITY] == "critical"


async def test_subentry_add_countdown_entity(hass: HomeAssistant) -> None:
    """Test adding a countdown entity — no steps/alert fields shown."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="countdown",
        details_overrides={CONF_REMAINING_TIME_ATTR: "remaining"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_TEMPLATE] == "countdown"
    assert subentries[0].data[CONF_REMAINING_TIME_ATTR] == "remaining"
    # Steps/alert fields should get defaults (not in the form)
    assert subentries[0].data[CONF_TOTAL_STEPS] == 1
    assert subentries[0].data[CONF_SEVERITY] == "info"


async def test_subentry_generic_hides_steps_alert_fields(hass: HomeAssistant) -> None:
    """Test that generic template doesn't include steps/alert fields in step 2."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    # Step 1
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "generic"}),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "details"

    # Check which fields are in the schema
    schema_keys = _flow_schema_keys(result["data_schema"])
    assert CONF_PROGRESS_ATTRIBUTE in schema_keys
    assert CONF_REMAINING_TIME_ATTR in schema_keys
    assert CONF_TOTAL_STEPS not in schema_keys
    assert CONF_CURRENT_STEP_ATTR not in schema_keys
    assert CONF_SEVERITY not in schema_keys


async def test_subentry_steps_shows_steps_fields(hass: HomeAssistant) -> None:
    """Test that steps template shows total_steps and current_step_attribute."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "steps"}),
    )
    assert result["step_id"] == "details"

    schema_keys = _flow_schema_keys(result["data_schema"])
    assert CONF_TOTAL_STEPS in schema_keys
    assert CONF_CURRENT_STEP_ATTR in schema_keys
    assert CONF_PROGRESS_ATTRIBUTE in schema_keys
    # live_progress animates the current step across start_date..end_date, which is
    # only derivable from a remaining-time source -- so steps must offer one.
    assert CONF_LIVE_PROGRESS in schema_keys
    assert CONF_REMAINING_TIME_ATTR in schema_keys
    assert CONF_SEVERITY not in schema_keys


@pytest.mark.parametrize("template", LIVE_PROGRESS_TEMPLATES)
def test_live_progress_templates_also_offer_a_remaining_time_source(template: str) -> None:
    """A live_progress toggle without a remaining-time source can never fire."""
    schema_keys = _flow_schema_keys(_details_schema("binary_sensor.washer", template, {}))
    assert CONF_LIVE_PROGRESS in schema_keys
    assert CONF_REMAINING_TIME_ATTR in schema_keys
    assert CONF_REMAINING_TIME_ENTITY in schema_keys


async def test_subentry_alert_shows_severity(hass: HomeAssistant) -> None:
    """Test that alert template shows severity but not steps fields."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "alert"}),
    )
    assert result["step_id"] == "details"

    schema_keys = _flow_schema_keys(result["data_schema"])
    assert CONF_SEVERITY in schema_keys
    assert CONF_TOTAL_STEPS not in schema_keys
    assert CONF_CURRENT_STEP_ATTR not in schema_keys
    assert CONF_PROGRESS_ATTRIBUTE not in schema_keys
    assert CONF_REMAINING_TIME_ATTR not in schema_keys


async def test_subentry_countdown_shows_remaining_time(hass: HomeAssistant) -> None:
    """Test that countdown template shows remaining_time but not steps/alert fields."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "countdown"}),
    )
    assert result["step_id"] == "details"

    schema_keys = _flow_schema_keys(result["data_schema"])
    assert CONF_REMAINING_TIME_ATTR in schema_keys
    assert CONF_PROGRESS_ATTRIBUTE not in schema_keys
    assert CONF_TOTAL_STEPS not in schema_keys
    assert CONF_SEVERITY not in schema_keys


async def test_subentry_add_gauge_entity(hass: HomeAssistant) -> None:
    """Test adding a gauge entity persists min/max/unit/value_attribute."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="gauge",
        details_overrides={
            CONF_VALUE_ATTRIBUTE: "temperature",
            CONF_MIN_VALUE: -10.0,
            CONF_MAX_VALUE: 50.0,
            CONF_UNIT: "\u00b0C",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_TEMPLATE] == "gauge"
    assert subentries[0].data[CONF_MIN_VALUE] == -10.0
    assert subentries[0].data[CONF_MAX_VALUE] == 50.0
    assert subentries[0].data[CONF_UNIT] == "\u00b0C"
    assert subentries[0].data[CONF_VALUE_ATTRIBUTE] == "temperature"


async def test_subentry_gauge_rejects_min_gte_max(hass: HomeAssistant) -> None:
    """Test that gauge rejects min_value >= max_value and re-shows the form."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "gauge"}),
    )
    assert result["step_id"] == "details"

    # Submit with min >= max
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("gauge", **{CONF_MIN_VALUE: 100.0, CONF_MAX_VALUE: 50.0}),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "details"
    assert CONF_MIN_VALUE in result["errors"]


async def test_subentry_gauge_shows_gauge_fields(hass: HomeAssistant) -> None:
    """Test that gauge template shows value/min/max/unit but not steps/alert fields."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "gauge"}),
    )
    assert result["step_id"] == "details"

    schema_keys = _flow_schema_keys(result["data_schema"])
    assert CONF_VALUE_ATTRIBUTE in schema_keys
    assert CONF_MIN_VALUE in schema_keys
    assert CONF_MAX_VALUE in schema_keys
    assert CONF_UNIT in schema_keys
    # Should NOT show other template fields
    assert CONF_TOTAL_STEPS not in schema_keys
    assert CONF_CURRENT_STEP_ATTR not in schema_keys
    assert CONF_SEVERITY not in schema_keys
    assert CONF_PROGRESS_ATTRIBUTE not in schema_keys
    assert CONF_REMAINING_TIME_ATTR not in schema_keys


async def test_subentry_duplicate_entity_aborts(hass: HomeAssistant) -> None:
    """Test that adding the same entity twice is aborted."""
    entry = _mock_entry(subentries_data=[_entity_subentry_data()])
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


# --- Subentry reconfigure flow tests (two-step) ---


async def test_subentry_reconfigure(hass: HomeAssistant) -> None:
    """Test reconfiguring an existing entity subentry (two-step)."""
    entry = _mock_entry(subentries_data=[_entity_subentry_data()])
    entry.add_to_hass(hass)

    subentry_id = next(iter(entry.subentries))

    # Step 1: entity + template
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "details"

    # Step 2: all details including name and priority changes
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("generic", **{CONF_ACTIVITY_NAME: "My Washer", CONF_PRIORITY: 5}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"

    subentry = entry.subentries[subentry_id]
    assert subentry.data[CONF_ACTIVITY_NAME] == "My Washer"
    assert subentry.data[CONF_PRIORITY] == 5


async def test_subentry_dismissal_ttl_round_trips(hass: HomeAssistant) -> None:
    """dismissal_ttl persists through the add flow and survives a reconfigure that changes it."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_DISMISSAL_TTL: 60})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentry_id = next(iter(entry.subentries))
    assert entry.subentries[subentry_id].data[CONF_DISMISSAL_TTL] == 60

    # Reconfigure: the stored value rehydrates as the field default, and 0 (remove
    # immediately) is a valid new value that must persist rather than read as "unset".
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(),
    )
    assert result["step_id"] == "details"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("generic", **{CONF_DISMISSAL_TTL: 0}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_DISMISSAL_TTL] == 0


def _snapshot(subentry) -> tuple:
    """A copy of what reconfigure may change (HA updates the subentry object in place)."""
    return dict(subentry.data), subentry.unique_id, subentry.title


async def _reconfigure_entity_onto(hass: HomeAssistant, entry: MockConfigEntry, subentry_id: str, entity_id: str):
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**{CONF_ENTITY_ID: entity_id})
    )
    return await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=_mock_details_input())


async def test_reconfigure_entity_onto_a_tracked_entity_aborts(hass: HomeAssistant) -> None:
    """Two subentries tracking one entity would leave one of them listening forever."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(),
            _entity_subentry_data(**{CONF_ENTITY_ID: "binary_sensor.dryer", CONF_ACTIVITY_NAME: "Dryer"}),
        ]
    )
    entry.add_to_hass(hass)
    washer_id = next(sid for sid, sub in entry.subentries.items() if sub.unique_id == "binary_sensor.washer")
    before = _snapshot(entry.subentries[washer_id])

    result = await _reconfigure_entity_onto(hass, entry, washer_id, "binary_sensor.dryer")

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert _snapshot(entry.subentries[washer_id]) == before


async def test_reconfigure_entity_onto_a_free_entity_moves_the_unique_id(hass: HomeAssistant) -> None:
    entry = _mock_entry(subentries_data=[_entity_subentry_data()])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_entity_onto(hass, entry, subentry_id, "binary_sensor.dishwasher")

    assert result["reason"] == "reconfigure_successful"
    subentry = entry.subentries[subentry_id]
    assert subentry.data[CONF_ENTITY_ID] == "binary_sensor.dishwasher"
    assert subentry.unique_id == "binary_sensor.dishwasher"


async def test_reconfigure_entity_left_on_another_unique_id_still_aborts(hass: HomeAssistant) -> None:
    """A subentry an older version moved keeps its old unique_id; its data still counts."""
    moved = _entity_subentry_data(**{CONF_ENTITY_ID: "binary_sensor.dryer"})
    moved["unique_id"] = "binary_sensor.old"
    entry = _mock_entry(subentries_data=[_entity_subentry_data(), moved])
    entry.add_to_hass(hass)
    washer_id = next(sid for sid, sub in entry.subentries.items() if sub.unique_id == "binary_sensor.washer")

    result = await _reconfigure_entity_onto(hass, entry, washer_id, "binary_sensor.dryer")

    assert result["reason"] == "already_configured"
    assert entry.subentries[washer_id].data[CONF_ENTITY_ID] == "binary_sensor.washer"


def _moved_entity(entity_id: str, stale_unique_id: str) -> ConfigSubentryData:
    """A subentry an older version moved to entity_id without moving its unique_id."""
    moved = _entity_subentry_data(**{CONF_ENTITY_ID: entity_id})
    moved["unique_id"] = stale_unique_id
    return moved


def _uids(entry: MockConfigEntry) -> dict[str, str | None]:
    """Each subentry's unique_id by the entity it tracks."""
    return {sub.data[CONF_ENTITY_ID]: sub.unique_id for sub in entry.subentries.values()}


def _count_updates(hass: HomeAssistant, entry: MockConfigEntry) -> AsyncMock:
    """Heal the stale unique_ids as setup does, then count updates; each is one reload of every manager."""
    _heal_subentry_unique_ids(hass, entry)
    listener = AsyncMock()
    entry.add_update_listener(listener)
    return listener


async def _assert_one_update(hass: HomeAssistant, entry: MockConfigEntry, listener: AsyncMock) -> None:
    """One submit is one saved entry update, and the healed ids are what is saved."""
    await hass.async_block_till_done()
    assert listener.call_count == 1
    saved = {sub["subentry_id"]: sub["unique_id"] for sub in entry.as_dict()["subentries"]}
    assert saved == {sid: sub.unique_id for sid, sub in entry.subentries.items()}


async def test_reconfigure_entity_onto_an_entity_held_only_as_a_stale_unique_id(hass: HomeAssistant) -> None:
    entry = _mock_entry(
        subentries_data=[
            _moved_entity("binary_sensor.dryer", "binary_sensor.washer"),
            _entity_subentry_data(**{CONF_ENTITY_ID: "binary_sensor.dishwasher"}),
        ]
    )
    entry.add_to_hass(hass)
    dishwasher_id = next(sid for sid, sub in entry.subentries.items() if sub.unique_id == "binary_sensor.dishwasher")
    updates = _count_updates(hass, entry)

    result = await _reconfigure_entity_onto(hass, entry, dishwasher_id, "binary_sensor.washer")

    assert result["reason"] == "reconfigure_successful"
    assert _uids(entry) == {
        "binary_sensor.dryer": "binary_sensor.dryer",
        "binary_sensor.washer": "binary_sensor.washer",
    }
    await _assert_one_update(hass, entry, updates)


async def test_reconfigure_entity_in_place_frees_its_id_from_a_stale_holder(hass: HomeAssistant) -> None:
    """X tracks dryer under the washer id, Y holds the dryer id but tracks dishwasher: X still saves."""
    entry = _mock_entry(
        subentries_data=[
            _moved_entity("binary_sensor.dryer", "binary_sensor.washer"),
            _moved_entity("binary_sensor.dishwasher", "binary_sensor.dryer"),
        ]
    )
    entry.add_to_hass(hass)
    dryer_id = next(sid for sid, sub in entry.subentries.items() if sub.data[CONF_ENTITY_ID] == "binary_sensor.dryer")
    updates = _count_updates(hass, entry)

    result = await _reconfigure_entity_onto(hass, entry, dryer_id, "binary_sensor.dryer")

    assert result["reason"] == "reconfigure_successful"
    assert _uids(entry) == {
        "binary_sensor.dryer": "binary_sensor.dryer",
        "binary_sensor.dishwasher": "binary_sensor.dishwasher",
    }
    await _assert_one_update(hass, entry, updates)


async def test_add_entity_onto_an_id_a_chain_of_stale_holders_held(hass: HomeAssistant) -> None:
    entry = _mock_entry(
        subentries_data=[
            _moved_entity("binary_sensor.dishwasher", "binary_sensor.washer"),
            _moved_entity("binary_sensor.oven", "binary_sensor.dishwasher"),
        ]
    )
    entry.add_to_hass(hass)
    updates = _count_updates(hass, entry)

    result = await _add_entity_subentry(hass, entry)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert _uids(entry) == {
        "binary_sensor.dishwasher": "binary_sensor.dishwasher",
        "binary_sensor.oven": "binary_sensor.oven",
        "binary_sensor.washer": "binary_sensor.washer",
    }
    await _assert_one_update(hass, entry, updates)


def test_heal_leaves_a_duplicate_of_a_rightly_held_id_without_one(hass: HomeAssistant) -> None:
    """Two subentries tracking one entity: the one holding its id keeps it, the stale copy gets none."""
    entry = _mock_entry(
        subentries_data=[_entity_subentry_data(), _moved_entity("binary_sensor.washer", "binary_sensor.old")]
    )
    entry.add_to_hass(hass)

    _heal_subentry_unique_ids(hass, entry)

    assert sorted(sub.unique_id or "" for sub in entry.subentries.values()) == ["", "binary_sensor.washer"]


def test_heal_swaps_two_subentries_holding_each_other_s_id(hass: HomeAssistant) -> None:
    entry = _mock_entry(
        subentries_data=[
            _moved_entity("binary_sensor.dryer", "binary_sensor.washer"),
            _moved_entity("binary_sensor.washer", "binary_sensor.dryer"),
        ]
    )
    entry.add_to_hass(hass)

    _heal_subentry_unique_ids(hass, entry)

    assert _uids(entry) == {
        "binary_sensor.dryer": "binary_sensor.dryer",
        "binary_sensor.washer": "binary_sensor.washer",
    }


async def test_a_reload_queued_behind_an_unload_leaves_the_managers_stopped(hass: HomeAssistant) -> None:
    """A save that waited on the reload lock must not restart managers its entry no longer owns."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    manager = AsyncMock()
    data = {"manager": manager, "e2e_key": None, "reload_lock": asyncio.Lock()}
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = data

    async with data["reload_lock"]:
        queued = hass.async_create_task(_async_entry_updated(hass, entry))
        await asyncio.sleep(0)
        hass.data[DOMAIN].pop(entry.entry_id)
    await queued

    manager.async_reload.assert_not_awaited()


def _widget_subentry_data(**overrides) -> ConfigSubentryData:
    data = make_widget_config(**overrides)
    return ConfigSubentryData(
        data=data, subentry_type=SUBENTRY_TYPE_WIDGET, title=data[CONF_WIDGET_NAME], unique_id=data[CONF_SLUG]
    )


async def _reconfigure_widget_onto(hass: HomeAssistant, entry: MockConfigEntry, subentry_id: str, slug: str):
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_widget_step1(**{CONF_SLUG: slug})
    )
    return await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_nest_widget(WIDGET_TEMPLATE_VALUE, _widget_details())
    )


async def test_reconfigure_widget_onto_a_taken_slug_aborts(hass: HomeAssistant) -> None:
    entry = _mock_entry(subentries_data=[_widget_subentry_data(), _widget_subentry_data(**{CONF_SLUG: "ha-load"})])
    entry.add_to_hass(hass)
    users_id = next(sid for sid, sub in entry.subentries.items() if sub.unique_id == "ha-users")
    before = _snapshot(entry.subentries[users_id])

    result = await _reconfigure_widget_onto(hass, entry, users_id, "ha-load")

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert _snapshot(entry.subentries[users_id]) == before


async def test_reconfigure_widget_onto_a_free_slug_moves_the_unique_id(hass: HomeAssistant) -> None:
    entry = _mock_entry(subentries_data=[_widget_subentry_data()])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_widget_onto(hass, entry, subentry_id, "ha-members")

    assert result["reason"] == "reconfigure_successful"
    subentry = entry.subentries[subentry_id]
    assert subentry.data[CONF_SLUG] == "ha-members"
    assert subentry.unique_id == "ha-members"


async def test_reconfigure_widget_onto_a_slug_held_only_as_a_stale_unique_id(hass: HomeAssistant) -> None:
    moved = _widget_subentry_data(**{CONF_SLUG: "ha-old"})
    moved["unique_id"] = "ha-members"
    entry = _mock_entry(subentries_data=[moved, _widget_subentry_data()])
    entry.add_to_hass(hass)
    users_id = next(sid for sid, sub in entry.subentries.items() if sub.unique_id == "ha-users")
    updates = _count_updates(hass, entry)

    result = await _reconfigure_widget_onto(hass, entry, users_id, "ha-members")

    assert result["reason"] == "reconfigure_successful"
    assert {sub.data[CONF_SLUG]: sub.unique_id for sub in entry.subentries.values()} == {
        "ha-old": "ha-old",
        "ha-members": "ha-members",
    }
    await _assert_one_update(hass, entry, updates)


# --- Template auto-suggestion tests ---


async def test_subentry_suggests_gauge_for_measurement_sensor(hass: HomeAssistant) -> None:
    """Submitting generic for a measurement sensor re-shows step 1 with gauge suggested."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set(
        "sensor.temperature",
        "22.5",
        {"device_class": "temperature", "state_class": "measurement", "friendly_name": "Temp"},
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    # Submit step 1 with default generic
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_TEMPLATE: "generic"},
    )
    # Should re-show step 1 with gauge suggested
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Accept suggestion
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_TEMPLATE: "gauge"},
    )
    assert result["step_id"] == "details"


async def test_subentry_suggests_gauge_for_light(hass: HomeAssistant) -> None:
    """Light domain auto-suggests gauge template."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set("light.lamp", "on", {"friendly_name": "Lamp", "brightness": 128})

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "light.lamp", CONF_TEMPLATE: "generic"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"


async def test_subentry_suggests_countdown_for_timer(hass: HomeAssistant) -> None:
    """Timer domain auto-suggests countdown template."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set("timer.tea", "idle", {"friendly_name": "Tea Timer"})

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "timer.tea", CONF_TEMPLATE: "generic"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"


async def test_subentry_no_suggestion_when_non_generic(hass: HomeAssistant) -> None:
    """User explicitly picking a non-generic template skips suggestion."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set(
        "sensor.temperature",
        "22.5",
        {"device_class": "temperature", "state_class": "measurement"},
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    # User explicitly picks alert — should go straight to details
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_TEMPLATE: "alert"},
    )
    assert result["step_id"] == "details"


async def test_subentry_no_suggestion_for_binary_sensor(hass: HomeAssistant) -> None:
    """binary_sensor has no better suggestion — goes straight to details."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set("binary_sensor.door", "off", {"friendly_name": "Door"})

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "binary_sensor.door", CONF_TEMPLATE: "generic"},
    )
    assert result["step_id"] == "details"


async def test_subentry_suggestion_only_offered_once(hass: HomeAssistant) -> None:
    """User overrides suggestion back to generic — proceeds without loop."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set(
        "sensor.temp",
        "22.5",
        {"device_class": "temperature", "state_class": "measurement"},
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    # First submit: generic → re-show with gauge
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temp", CONF_TEMPLATE: "generic"},
    )
    assert result["step_id"] == "user"

    # Second submit: override back to generic → should proceed (no infinite loop)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temp", CONF_TEMPLATE: "generic"},
    )
    assert result["step_id"] == "details"


# --- Widget template auto-suggestion ---


async def test_widget_subentry_suggests_gauge_for_measurement_sensor(hass: HomeAssistant) -> None:
    """Submitting the default value template for a measurement sensor re-shows step 1 with gauge."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set(
        "sensor.temperature",
        "22.5",
        {"device_class": "temperature", "state_class": "measurement", "friendly_name": "Temp"},
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE, CONF_SLUG: ""},
    )
    # Re-shown at step 1 with gauge suggested, not advanced to details
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Accept the suggestion
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_GAUGE, CONF_SLUG: ""},
    )
    assert result["step_id"] == "details"


async def test_widget_subentry_suggests_status_for_binary_sensor(hass: HomeAssistant) -> None:
    """A binary_sensor auto-suggests the status widget."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set("binary_sensor.door", "off", {"friendly_name": "Door"})

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "binary_sensor.door", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE, CONF_SLUG: ""},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"


async def test_widget_subentry_no_suggestion_for_plain_sensor(hass: HomeAssistant) -> None:
    """A plain sensor (no measurement/device_class) keeps value and goes to details."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set("sensor.plain", "42", {"friendly_name": "Plain"})

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.plain", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE, CONF_SLUG: ""},
    )
    assert result["step_id"] == "details"


async def test_widget_subentry_no_suggestion_when_non_value(hass: HomeAssistant) -> None:
    """Explicitly picking a non-value template skips the suggestion."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set(
        "sensor.temperature",
        "22.5",
        {"device_class": "temperature", "state_class": "measurement"},
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    # User picks status outright - straight to details, no re-show
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STATUS, CONF_SLUG: ""},
    )
    assert result["step_id"] == "details"


async def test_widget_subentry_suggestion_only_offered_once(hass: HomeAssistant) -> None:
    """Overriding the suggestion back to value proceeds without looping."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set(
        "sensor.temperature",
        "22.5",
        {"device_class": "temperature", "state_class": "measurement"},
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    # First submit: value -> re-show with gauge
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE, CONF_SLUG: ""},
    )
    assert result["step_id"] == "user"

    # Second submit: keep value -> proceeds (no infinite loop)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE, CONF_SLUG: ""},
    )
    assert result["step_id"] == "details"


async def test_suggest_widget_template_status_domains_need_no_state(hass: HomeAssistant) -> None:
    """lock/switch/cover/binary_sensor suggest status from the domain alone, even with no state."""
    for entity_id in ("lock.front", "switch.fan", "cover.garage", "binary_sensor.door"):
        assert _suggest_widget_template(hass, entity_id) == WIDGET_TEMPLATE_STATUS


def test_suggest_widget_template_defaults_to_value_without_hass() -> None:
    """No hass -> value; a bare word (no entity) -> value."""
    assert _suggest_widget_template(None, "sensor.x") == WIDGET_TEMPLATE_VALUE
    assert _suggest_widget_template(None, "") == WIDGET_TEMPLATE_VALUE


async def test_suggest_widget_template_branches(hass: HomeAssistant) -> None:
    """Domain/device_class/state_class drive the gauge/status/value split."""
    hass.states.async_set("lock.front", "locked")
    hass.states.async_set("cover.garage", "open")
    hass.states.async_set("sensor.power", "120", {"device_class": "power"})
    hass.states.async_set("sensor.energy", "5", {"state_class": "measurement"})
    hass.states.async_set("sensor.text", "hello")

    assert _suggest_widget_template(hass, "lock.front") == WIDGET_TEMPLATE_STATUS
    assert _suggest_widget_template(hass, "cover.garage") == WIDGET_TEMPLATE_STATUS
    assert _suggest_widget_template(hass, "sensor.power") == WIDGET_TEMPLATE_GAUGE
    assert _suggest_widget_template(hass, "sensor.energy") == WIDGET_TEMPLATE_GAUGE
    assert _suggest_widget_template(hass, "sensor.text") == WIDGET_TEMPLATE_VALUE


def test_gauge_min_max_use_number_selector() -> None:
    """The gauge min/max fields render as a NumberSelector box, not a bare float coerce."""
    for schema in (
        _details_schema("sensor.foo", "gauge", defaults={}),
        _widget_details_schema("sensor.foo", WIDGET_TEMPLATE_GAUGE, defaults={}),
    ):
        by_key = {(k.schema if hasattr(k, "schema") else k): v for k, v in schema.schema.items()}
        for field in (CONF_MIN_VALUE, CONF_MAX_VALUE):
            sel = by_key[field]
            assert type(sel).__name__ == "NumberSelector", f"{field} is {type(sel).__name__}"
            assert sel.config.get("step") == "any"


# --- State labels parsing ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("heating=Warming Up, cooling=Cooling Down", {"heating": "Warming Up", "cooling": "Cooling Down"}),
        ("on=Active", {"on": "Active"}),
        ("", {}),
        ("bad format, no equals", {}),
        ("a=1, =empty_key, c=3", {"a": "1", "c": "3"}),
    ],
)
def test_parse_state_labels(raw: str, expected: dict) -> None:
    """Test _parse_state_labels parses various inputs correctly."""
    assert _parse_state_labels(raw) == expected


@pytest.mark.parametrize(
    ("hex_color", "expected"),
    [
        ("#ff8040", [255, 128, 64]),
        ("#000000", [0, 0, 0]),
        ("#ffffff", [255, 255, 255]),
        ("", None),
        ("#xyz", None),
        ("ff8040", None),
        ("#ff80", None),
    ],
)
def test_hex_to_rgb(hex_color: str, expected: list[int] | None) -> None:
    """Test _hex_to_rgb converts hex strings to RGB lists."""
    assert _hex_to_rgb(hex_color) == expected


@pytest.mark.parametrize(
    ("rgb", "expected"),
    [
        ([255, 128, 64], "#ff8040"),
        ([0, 0, 0], "#000000"),
        (None, ""),
        ([1, 2], ""),
        ("not a list", ""),
    ],
)
def test_rgb_to_hex(rgb: list[int] | None, expected: str) -> None:
    """Test _rgb_to_hex converts RGB lists to hex strings."""
    assert _rgb_to_hex(rgb) == expected


@pytest.mark.parametrize(
    ("csv_str", "expected"),
    [
        ("a, b, c", ["a", "b", "c"]),
        ("", []),
        ("  one  ,  two  ", ["one", "two"]),
        (",,,", []),
        ("single", ["single"]),
    ],
)
def test_parse_csv(csv_str: str, expected: list[str]) -> None:
    """Test _parse_csv splits and strips comma-separated values."""
    assert _parse_csv(csv_str) == expected


# --- New field tests (two-step) ---


async def test_subentry_add_entity_with_state_labels(hass: HomeAssistant) -> None:
    """State-label rows are stored as a {state: label} dict."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        details_overrides={
            CONF_STATE_LABELS: [
                {"state": "heating", CONF_LABEL: "Warming Up"},
                {"state": "idle", CONF_LABEL: "Standby"},
            ]
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_STATE_LABELS] == {"heating": "Warming Up", "idle": "Standby"}


async def test_subentry_add_entity_state_labels_legacy_string_still_parses() -> None:
    """A stored/legacy 'state=Label, ...' string still decomposes into the dict."""
    result = _parse_entity_input(_base_user_input(**{CONF_STATE_LABELS: "heating=Warming Up, idle=Standby"}))
    assert result[CONF_STATE_LABELS] == {"heating": "Warming Up", "idle": "Standby"}


async def test_subentry_add_entity_with_subtitle_attribute(hass: HomeAssistant) -> None:
    """Subtitle attribute is stored in subentry data."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_SUBTITLE_ATTRIBUTE: "media_title"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_SUBTITLE_ATTRIBUTE] == "media_title"


async def test_subentry_add_entity_with_completion_message(hass: HomeAssistant) -> None:
    """Completion message is stored in subentry data (countdown template only)."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="countdown",
        details_overrides={CONF_COMPLETION_MESSAGE: "Wash Done"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_COMPLETION_MESSAGE] == "Wash Done"


async def test_subentry_completion_message_only_for_countdown(hass: HomeAssistant) -> None:
    """completion_message field appears in schema only for countdown template."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    for template, expected in [
        ("generic", False),
        ("countdown", True),
        ("steps", False),
        ("alert", False),
        ("gauge", False),
        ("timeline", False),
    ]:
        result = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_TYPE_ENTITY),
            context={"source": config_entries.SOURCE_USER},
        )
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input=_mock_core_input(**{CONF_TEMPLATE: template}),
        )
        assert result["step_id"] == "details"
        schema_keys = _flow_schema_keys(result["data_schema"])
        assert (CONF_COMPLETION_MESSAGE in schema_keys) is expected, (
            f"template={template} expected completion_message={expected} but got keys={schema_keys}"
        )


async def test_subentry_add_entity_with_urls(hass: HomeAssistant) -> None:
    """URLs are validated and stored."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="alert",
        details_overrides={
            CONF_URL: "https://ha.local/lovelace/laundry",
            CONF_SECONDARY_URL: "https://ha.local/lovelace/overview",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_URL] == "https://ha.local/lovelace/laundry"
    assert subentries[0].data[CONF_SECONDARY_URL] == "https://ha.local/lovelace/overview"


async def test_subentry_add_entity_with_icon_attribute(hass: HomeAssistant) -> None:
    """Icon attribute is stored."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_ICON_ATTRIBUTE: "sf_symbol"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_ICON_ATTRIBUTE] == "sf_symbol"


async def test_subentry_reconfigure_clearing_attribute_selectors(hass: HomeAssistant) -> None:
    """Clearing attribute selectors during reconfigure saves empty strings.

    When a user presses X on an AttributeSelector, HA omits the key from
    the form submission. The old code used vol.Optional(default=old_value)
    which re-filled the old value. The fix uses suggested_value so clearing
    actually persists.
    """
    # Start with attribute selectors populated
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                icon_attribute="rgb_color",
                subtitle_attribute="xy_color",
                progress_attribute="brightness",
                accent_color_attribute="hs_color",
            )
        ]
    )
    entry.add_to_hass(hass)

    subentry_id = next(iter(entry.subentries))

    # Verify precondition: attributes are set
    assert entry.subentries[subentry_id].data[CONF_ICON_ATTRIBUTE] == "rgb_color"
    assert entry.subentries[subentry_id].data[CONF_SUBTITLE_ATTRIBUTE] == "xy_color"
    assert entry.subentries[subentry_id].data[CONF_PROGRESS_ATTRIBUTE] == "brightness"
    assert entry.subentries[subentry_id].data[CONF_ACCENT_COLOR_ATTRIBUTE] == "hs_color"

    # Step 1: reconfigure
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(),
    )
    assert result["step_id"] == "details"

    # Step 2: submit WITHOUT attribute selector keys (simulates clearing via X)
    details = _mock_details_input("generic")
    _omit_fields(
        details,
        CONF_ICON_ATTRIBUTE,
        CONF_SUBTITLE_ATTRIBUTE,
        CONF_PROGRESS_ATTRIBUTE,
        CONF_ACCENT_COLOR_ATTRIBUTE,
    )

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=details,
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"

    # All cleared selectors should be empty strings
    data = entry.subentries[subentry_id].data
    assert data[CONF_ICON_ATTRIBUTE] == ""
    assert data[CONF_SUBTITLE_ATTRIBUTE] == ""
    assert data[CONF_PROGRESS_ATTRIBUTE] == ""
    assert data[CONF_ACCENT_COLOR_ATTRIBUTE] == ""


async def test_subentry_reconfigure_clearing_remaining_time_attr(hass: HomeAssistant) -> None:
    """Clearing remaining_time_attribute during reconfigure saves empty string."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="countdown",
                remaining_time_attribute="remaining",
            )
        ]
    )
    entry.add_to_hass(hass)

    subentry_id = next(iter(entry.subentries))
    assert entry.subentries[subentry_id].data[CONF_REMAINING_TIME_ATTR] == "remaining"

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "countdown"}),
    )
    assert result["step_id"] == "details"

    details = _mock_details_input("countdown")
    _omit_fields(details, CONF_REMAINING_TIME_ATTR)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=details,
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_REMAINING_TIME_ATTR] == ""


async def test_subentry_reconfigure_prefills_steps_editor_rows(hass: HomeAssistant) -> None:
    """Stored step keys compose back into one editor row per step on reconfigure.

    Without the compose step the four stored keys would have no form field, so the
    per-step config would silently vanish from the reconfigure dialog.
    """
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="steps",
                total_steps=3,
                step_weights=[1.0, 2.5, 1.0],
                step_colors=["green", "", "red"],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "steps"}),
    )
    assert result["step_id"] == "details"

    # steps_editor lives in the steps_options section; recurse for its default rows.
    defaults = _all_field_defaults(result["data_schema"])
    assert defaults[CONF_STEPS_EDITOR] == [
        {"weight": 1.0, "color": "green"},
        {"weight": 2.5},
        {"weight": 1.0, "color": "red"},
    ]


# --- Reconfigure of pre-0.37 stored shapes: legacy values that the strict submit-time
# parser rejects must be sanitized on rehydration so the form opens and submits. ---


async def _reconfigure_to_details(hass: HomeAssistant, entry: MockConfigEntry, subentry_id: str, template: str) -> dict:
    """Open the reconfigure flow and advance to the details form.

    Reaching the details step at all proves the form opened cleanly from the sanitized
    stored defaults (a schema built from an un-sanitizable default would have raised).
    """
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**{CONF_TEMPLATE: template})
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "details"
    return result


async def test_reconfigure_legacy_step_colors_off_allowlist_submits(hass: HomeAssistant) -> None:
    """A stored step_colors with an off-allowlist name ('gray') reconfigures and submits."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="steps",
                total_steps=2,
                step_labels={"1": "Wash", "2": "Rinse"},
                step_colors=["gray", ""],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_to_details(hass, entry, subentry_id, "steps")
    rows = _all_field_defaults(result["data_schema"])[CONF_STEPS_EDITOR]
    assert all(row.get("color") != "gray" for row in rows)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("steps", **{CONF_TOTAL_STEPS: 2, CONF_STEPS_EDITOR: rows}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert "gray" not in entry.subentries[subentry_id].data[CONF_STEP_COLORS]


async def test_reconfigure_legacy_step_rows_out_of_range_submits(hass: HomeAssistant) -> None:
    """A stored step_rows value outside 1-10 clamps on rehydration and submits."""
    entry = _mock_entry(subentries_data=[_entity_subentry_data(template="steps", total_steps=1, step_rows=[12])])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_to_details(hass, entry, subentry_id, "steps")
    rows = _all_field_defaults(result["data_schema"])[CONF_STEPS_EDITOR]
    assert rows == [{"row": 10}]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("steps", **{CONF_TOTAL_STEPS: 1, CONF_STEPS_EDITOR: rows}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_STEP_ROWS] == [10]


async def test_reconfigure_legacy_step_weights_non_positive_submits(hass: HomeAssistant) -> None:
    """A stored non-positive step_weights drops the whole weight column on rehydration."""
    entry = _mock_entry(subentries_data=[_entity_subentry_data(template="steps", total_steps=1, step_weights=[0.0])])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_to_details(hass, entry, subentry_id, "steps")
    rows = _all_field_defaults(result["data_schema"])[CONF_STEPS_EDITOR]
    assert all("weight" not in row for row in rows)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("steps", **{CONF_TOTAL_STEPS: 1, CONF_STEPS_EDITOR: rows}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_STEP_WEIGHTS] == []


async def test_reconfigure_legacy_steps_over_length_lists_submits(hass: HomeAssistant) -> None:
    """A stored step list longer than total_steps is dropped/collapsed so reconfigure submits."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="steps",
                total_steps=3,
                step_labels={"1": "A", "5": "Done"},
                step_colors=["red", "green", "blue", "red", "green"],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_to_details(hass, entry, subentry_id, "steps")
    rows = _all_field_defaults(result["data_schema"])[CONF_STEPS_EDITOR]
    # Exactly total_steps rows; the label at index 5 and the 5-element colors are dropped.
    assert len(rows) == 3
    assert all("color" not in row for row in rows)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("steps", **{CONF_TOTAL_STEPS: 3, CONF_STEPS_EDITOR: rows}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    stored = entry.subentries[subentry_id].data
    assert "5" not in stored[CONF_STEP_LABELS]
    assert stored[CONF_STEP_COLORS] == []


async def test_reconfigure_legacy_board_tile_over_cap_label_submits(hass: HomeAssistant) -> None:
    """A stored board tile with an over-cap label is truncated on rehydration and submits."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="board",
                tiles=[{CONF_LABEL: "x" * 40, CONF_ENTITY_ID: "sensor.x"}],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_to_details(hass, entry, subentry_id, "board")
    tiles = _all_field_defaults(result["data_schema"])[CONF_TILES]
    assert len(tiles[0][CONF_LABEL]) == BOARD_TILE_LABEL_MAX
    # Only the form default is truncated - storage stays untouched until the user
    # submits, so the original 40-char label is still stored raw (the truncation
    # builds fresh dicts rather than mutating the stored list in place).
    assert len(entry.subentries[subentry_id].data[CONF_TILES][0][CONF_LABEL]) == 40

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("board", **{CONF_TILES: tiles}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert len(entry.subentries[subentry_id].data[CONF_TILES][0][CONF_LABEL]) == BOARD_TILE_LABEL_MAX


async def test_reconfigure_legacy_widget_stat_row_over_cap_submits(hass: HomeAssistant) -> None:
    """A stored stat_list widget with over-cap label/unit is truncated on rehydration and submits."""
    over_label = "x" * (WIDGET_STAT_LABEL_MAX + 8)
    over_unit = "u" * (WIDGET_STAT_UNIT_MAX + 8)
    widget = make_widget_config(
        widget_template=WIDGET_TEMPLATE_STAT_LIST,
        stat_rows=[{CONF_LABEL: over_label, CONF_ENTITY_ID: "sensor.users", CONF_UNIT: over_unit}],
    )
    entry = _mock_entry(
        subentries_data=[
            ConfigSubentryData(
                data=widget,
                subentry_type=SUBENTRY_TYPE_WIDGET,
                title=widget[CONF_WIDGET_NAME],
                unique_id=widget[CONF_SLUG],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STAT_LIST},
    )
    assert result["step_id"] == "details"

    # The form default is truncated to the caps...
    rows = _all_field_defaults(result["data_schema"])[CONF_STAT_ROWS]
    assert len(rows[0][CONF_LABEL]) == WIDGET_STAT_LABEL_MAX
    assert len(rows[0][CONF_UNIT]) == WIDGET_STAT_UNIT_MAX
    # ...while storage stays untouched until the user submits (fresh dicts, no aliasing).
    stored = entry.subentries[subentry_id].data[CONF_STAT_ROWS]
    assert len(stored[0][CONF_LABEL]) == WIDGET_STAT_LABEL_MAX + 8
    assert len(stored[0][CONF_UNIT]) == WIDGET_STAT_UNIT_MAX + 8

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    stored = entry.subentries[subentry_id].data[CONF_STAT_ROWS]
    assert len(stored[0][CONF_LABEL]) == WIDGET_STAT_LABEL_MAX
    assert len(stored[0][CONF_UNIT]) == WIDGET_STAT_UNIT_MAX


async def test_reconfigure_legacy_unknown_primary_series_submits(hass: HomeAssistant) -> None:
    """A stored primary_series naming no series label is dropped on rehydration and submits."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="timeline",
                series={"temperature": "Temp"},
                primary_series="Nonexistent",
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_to_details(hass, entry, subentry_id, "timeline")
    defaults = _all_field_defaults(result["data_schema"])
    assert defaults.get(CONF_PRIMARY_SERIES, "") == ""

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("timeline", **{CONF_SERIES: defaults[CONF_SERIES], CONF_PRIMARY_SERIES: ""}),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_PRIMARY_SERIES] == ""


async def test_subentry_reconfigure_clearing_steps_attrs(hass: HomeAssistant) -> None:
    """Clearing steps attribute selectors during reconfigure saves empty strings."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="steps",
                progress_attribute="percent",
                current_step_attribute="step",
            )
        ]
    )
    entry.add_to_hass(hass)

    subentry_id = next(iter(entry.subentries))
    assert entry.subentries[subentry_id].data[CONF_PROGRESS_ATTRIBUTE] == "percent"
    assert entry.subentries[subentry_id].data[CONF_CURRENT_STEP_ATTR] == "step"

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "steps"}),
    )
    assert result["step_id"] == "details"

    details = _mock_details_input("steps")
    _omit_fields(details, CONF_PROGRESS_ATTRIBUTE, CONF_CURRENT_STEP_ATTR)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=details,
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"

    data = entry.subentries[subentry_id].data
    assert data[CONF_PROGRESS_ATTRIBUTE] == ""
    assert data[CONF_CURRENT_STEP_ATTR] == ""


async def test_subentry_rejects_dangerous_url_scheme(hass: HomeAssistant) -> None:
    """javascript: and other dangerous schemes are rejected on step 2."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    # Step 1
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "alert"}),
    )
    assert result["step_id"] == "details"

    # Step 2 with a security-blocked scheme
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("alert", **{CONF_URL: "javascript:alert(1)"}),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"tap_actions": "invalid_url"}


async def test_subentry_rejects_dangerous_secondary_url(hass: HomeAssistant) -> None:
    """Dangerous scheme on secondary URL surfaces error on the right field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    # Step 1
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "alert"}),
    )
    assert result["step_id"] == "details"

    # Step 2 with a security-blocked scheme
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("alert", **{CONF_SECONDARY_URL: "data:text/html,bad"}),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"tap_actions": "invalid_url"}


# --- _parse_thresholds ---


def test_parse_thresholds_full():
    """Parse threshold entries with value, color, and label."""
    result = _parse_thresholds("25:red:Hot, 18:blue:Cold")
    assert result == [
        {"value": 25.0, "color": "red", "label": "Hot"},
        {"value": 18.0, "color": "blue", "label": "Cold"},
    ]


def test_parse_thresholds_value_only():
    """Parse threshold with value only (no color/label)."""
    result = _parse_thresholds("20")
    assert result == [{"value": 20.0}]


def test_parse_thresholds_value_and_color():
    """Parse threshold with value and color but no label."""
    result = _parse_thresholds("25:red")
    assert result == [{"value": 25.0, "color": "red"}]


def test_parse_thresholds_empty():
    """Empty string returns empty list."""
    assert _parse_thresholds("") == []


def test_parse_thresholds_list_round_trip():
    """A row list (what the editor submits) strict-parses to itself unchanged."""
    rows = [
        {"value": 25.0, "color": "red", "label": "Hot"},
        {"value": 18.0, "color": "blue"},
        {"value": 20.0},
    ]
    parsed = _parse_thresholds(rows)
    assert parsed == rows
    assert _parse_thresholds(parsed) == rows


def test_parse_thresholds_strict_list_rejects_missing_value():
    """A row with no value bounces with invalid_threshold under strict parsing."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_thresholds([{"color": "red", "label": "Hot"}])
    assert exc.value.path == [CONF_THRESHOLDS]
    assert "invalid_threshold" in str(exc.value)


def test_parse_thresholds_strict_list_label_cap():
    """A label past THRESHOLD_LABEL_MAX bounces with invalid_threshold."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_thresholds([{"value": 25.0, "label": "x" * (THRESHOLD_LABEL_MAX + 1)}])
    assert "invalid_threshold" in str(exc.value)


def test_parse_thresholds_strict_list_rejects_bad_color():
    """An unknown color name bounces; a named colour and 8-digit hex both survive."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_thresholds([{"value": 25.0, "color": "chartreuse"}])
    assert "invalid_threshold" in str(exc.value)
    ok = [{"value": 25.0, "color": "teal"}, {"value": 18.0, "color": "#00ff0080"}]
    assert _parse_thresholds(ok) == ok


def test_parse_thresholds_strict_list_too_many():
    """More than THRESHOLDS_MAX rows bounces instead of silently truncating."""
    rows = [{"value": float(i)} for i in range(THRESHOLDS_MAX + 1)]
    with pytest.raises(vol.Invalid) as exc:
        _parse_thresholds(rows)
    assert "too_many_thresholds" in str(exc.value)


# --- timeline subentry flow ---


async def test_subentry_timeline_template(hass: HomeAssistant) -> None:
    """Timeline template subentry completes successfully."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    # Step 1
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_ENTITY_ID: "sensor.temperature", CONF_TEMPLATE: "timeline"}),
    )
    assert result["step_id"] == "details"

    # Step 2 with timeline fields
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input(
            "timeline",
            **{
                CONF_SERIES: [
                    {"attribute": "current_temperature", CONF_LABEL: "Current"},
                    {"attribute": "target_temperature", CONF_LABEL: "Target"},
                ],
                CONF_UNIT: "\u00b0C",
                CONF_SCALE: "logarithmic",
                CONF_DECIMALS: 2,
                CONF_SMOOTHING: True,
                CONF_THRESHOLDS: [{"value": 25.0, "color": "red", "label": "Hot"}],
                CONF_HISTORY_PERIOD: 6,
            },
        ),
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY

    subentries = list(entry.subentries.values())
    assert len(subentries) == 1
    subentry_data = subentries[0].data
    assert subentry_data[CONF_TEMPLATE] == "timeline"
    assert subentry_data[CONF_SERIES] == {
        "current_temperature": "Current",
        "target_temperature": "Target",
    }
    assert subentry_data[CONF_UNIT] == "\u00b0C"
    assert subentry_data[CONF_SCALE] == "logarithmic"
    assert subentry_data[CONF_DECIMALS] == 2
    assert subentry_data[CONF_SMOOTHING] is True
    assert subentry_data[CONF_THRESHOLDS] == [{"value": 25.0, "color": "red", "label": "Hot"}]
    assert subentry_data[CONF_HISTORY_PERIOD] == 6


def test_timeline_history_period_allows_multi_day() -> None:
    """The timeline history window accepts a multi-day value and enforces the cap.

    Regression guard for the old 1-day (1440-minute) ceiling: the downsample seed
    path only matters because the window can now exceed a day.
    """
    schema = _details_schema("binary_sensor.washer", "timeline", defaults={})
    base = _all_field_defaults(schema)
    schema(_nest_for_schema(schema, {**base, CONF_HISTORY_PERIOD: 10000}))  # ~7 d, must validate
    with pytest.raises(vol.Invalid):
        schema(_nest_for_schema(schema, {**base, CONF_HISTORY_PERIOD: HISTORY_PERIOD_MAX + 1}))


async def test_subentry_timeline_series_entities(hass: HomeAssistant) -> None:
    """A timeline subentry binds separate entities as series, freezing labels at save time."""
    hass.states.async_set("sensor.bedroom_pm25", "12", {"friendly_name": "Bedroom Air"})
    hass.states.async_set("sensor.office_pm25", "8")
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_ENTITY_ID: "binary_sensor.air", CONF_TEMPLATE: "timeline"}),
    )
    assert result["step_id"] == "details"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input(
            "timeline",
            **{
                CONF_SERIES_ENTITIES: [
                    {CONF_ENTITY_ID: "sensor.bedroom_pm25"},
                    {CONF_LABEL: "Office", CONF_ENTITY_ID: "sensor.office_pm25"},
                ]
            },
        ),
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY

    data = next(iter(entry.subentries.values())).data
    # Unlabeled series defaults to the entity friendly name; explicit label kept.
    assert data[CONF_SERIES_ENTITIES] == [
        {CONF_LABEL: "Bedroom Air", CONF_ENTITY_ID: "sensor.bedroom_pm25"},
        {CONF_LABEL: "Office", CONF_ENTITY_ID: "sensor.office_pm25"},
    ]


# --- _details_schema new field tests ---


def test_details_schema_common_has_sound_background_text_color() -> None:
    """Common fields sound, background_color*, and text_color* appear in all templates."""
    schema = _details_schema("binary_sensor.foo", "generic", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_SOUND in keys
    assert CONF_BACKGROUND_COLOR in keys
    assert CONF_BACKGROUND_COLOR_ATTRIBUTE in keys
    assert CONF_TEXT_COLOR in keys
    assert CONF_TEXT_COLOR_ATTRIBUTE in keys


def test_details_schema_countdown_has_warning_threshold_and_alarm() -> None:
    """Countdown template includes warning_threshold and alarm fields."""
    schema = _details_schema("binary_sensor.foo", "countdown", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_WARNING_THRESHOLD in keys
    assert CONF_ALARM in keys


def test_details_schema_steps_has_steps_editor() -> None:
    """Steps template exposes the unified per-step editor (not the four raw fields)."""
    schema = _details_schema("binary_sensor.foo", "steps", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_STEPS_EDITOR in keys
    assert not ({CONF_STEP_LABELS, CONF_STEP_ROWS, CONF_STEP_WEIGHTS, CONF_STEP_COLORS} & keys)


def test_details_schema_widget_progress_has_value_scale() -> None:
    """Only the progress widget gets the percent-vs-fraction dropdown."""
    keys = _flow_schema_keys(_widget_details_schema("sensor.foo", WIDGET_TEMPLATE_PROGRESS, defaults={}))
    assert CONF_VALUE_SCALE in keys

    keys = _flow_schema_keys(_widget_details_schema("sensor.foo", WIDGET_TEMPLATE_GAUGE, defaults={}))
    assert CONF_VALUE_SCALE not in keys


def test_details_schema_alert_has_fired_at_attribute() -> None:
    """Alert template includes fired_at_attribute field."""
    schema = _details_schema("binary_sensor.foo", "alert", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_FIRED_AT_ATTRIBUTE in keys


def test_details_schema_timeline_has_units() -> None:
    """Timeline template includes units field."""
    schema = _details_schema("sensor.temp", "timeline", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_UNITS in keys


def test_details_schema_board_has_tiles() -> None:
    """Board template includes the tiles field."""
    schema = _details_schema("binary_sensor.foo", "board", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_TILES in keys


def test_details_schema_log_has_log_level_attribute() -> None:
    """Log template includes the log_level_attribute field."""
    schema = _details_schema("binary_sensor.foo", "log", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_LOG_LEVEL_ATTRIBUTE in keys


# --- _parse_entity_input new field tests ---


def _base_user_input(**overrides) -> dict:
    """Minimal valid user_input for _parse_entity_input."""
    data = {
        CONF_ENTITY_ID: "binary_sensor.foo",
        CONF_TEMPLATE: "generic",
        CONF_SLUG: "ha-foo",
        CONF_ACTIVITY_NAME: "Foo",
        CONF_START_STATES: ["on"],
        CONF_END_STATES: ["off"],
        CONF_PRIORITY: 1,
        CONF_UPDATE_INTERVAL: 5,
    }
    data.update(overrides)
    return data


def test_parse_entity_input_units_parsed_to_dict() -> None:
    """units CSV is parsed into a dict."""
    result = _parse_entity_input(_base_user_input(**{CONF_UNITS: "Temp=°C, Humidity=%"}))
    assert result[CONF_UNITS] == {"Temp": "°C", "Humidity": "%"}


def test_parse_entity_input_alarm_stored_as_bool() -> None:
    """alarm=True is stored as True; omitted defaults to False."""
    result_true = _parse_entity_input(_base_user_input(**{CONF_ALARM: True}))
    assert result_true[CONF_ALARM] is True

    result_false = _parse_entity_input(_base_user_input())
    assert result_false[CONF_ALARM] is False


def test_parse_entity_input_warning_threshold_int_or_none() -> None:
    """warning_threshold is stored as int when provided, None when omitted."""
    result_with = _parse_entity_input(_base_user_input(**{CONF_WARNING_THRESHOLD: 30}))
    assert result_with[CONF_WARNING_THRESHOLD] == 30
    assert isinstance(result_with[CONF_WARNING_THRESHOLD], int)

    result_without = _parse_entity_input(_base_user_input())
    assert result_without[CONF_WARNING_THRESHOLD] is None


def test_parse_entity_input_dismissal_ttl_int_or_none() -> None:
    """dismissal_ttl is stored as int (incl. 0) when provided, None when omitted."""
    result = _parse_entity_input(_base_user_input(**{CONF_DISMISSAL_TTL: 60.0}))
    assert result[CONF_DISMISSAL_TTL] == 60
    assert isinstance(result[CONF_DISMISSAL_TTL], int)

    result_zero = _parse_entity_input(_base_user_input(**{CONF_DISMISSAL_TTL: 0}))
    assert result_zero[CONF_DISMISSAL_TTL] == 0

    result_none = _parse_entity_input(_base_user_input())
    assert result_none[CONF_DISMISSAL_TTL] is None


# --- Companion source entity tests ---


def test_parse_entity_input_companion_entities_persisted() -> None:
    """Companion source entity keys are persisted from user input."""
    result = _parse_entity_input(
        _base_user_input(
            **{
                CONF_REMAINING_TIME_ENTITY: "sensor.washer_time",
                CONF_PROGRESS_ENTITY: "sensor.washer_progress",
                CONF_VALUE_ENTITY: "sensor.washer_value",
                CONF_CURRENT_STEP_ENTITY: "sensor.washer_step",
                CONF_FIRED_AT_ENTITY: "sensor.washer_fired",
                CONF_SUBTITLE_ENTITY: "sensor.washer_program",
            }
        )
    )
    assert result[CONF_REMAINING_TIME_ENTITY] == "sensor.washer_time"
    assert result[CONF_PROGRESS_ENTITY] == "sensor.washer_progress"
    assert result[CONF_VALUE_ENTITY] == "sensor.washer_value"
    assert result[CONF_CURRENT_STEP_ENTITY] == "sensor.washer_step"
    assert result[CONF_FIRED_AT_ENTITY] == "sensor.washer_fired"
    assert result[CONF_SUBTITLE_ENTITY] == "sensor.washer_program"


def test_parse_entity_input_companion_entities_default_empty() -> None:
    """Companion source entity keys default to empty strings when omitted."""
    result = _parse_entity_input(_base_user_input())
    assert result[CONF_REMAINING_TIME_ENTITY] == ""
    assert result[CONF_PROGRESS_ENTITY] == ""
    assert result[CONF_VALUE_ENTITY] == ""
    assert result[CONF_CURRENT_STEP_ENTITY] == ""
    assert result[CONF_FIRED_AT_ENTITY] == ""
    assert result[CONF_SUBTITLE_ENTITY] == ""


async def test_subentry_countdown_shows_remaining_time_entity(hass: HomeAssistant) -> None:
    """The countdown details schema includes the remaining-time companion entity field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "countdown"}),
    )
    assert result["step_id"] == "details"

    schema_keys = _flow_schema_keys(result["data_schema"])
    assert CONF_REMAINING_TIME_ENTITY in schema_keys
    assert CONF_SUBTITLE_ENTITY in schema_keys  # common field, always present


async def test_subentry_gauge_shows_value_entity(hass: HomeAssistant) -> None:
    """The gauge details schema includes the value companion entity field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "gauge"}),
    )
    assert result["step_id"] == "details"

    schema_keys = _flow_schema_keys(result["data_schema"])
    assert CONF_VALUE_ENTITY in schema_keys


# ---------------------------------------------------------------------------
# Widget subentry flow tests
# ---------------------------------------------------------------------------


def _widget_step1(**overrides) -> dict:
    data = {
        CONF_ENTITY_ID: "sensor.users",
        CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE,
        CONF_SLUG: "",
    }
    data.update(overrides)
    return data


def _widget_details(**overrides) -> dict:
    data = {
        CONF_WIDGET_NAME: "Users",
        CONF_VALUE_ATTRIBUTE: "",
        CONF_UNIT: "",
        CONF_LABEL: "",
        CONF_WIDGET_TRIGGER_MODE: WIDGET_TRIGGER_EVENT,
        CONF_WIDGET_POLL_INTERVAL: DEFAULT_WIDGET_POLL_INTERVAL,
    }
    data.update(overrides)
    return data


def test_parse_widget_stat_rows_legacy_string() -> None:
    """The legacy comma string still parses into row dicts."""
    raw = "Users=sensor.users, Active=sensor.active:count:online, Idle=sensor.idle::widgets"
    parsed = _parse_widget_stat_rows(raw)
    assert parsed == [
        {"label": "Users", "entity_id": "sensor.users"},
        {"label": "Active", "entity_id": "sensor.active", "value_attribute": "count", "unit": "online"},
        {"label": "Idle", "entity_id": "sensor.idle", "unit": "widgets"},
    ]


def test_parse_widget_stat_rows_list_round_trip() -> None:
    """A row list (what the editor submits) strict-parses to itself unchanged."""
    rows = [
        {"label": "Users", "entity_id": "sensor.users"},
        {"label": "Active", "entity_id": "sensor.active", "value_attribute": "count", "unit": "online"},
    ]
    parsed = _parse_widget_stat_rows(rows)
    assert parsed == rows
    assert _parse_widget_stat_rows(parsed) == rows


def test_parse_widget_input_invalid_gauge_range_raises() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_GAUGE})
    details = _widget_details(**{CONF_MIN_VALUE: 100.0, CONF_MAX_VALUE: 50.0})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(details, step1)
    assert exc.value.path == [CONF_MIN_VALUE]


def test_parse_widget_input_stat_list_requires_rows() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STAT_LIST})
    details = _widget_details(**{CONF_STAT_ROWS: ""})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(details, step1)
    assert exc.value.path == [CONF_STAT_ROWS]


def test_parse_widget_input_auto_generates_slug() -> None:
    step1 = _widget_step1(**{CONF_ENTITY_ID: "sensor.registered_users", CONF_SLUG: ""})
    details = _widget_details()
    result = _parse_widget_input(details, step1)
    assert result[CONF_SLUG] == "ha-sensor-registered_users"


def test_parse_widget_input_clamps_poll_interval() -> None:
    step1 = _widget_step1()
    # Below the min — should clamp up to WIDGET_POLL_INTERVAL_MIN (10).
    details = _widget_details(**{CONF_WIDGET_POLL_INTERVAL: 5})
    result = _parse_widget_input(details, step1)
    assert result[CONF_WIDGET_POLL_INTERVAL] == 10


def test_parse_widget_input_full_value_template() -> None:
    """Parser invocation: step1 + step2 → persisted subentry dict."""
    step1 = _widget_step1()
    details = _widget_details()
    result = _parse_widget_input(details, step1)
    assert result[CONF_SLUG] == "ha-sensor-users"
    assert result[CONF_WIDGET_TEMPLATE] == WIDGET_TEMPLATE_VALUE
    assert result[CONF_WIDGET_TRIGGER_MODE] == WIDGET_TRIGGER_EVENT
    assert result[CONF_WIDGET_POLL_INTERVAL] == DEFAULT_WIDGET_POLL_INTERVAL


def test_parse_widget_input_poll_mode_persists_interval() -> None:
    step1 = _widget_step1()
    details = _widget_details(**{CONF_WIDGET_TRIGGER_MODE: WIDGET_TRIGGER_POLL, CONF_WIDGET_POLL_INTERVAL: 45})
    result = _parse_widget_input(details, step1)
    assert result[CONF_WIDGET_TRIGGER_MODE] == WIDGET_TRIGGER_POLL
    assert result[CONF_WIDGET_POLL_INTERVAL] == 45


def test_parse_widget_input_unknown_trigger_falls_back_to_event() -> None:
    step1 = _widget_step1()
    details = _widget_details(**{CONF_WIDGET_TRIGGER_MODE: "garbage"})
    result = _parse_widget_input(details, step1)
    assert result[CONF_WIDGET_TRIGGER_MODE] == WIDGET_TRIGGER_EVENT


def test_parse_widget_input_value_scale_persisted() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_PROGRESS})
    details = _widget_details(**{CONF_VALUE_SCALE: VALUE_SCALE_PERCENT})
    result = _parse_widget_input(details, step1)
    assert result[CONF_VALUE_SCALE] == VALUE_SCALE_PERCENT


def test_parse_widget_input_value_scale_defaults_to_auto() -> None:
    """Absent (every pre-existing widget) or garbage both land on auto."""
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_PROGRESS})
    assert _parse_widget_input(_widget_details(), step1)[CONF_VALUE_SCALE] == DEFAULT_VALUE_SCALE

    details = _widget_details(**{CONF_VALUE_SCALE: "garbage"})
    assert _parse_widget_input(details, step1)[CONF_VALUE_SCALE] == DEFAULT_VALUE_SCALE


# --- Tap action parsing & validation ---


def test_parse_entity_input_tap_action_url_persisted() -> None:
    """tap_action_url + foreground roundtrip through the entity parser."""
    result = _parse_entity_input(
        _base_user_input(
            **{
                CONF_TAP_ACTION_URL: "homeassistant://navigate/lovelace/0",
                CONF_TAP_ACTION_FOREGROUND: True,
            }
        )
    )
    assert result[CONF_TAP_ACTION_URL] == "homeassistant://navigate/lovelace/0"
    assert result[CONF_TAP_ACTION_FOREGROUND] is True


def test_parse_entity_input_url_title_and_foreground_persisted() -> None:
    """url_title and url_foreground roundtrip through the entity parser (steps/alert)."""
    result = _parse_entity_input(
        _base_user_input(
            **{
                CONF_TEMPLATE: "steps",
                CONF_URL: "https://ha.local/lovelace/laundry",
                CONF_URL_TITLE: "Open",
                CONF_URL_FOREGROUND: False,
                CONF_SECONDARY_URL: "https://ha.local/api/services/script/run",
                CONF_SECONDARY_URL_TITLE: "Run",
                CONF_SECONDARY_URL_FOREGROUND: False,
            }
        )
    )
    assert result[CONF_URL] == "https://ha.local/lovelace/laundry"
    assert result[CONF_URL_TITLE] == "Open"
    assert result[CONF_URL_FOREGROUND] is False
    assert result[CONF_SECONDARY_URL_TITLE] == "Run"
    assert result[CONF_SECONDARY_URL_FOREGROUND] is False


def test_parse_entity_input_silent_requires_http() -> None:
    """foreground=False with a custom-scheme URL is rejected as silent_requires_http."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_entity_input(
            _base_user_input(
                **{
                    CONF_TAP_ACTION_URL: "homeassistant://navigate/lovelace/0",
                    CONF_TAP_ACTION_FOREGROUND: False,
                }
            )
        )
    assert exc.value.path == [CONF_TAP_ACTION_URL]
    # Voluptuous stringifies the error code into args[0]
    assert "silent_requires_http" in str(exc.value)


def test_parse_entity_input_blocks_dangerous_scheme() -> None:
    """javascript: in any URL field is rejected as invalid_url."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_entity_input(_base_user_input(**{CONF_TAP_ACTION_URL: "javascript:alert(1)"}))
    assert exc.value.path == [CONF_TAP_ACTION_URL]


def test_parse_widget_input_tap_action_url_persisted() -> None:
    """tap_action_url + foreground roundtrip through the widget parser."""
    step1 = _widget_step1()
    details = _widget_details(
        **{
            CONF_TAP_ACTION_URL: "homeassistant://navigate/lovelace/0",
            CONF_TAP_ACTION_FOREGROUND: True,
        }
    )
    result = _parse_widget_input(details, step1)
    assert result[CONF_TAP_ACTION_URL] == "homeassistant://navigate/lovelace/0"
    assert result[CONF_TAP_ACTION_FOREGROUND] is True


def test_parse_widget_input_silent_requires_http() -> None:
    """Widget tap_action with foreground=False + custom scheme is rejected."""
    step1 = _widget_step1()
    details = _widget_details(
        **{
            CONF_TAP_ACTION_URL: "homeassistant://navigate/lovelace/0",
            CONF_TAP_ACTION_FOREGROUND: False,
        }
    )
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(details, step1)
    assert exc.value.path == [CONF_TAP_ACTION_URL]
    assert "silent_requires_http" in str(exc.value)


def test_parse_widget_input_button_urls_persisted() -> None:
    """Both button slots roundtrip through the widget parser, on any template."""
    step1 = _widget_step1()
    details = _widget_details(
        **{
            CONF_URL: "https://example.com/primary",
            CONF_URL_FOREGROUND: True,
            CONF_URL_TITLE: "Open",
            CONF_SECONDARY_URL: "homeassistant://navigate/lovelace/0",
            CONF_SECONDARY_URL_FOREGROUND: True,
            CONF_SECONDARY_URL_TITLE: "Dashboard",
        }
    )
    result = _parse_widget_input(details, step1)
    assert result[CONF_URL] == "https://example.com/primary"
    assert result[CONF_URL_TITLE] == "Open"
    assert result[CONF_SECONDARY_URL] == "homeassistant://navigate/lovelace/0"
    assert result[CONF_SECONDARY_URL_TITLE] == "Dashboard"


def test_parse_widget_input_reports_every_bad_button_url_at_once() -> None:
    """The three URL fields are validated as one batch, so the form lights up all of them."""
    step1 = _widget_step1()
    details = _widget_details(
        **{
            CONF_URL: "homeassistant://navigate/lovelace/0",
            CONF_URL_FOREGROUND: False,
            CONF_SECONDARY_URL: "homeassistant://navigate/lovelace/1",
            CONF_SECONDARY_URL_FOREGROUND: False,
        }
    )
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(details, step1)
    assert set(exc.value.path) == {CONF_URL, CONF_SECONDARY_URL}
    assert "silent_requires_http" in str(exc.value)


def test_parse_widget_input_silent_scheme_error_beats_invalid_url() -> None:
    """Two different codes in one batch: the more specific one is reported first."""
    step1 = _widget_step1()
    details = _widget_details(
        **{
            CONF_URL: "homeassistant://navigate/lovelace/0",
            CONF_URL_FOREGROUND: False,
            CONF_SECONDARY_URL: "javascript:alert(1)",
            CONF_SECONDARY_URL_FOREGROUND: True,
        }
    )
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(details, step1)
    assert "silent_requires_http" in str(exc.value)
    assert set(exc.value.path) == {CONF_URL}


def test_parse_widget_input_empty_tap_action_defaults() -> None:
    """Empty tap_action_url is stored as '' (no validation triggered)."""
    step1 = _widget_step1()
    details = _widget_details()
    result = _parse_widget_input(details, step1)
    assert result[CONF_TAP_ACTION_URL] == ""
    # Default foreground is True.
    assert result[CONF_TAP_ACTION_FOREGROUND] is True


# --- Board tiles parsing ---


def test_parse_board_tiles_basic() -> None:
    """Parse 'label=entity[:attr[:unit]]' tiles into dicts."""
    parsed = _parse_board_tiles("CPU=sensor.cpu:temperature:%, Door=binary_sensor.door")
    assert parsed == [
        {
            CONF_LABEL: "CPU",
            CONF_ENTITY_ID: "sensor.cpu",
            CONF_VALUE_ATTRIBUTE: "temperature",
            CONF_UNIT: "%",
        },
        {CONF_LABEL: "Door", CONF_ENTITY_ID: "binary_sensor.door"},
    ]


def test_parse_board_tiles_icon_with_colon() -> None:
    """An MDI icon (containing a colon) survives the maxsplit-3 parse intact."""
    parsed = _parse_board_tiles("CPU=sensor.cpu:::mdi:cpu-64")
    assert len(parsed) == 1
    assert parsed[0][CONF_ICON] == "mdi:cpu-64"


def test_parse_board_tiles_empty() -> None:
    """Empty string and non-string inputs return an empty list."""
    assert _parse_board_tiles("") == []
    assert _parse_board_tiles(None) == []


def test_parse_board_tiles_list_round_trip() -> None:
    """A tile list (what the editor submits) strict-parses to itself unchanged."""
    tiles = [
        {
            "label": "CPU",
            "entity_id": "sensor.cpu",
            "value_attribute": "temperature",
            "unit": "%",
            "icon": "mdi:cpu-64",
        },
        {"label": "Door", "entity_id": "binary_sensor.door", "color": "red", "url_action": "https://ha.local"},
    ]
    parsed = _parse_board_tiles(tiles)
    assert parsed == tiles
    assert _parse_board_tiles(parsed) == tiles


def test_parse_board_tiles_strict_list_rejects_incomplete_row() -> None:
    """A row missing its entity_id bounces with invalid_tile under strict parsing."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_board_tiles([{"label": "CPU"}])
    assert exc.value.path == [CONF_TILES]
    assert "invalid_tile" in str(exc.value)


def test_parse_board_tiles_strict_list_length_caps() -> None:
    """Per-row length caps (label/unit/icon) bounce with invalid_tile."""
    for bad in (
        {"label": "x" * (BOARD_TILE_LABEL_MAX + 1), "entity_id": "sensor.c"},
        {"label": "CPU", "entity_id": "sensor.c", "unit": "x" * (BOARD_TILE_UNIT_MAX + 1)},
        {"label": "CPU", "entity_id": "sensor.c", "icon": "x" * (BOARD_TILE_ICON_MAX + 1)},
    ):
        with pytest.raises(vol.Invalid) as exc:
            _parse_board_tiles([bad])
        assert "invalid_tile" in str(exc.value), bad


def test_parse_board_tiles_strict_list_rejects_bad_color_and_url() -> None:
    """An unknown color name or a schemeless URL bounces under strict parsing."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_board_tiles([{"label": "C", "entity_id": "sensor.c", "color": "chartreuse"}])
    assert "invalid_tile" in str(exc.value)
    with pytest.raises(vol.Invalid) as exc:
        _parse_board_tiles([{"label": "C", "entity_id": "sensor.c", "url_action": "not a url"}])
    assert "invalid_url" in str(exc.value)


def test_parse_board_tiles_strict_list_accepts_named_and_hex_color() -> None:
    """A named color and an 8-digit hex both survive strict parsing."""
    tiles = [
        {"label": "A", "entity_id": "sensor.a", "color": "teal"},
        {"label": "B", "entity_id": "sensor.b", "color": "#00ff0080"},
    ]
    assert _parse_board_tiles(tiles) == tiles


def test_parse_widget_stat_rows_strict_list_length_caps() -> None:
    """Per-row label/unit caps bounce with invalid_stat_row."""
    for bad in (
        {"label": "x" * (WIDGET_STAT_LABEL_MAX + 1), "entity_id": "sensor.u"},
        {"label": "U", "entity_id": "sensor.u", "unit": "x" * (WIDGET_STAT_UNIT_MAX + 1)},
    ):
        with pytest.raises(vol.Invalid) as exc:
            _parse_widget_stat_rows([bad])
        assert "invalid_stat_row" in str(exc.value), bad


# --- _parse_log_columns ---


def test_parse_log_columns_attribute() -> None:
    """A bare word (no dot, no colon) is a tracked-entity attribute column."""
    assert _parse_log_columns("brightness") == [{"attribute": "brightness"}]


def test_parse_log_columns_entity_state() -> None:
    """A source with a dot (no colon) is another entity's state column."""
    assert _parse_log_columns("binary_sensor.door") == [{CONF_ENTITY_ID: "binary_sensor.door"}]


def test_parse_log_columns_entity_attribute() -> None:
    """An 'entity:attribute' source is another entity's attribute column."""
    assert _parse_log_columns("sensor.temp:temperature") == [
        {CONF_ENTITY_ID: "sensor.temp", "attribute": "temperature"}
    ]


def test_parse_log_columns_label_and_unit() -> None:
    """'Label=source|unit' splits off both the label and the unit suffix."""
    assert _parse_log_columns("Temp=sensor.temp:temperature|°C") == [
        {CONF_LABEL: "Temp", CONF_ENTITY_ID: "sensor.temp", "attribute": "temperature", CONF_UNIT: "°C"}
    ]


def test_parse_log_columns_attribute_with_unit() -> None:
    """A bare attribute can carry a unit suffix: 'color_temp_kelvin|K'."""
    assert _parse_log_columns("color_temp_kelvin|K") == [{"attribute": "color_temp_kelvin", CONF_UNIT: "K"}]


def test_parse_log_columns_empty() -> None:
    """Empty string and non-string inputs return an empty list."""
    assert _parse_log_columns("") == []
    assert _parse_log_columns(None) == []


def test_parse_log_columns_list_round_trip() -> None:
    """A row list (what the editor submits) strict-parses to itself across source kinds."""
    rows = [
        {"attribute": "brightness"},
        {"attribute": "color_temp_kelvin", CONF_UNIT: "K"},
        {CONF_ENTITY_ID: "binary_sensor.door"},
        {CONF_ENTITY_ID: "sensor.temp", "attribute": "temperature"},
        {CONF_LABEL: "Door", CONF_ENTITY_ID: "binary_sensor.door"},
    ]
    parsed = _parse_log_columns(rows)
    assert parsed == rows
    assert _parse_log_columns(parsed) == rows


def test_parse_log_columns_strict_list_source_semantics() -> None:
    """The three source modes survive strict parsing with their keys intact."""
    # tracked-entity attribute: attribute only, no entity_id.
    assert _parse_log_columns([{"attribute": "brightness"}]) == [{"attribute": "brightness"}]
    # companion state: entity_id only, no attribute.
    assert _parse_log_columns([{CONF_ENTITY_ID: "binary_sensor.door"}]) == [{CONF_ENTITY_ID: "binary_sensor.door"}]
    # companion attribute: both.
    assert _parse_log_columns([{CONF_ENTITY_ID: "sensor.t", "attribute": "temperature"}]) == [
        {CONF_ENTITY_ID: "sensor.t", "attribute": "temperature"}
    ]


def test_parse_log_columns_strict_list_rejects_sourceless_row() -> None:
    """A row with neither entity nor attribute bounces with invalid_log_column."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_log_columns([{CONF_LABEL: "Bright"}])
    assert exc.value.path == [CONF_LOG_COLUMNS]
    assert "invalid_log_column" in str(exc.value)


def test_parse_log_columns_strict_list_label_cap() -> None:
    """A label past LOG_COLUMN_LABEL_MAX bounces with invalid_log_column."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_log_columns([{CONF_LABEL: "x" * (LOG_COLUMN_LABEL_MAX + 1), "attribute": "brightness"}])
    assert "invalid_log_column" in str(exc.value)


def test_parse_log_columns_strict_list_too_many() -> None:
    """More than LOG_MAX_COLUMNS rows bounces instead of silently truncating."""
    rows = [{"attribute": f"a{i}"} for i in range(LOG_MAX_COLUMNS + 1)]
    with pytest.raises(vol.Invalid) as exc:
        _parse_log_columns(rows)
    assert "too_many_log_columns" in str(exc.value)


def test_parse_entity_input_log_emits_columns() -> None:
    """A log template parses CONF_LOG_COLUMNS into a list of column dicts."""
    result = _parse_entity_input(
        _base_user_input(**{CONF_TEMPLATE: "log", CONF_LOG_COLUMNS: "brightness, sensor.temp:temperature"})
    )
    assert result[CONF_LOG_COLUMNS] == [
        {"attribute": "brightness"},
        {CONF_ENTITY_ID: "sensor.temp", "attribute": "temperature"},
    ]


# --- _parse_series_entities / labels ---


def test_parse_series_entities_state_and_attribute() -> None:
    """State source and 'entity:attribute' source parse into series dicts."""
    parsed = _parse_series_entities("Bedroom=sensor.bedroom_pm25, climate.hvac:current_temperature")
    assert parsed == [
        {CONF_LABEL: "Bedroom", CONF_ENTITY_ID: "sensor.bedroom_pm25"},
        {CONF_ENTITY_ID: "climate.hvac", "attribute": "current_temperature"},
    ]


def test_parse_series_entities_empty() -> None:
    """Empty string and non-string inputs return an empty list."""
    assert _parse_series_entities("") == []
    assert _parse_series_entities(None) == []


def test_parse_series_entities_list_round_trip() -> None:
    """A resolved series list (what reconfigure feeds back) strict-parses to itself."""
    rows = [
        {CONF_LABEL: "Bedroom", CONF_ENTITY_ID: "sensor.bedroom"},
        {CONF_LABEL: "Set", CONF_ENTITY_ID: "climate.hvac", "attribute": "temperature"},
    ]
    parsed = _parse_series_entities(rows)
    assert parsed == rows
    assert _parse_series_entities(parsed) == rows


def test_parse_series_entities_strict_list_rejects_missing_entity() -> None:
    """A row without an entity bounces with invalid_series_entity under strict parsing."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_series_entities([{CONF_LABEL: "Air"}])
    assert exc.value.path == [CONF_SERIES_ENTITIES]
    assert "invalid_series_entity" in str(exc.value)


def test_parse_series_entities_strict_list_label_cap() -> None:
    """A label past TIMELINE_SERIES_LABEL_MAX bounces with invalid_series_entity."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_series_entities([{CONF_LABEL: "x" * (TIMELINE_SERIES_LABEL_MAX + 1), CONF_ENTITY_ID: "sensor.a"}])
    assert "invalid_series_entity" in str(exc.value)


def test_resolve_series_labels_defaults_to_friendly_name() -> None:
    """An unlabeled series defaults to the source entity's friendly name."""

    class _Hass:
        class states:
            @staticmethod
            def get(entity_id):
                return make_mock_state("12", {"friendly_name": "Bedroom Air"}, entity_id)

    resolved = _resolve_series_entity_labels([{CONF_ENTITY_ID: "sensor.bedroom_pm25"}], _Hass())
    assert resolved == [{CONF_LABEL: "Bedroom Air", CONF_ENTITY_ID: "sensor.bedroom_pm25"}]


def test_resolve_series_labels_attribute_suffix_and_dedupe() -> None:
    """Two attributes of one entity default to distinct labels (attr suffix + dedupe)."""

    class _Hass:
        class states:
            @staticmethod
            def get(entity_id):
                return make_mock_state("heat", {"friendly_name": "HVAC"}, entity_id)

    resolved = _resolve_series_entity_labels(
        [
            {CONF_ENTITY_ID: "climate.hvac", "attribute": "current_temperature"},
            {CONF_ENTITY_ID: "climate.hvac", "attribute": "target_temperature"},
        ],
        _Hass(),
    )
    labels = [s[CONF_LABEL] for s in resolved]
    assert labels == ["HVAC current_temperature", "HVAC target_temperature"]


def test_resolve_series_labels_duplicate_gets_numeric_suffix() -> None:
    """Two identical explicit labels are de-duplicated with a numeric suffix."""
    resolved = _resolve_series_entity_labels(
        [
            {CONF_LABEL: "Air", CONF_ENTITY_ID: "sensor.a"},
            {CONF_LABEL: "Air", CONF_ENTITY_ID: "sensor.b"},
        ],
        None,
    )
    assert [s[CONF_LABEL] for s in resolved] == ["Air", "Air 2"]


def test_resolve_series_labels_truncated_to_cap() -> None:
    """A long label is truncated to TIMELINE_SERIES_LABEL_MAX."""
    resolved = _resolve_series_entity_labels([{CONF_LABEL: "X" * 60, CONF_ENTITY_ID: "sensor.a"}], None)
    assert len(resolved[0][CONF_LABEL]) == TIMELINE_SERIES_LABEL_MAX


def test_parse_entity_input_series_entities_persisted() -> None:
    """A timeline parses CONF_SERIES_ENTITIES into a resolved list (labels frozen)."""
    result = _parse_entity_input(
        _base_user_input(**{CONF_TEMPLATE: "timeline", CONF_SERIES_ENTITIES: "Bedroom=sensor.bedroom_pm25"})
    )
    assert result[CONF_SERIES_ENTITIES] == [{CONF_LABEL: "Bedroom", CONF_ENTITY_ID: "sensor.bedroom_pm25"}]


def test_parse_entity_input_too_many_series() -> None:
    """The attribute map plus series entities may not exceed TIMELINE_MAX_SERIES."""
    series = ", ".join(f"a{i}=L{i}" for i in range(6))
    entities = ", ".join(f"L{i}=sensor.s{i}" for i in range(6))
    with pytest.raises(vol.Invalid) as exc:
        _parse_entity_input(
            _base_user_input(**{CONF_TEMPLATE: "timeline", CONF_SERIES: series, CONF_SERIES_ENTITIES: entities})
        )
    assert exc.value.path == [CONF_SERIES_ENTITIES]
    assert "too_many_series" in str(exc.value)


def test_parse_entity_input_too_many_series_row_list() -> None:
    """The combined cap also counts row-editor series entities (no per-list truncation)."""
    series = ", ".join(f"a{i}=L{i}" for i in range(6))
    entities = [{CONF_LABEL: f"L{i}", CONF_ENTITY_ID: f"sensor.s{i}"} for i in range(6)]
    with pytest.raises(vol.Invalid) as exc:
        _parse_entity_input(
            _base_user_input(**{CONF_TEMPLATE: "timeline", CONF_SERIES: series, CONF_SERIES_ENTITIES: entities})
        )
    assert exc.value.path == [CONF_SERIES_ENTITIES]
    assert "too_many_series" in str(exc.value)


def test_details_schema_timeline_has_series_entities() -> None:
    """Timeline template includes the series_entities field."""
    schema = _details_schema("sensor.temp", "timeline", defaults={})
    keys = _flow_schema_keys(schema)
    assert CONF_SERIES_ENTITIES in keys


# --- _parse_entity_input board/log fields ---


def test_parse_entity_input_board_emits_tiles() -> None:
    """A board template parses CONF_TILES into a list of tile dicts."""
    result = _parse_entity_input(_base_user_input(**{CONF_TEMPLATE: "board", CONF_TILES: "CPU=sensor.cpu"}))
    assert result[CONF_TILES] == [{CONF_LABEL: "CPU", CONF_ENTITY_ID: "sensor.cpu"}]


def test_parse_entity_input_board_requires_tiles() -> None:
    """A board template with no tiles raises tiles_required on the tiles field."""
    with pytest.raises(vol.Invalid) as exc:
        _parse_entity_input(_base_user_input(**{CONF_TEMPLATE: "board"}))
    assert exc.value.path == [CONF_TILES]
    assert "tiles_required" in str(exc.value)


def test_parse_entity_input_log_emits_level_attribute() -> None:
    """A log template persists the log_level_attribute field."""
    result = _parse_entity_input(_base_user_input(**{CONF_TEMPLATE: "log", CONF_LOG_LEVEL_ATTRIBUTE: "severity"}))
    assert result[CONF_LOG_LEVEL_ATTRIBUTE] == "severity"


# --- details step: input preserved on validation error ---


def _suggested_values(result) -> dict:
    """Map schema field name -> suggested_value from a re-shown form, recursing into sections."""
    out: dict = {}

    def walk(schema: vol.Schema) -> None:
        for key, value in schema.schema.items():
            if isinstance(value, section):
                walk(value.schema)
            elif isinstance(key, vol.Marker):
                out[key.schema] = (key.description or {}).get("suggested_value")

    walk(result["data_schema"])
    return out


async def test_details_error_preserves_user_input(hass: HomeAssistant) -> None:
    """A validation error re-shows the details form pre-filled with the submission."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "gauge"}),
    )
    assert result["step_id"] == "details"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input(
            "gauge",
            **{
                CONF_MIN_VALUE: 100.0,
                CONF_MAX_VALUE: 50.0,
                CONF_ACTIVITY_NAME: "My Gauge Activity",
            },
        ),
    )
    assert result["type"] is FlowResultType.FORM
    assert CONF_MIN_VALUE in result["errors"]

    suggested = _suggested_values(result)
    assert suggested[CONF_ACTIVITY_NAME] == "My Gauge Activity"
    assert suggested[CONF_MIN_VALUE] == 100.0
    assert suggested[CONF_MAX_VALUE] == 50.0


async def test_widget_details_error_preserves_user_input(hass: HomeAssistant) -> None:
    """The widget details form also re-fills the submission on validation error."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set("sensor.users", "42")

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={
            CONF_ENTITY_ID: "sensor.users",
            CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STAT_LIST,
            CONF_SLUG: "ha-stats",
        },
    )
    assert result["step_id"] == "details"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_nest_widget(WIDGET_TEMPLATE_STAT_LIST, {CONF_STAT_ROWS: [], CONF_WIDGET_NAME: "My Stat Board"}),
    )
    assert result["type"] is FlowResultType.FORM
    assert CONF_STAT_ROWS in result["errors"]

    suggested = _suggested_values(result)
    assert suggested[CONF_WIDGET_NAME] == "My Stat Board"


# --- severity_label length cap ---


async def test_severity_label_over_cap_rejected(hass: HomeAssistant) -> None:
    """A severity_label longer than the server cap fails schema validation inline."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "alert"}),
    )
    assert result["step_id"] == "details"

    with pytest.raises(InvalidData):
        await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input=_mock_details_input("alert", **{CONF_SEVERITY_LABEL: "x" * (MAX_SEVERITY_LABEL_LEN + 1)}),
        )

    # A label at the cap goes through and is stored intact.
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("alert", **{CONF_SEVERITY_LABEL: "y" * MAX_SEVERITY_LABEL_LEN}),
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_SEVERITY_LABEL] == "y" * MAX_SEVERITY_LABEL_LEN


async def test_compact_label_over_cap_rejected(hass: HomeAssistant) -> None:
    """The island label is capped at the server's 4 characters, inline like severity_label."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "generic"}),
    )
    assert result["step_id"] == "details"

    with pytest.raises(InvalidData):
        await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input=_mock_details_input("generic", **{CONF_COMPACT_LABEL: "x" * (MAX_COMPACT_LABEL_LEN + 1)}),
        )

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("generic", **{CONF_COMPACT_LABEL: "WASH"}),
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_COMPACT_LABEL] == "WASH"


async def test_compact_label_is_stripped(hass: HomeAssistant) -> None:
    """Whitespace around the island label is dropped before the cap is checked."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_COMPACT_LABEL: " WA "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentries = list(entry.subentries.values())
    assert subentries[0].data[CONF_COMPACT_LABEL] == "WA"

    # a label at the cap with a stray trailing space is trimmed, not rejected
    result = await _add_entity_subentry(
        hass, entry, core_overrides={CONF_ENTITY_ID: "sensor.other"}, details_overrides={CONF_COMPACT_LABEL: "ABCD "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_compact_trailing_label_over_cap_rejected(hass: HomeAssistant) -> None:
    """The trailing ear label has the same 4-character cap as the leading one."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "steps"}),
    )
    assert result["step_id"] == "details"

    with pytest.raises(InvalidData):
        await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input=_mock_details_input(
                "steps", **{CONF_COMPACT_TRAILING_LABEL: "x" * (MAX_COMPACT_TRAILING_LABEL_LEN + 1)}
            ),
        )

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input(
            "steps", **{CONF_COMPACT_TRAILING_LABEL: "TKOF", CONF_COMPACT_TRAILING_ICON: "mdi:airplane-takeoff"}
        ),
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data[CONF_COMPACT_TRAILING_LABEL] == "TKOF"
    assert data[CONF_COMPACT_TRAILING_ICON] == "mdi:airplane-takeoff"


async def test_compact_trailing_label_is_stripped(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_COMPACT_TRAILING_LABEL: " GA "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data[CONF_COMPACT_TRAILING_LABEL] == "GA"
    # an icon the user never picked is stored empty, so the mapper ships "" and the ear keeps its default
    assert data[CONF_COMPACT_TRAILING_ICON] == ""

    result = await _add_entity_subentry(
        hass,
        entry,
        core_overrides={CONF_ENTITY_ID: "sensor.other"},
        details_overrides={CONF_COMPACT_TRAILING_LABEL: "TKOF "},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    other = next(sub.data for sub in entry.subentries.values() if sub.data[CONF_ENTITY_ID] == "sensor.other")
    assert other[CONF_COMPACT_TRAILING_LABEL] == "TKOF"


async def test_reconfigure_clearing_island_labels_saves_empty(hass: HomeAssistant) -> None:
    """A label cleared in the reconfigure form is stored and shipped as "", not re-filled.

    The frontend drops a cleared optional string from the submission, like an emptied
    attribute selector, so a vol.Optional default would bring the saved label back.
    """
    entry = _mock_entry(subentries_data=[_entity_subentry_data(compact_label="A359", compact_trailing_label="TKOF")])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))
    assert entry.subentries[subentry_id].data[CONF_COMPACT_LABEL] == "A359"
    assert entry.subentries[subentry_id].data[CONF_COMPACT_TRAILING_LABEL] == "TKOF"

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=_mock_core_input())
    assert result["step_id"] == "details"

    details = _mock_details_input("generic")
    _omit_fields(details, CONF_COMPACT_LABEL, CONF_COMPACT_TRAILING_LABEL)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=details)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"

    data = entry.subentries[subentry_id].data
    assert data[CONF_COMPACT_LABEL] == ""
    assert data[CONF_COMPACT_TRAILING_LABEL] == ""
    content = map_content(make_mock_state("on", {"friendly_name": "Washer"}), dict(data))
    assert content["compact_label"] == ""
    assert content["compact_trailing_label"] == ""


async def test_reconfigure_config_saved_before_the_trailing_fields(hass: HomeAssistant) -> None:
    """A subentry from an older release has neither trailing key; it reconfigures and stores "" for both."""
    old = _entity_subentry_data()
    del old["data"][CONF_COMPACT_TRAILING_LABEL]
    del old["data"][CONF_COMPACT_TRAILING_ICON]
    entry = _mock_entry(subentries_data=[old])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=_mock_core_input())
    assert result["step_id"] == "details"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_details_input("generic")
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"

    data = entry.subentries[subentry_id].data
    assert data[CONF_COMPACT_TRAILING_LABEL] == ""
    assert data[CONF_COMPACT_TRAILING_ICON] == ""


# --- NumberSelector fields stored as int ---


async def test_number_fields_stored_as_int(hass: HomeAssistant) -> None:
    """NumberSelector floats are coerced back to int in the stored config."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 5.0,
            CONF_PRIORITY: 3.0,
            CONF_UPDATE_INTERVAL: 10.0,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    for key, expected in ((CONF_TOTAL_STEPS, 5), (CONF_PRIORITY, 3), (CONF_UPDATE_INTERVAL, 10)):
        assert data[key] == expected
        assert isinstance(data[key], int), key


async def test_decimals_stored_as_int(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_DECIMALS: 2.0, CONF_VALUE_ATTRIBUTE: "temperature"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data[CONF_DECIMALS] == 2
    assert isinstance(data[CONF_DECIMALS], int)


# --- Phase 1: strict DSL validation surfaces config-time form errors ---
#
# Each of these drives the real subentry flow: a schema-valid but semantically
# broken submission is bounced back as a FORM with errors[field] == code, the
# same path the HA UI renders. The bad values are all strings/floats the field
# schema accepts, so they reach _parse_*_input rather than tripping voluptuous.


async def _add_widget_subentry(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    template: str,
    details: dict,
    step1_extra: dict | None = None,
) -> dict:
    """Run both steps of the widget subentry add flow, returning the final result."""
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    step1 = {CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: template}
    if step1_extra:
        step1.update(step1_extra)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=step1)
    assert result["step_id"] == "details"
    return await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_nest_widget(template, details)
    )


async def test_flow_step_length_mismatch(hass: HomeAssistant) -> None:
    """An editor row count != total_steps bounces on the steps editor."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={CONF_TOTAL_STEPS: 3, CONF_STEPS_EDITOR: [{"weight": 1}, {"weight": 2}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"steps_options": "step_length_mismatch"}


async def test_flow_invalid_step_weights_non_positive(hass: HomeAssistant) -> None:
    """A zero or negative step weight bounces (weights are relative sizes)."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 3,
            CONF_STEPS_EDITOR: [{"weight": 1}, {"weight": 0}, {"weight": 2}],
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"steps_options": "invalid_step_weights"}


async def test_flow_invalid_step_colors(hass: HomeAssistant) -> None:
    """An unknown color name bounces; a blank slot would have been fine."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 3,
            CONF_STEPS_EDITOR: [{"color": "red"}, {"color": "chartreuse"}, {"color": "blue"}],
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"steps_options": "invalid_step_colors"}


async def test_flow_step_label_too_long_bounces(hass: HomeAssistant) -> None:
    """A step label over the server's 32-rune cap bounces instead of 400ing every push."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 2,
            CONF_STEPS_EDITOR: [{CONF_LABEL: "x" * 33}, {CONF_LABEL: "ok"}],
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"steps_options": "invalid_step_labels"}

    # Exactly at the cap is accepted.
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 2,
            CONF_STEPS_EDITOR: [{CONF_LABEL: "x" * 32}, {CONF_LABEL: "ok"}],
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_flow_out_of_range_step_row_bounces_translated(hass: HomeAssistant) -> None:
    """A step row height outside 1-10 raises the translated invalid_step_rows, not a raw error.

    The row number box carries no schema min/max, so an out-of-range value reaches the
    parse layer (translated, field-scoped) instead of tripping a raw voluptuous message.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 2,
            CONF_STEPS_EDITOR: [{"row": 12}, {"row": 3}],
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"steps_options": "invalid_step_rows"}


async def test_flow_timeline_series_map_label_truncated(hass: HomeAssistant) -> None:
    """A timeline series-map label over the 32-rune cap is truncated (not rejected).

    The label becomes a value-map key on the wire, which the server caps; truncating at
    config time (plus the defensive clamp in content_mapper) keeps the push from 400ing,
    and unlike the series-entity path a legacy long label must not dead-end the save.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)
    long_label = "z" * (TIMELINE_SERIES_LABEL_MAX + 8)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_SERIES: [{"attribute": "temperature", CONF_LABEL: long_label}]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    stored = next(iter(entry.subentries.values())).data[CONF_SERIES]
    assert stored == {"temperature": "z" * TIMELINE_SERIES_LABEL_MAX}


async def test_flow_invalid_tile(hass: HomeAssistant) -> None:
    """A row missing its entity bounces on the tiles field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="board",
        details_overrides={CONF_TILES: [{CONF_LABEL: "CPU"}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TILES: "invalid_tile"}


async def test_flow_tile_empty_entity_string_bounces_cleanly(hass: HomeAssistant) -> None:
    """A row with an empty entity string (partial row) yields our invalid_tile.

    The entity_id sub-field is a text selector on purpose: an {"entity": {}}
    selector would reject the empty string with a raw untranslated message inside
    the schema, before our parse layer runs. Text keeps the controlled error.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="board",
        details_overrides={CONF_TILES: [{CONF_LABEL: "CPU", CONF_ENTITY_ID: ""}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TILES: "invalid_tile"}


async def test_flow_too_many_tiles(hass: HomeAssistant) -> None:
    """More than BOARD_MAX_TILES tiles bounces instead of silently truncating."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    tiles = [{CONF_LABEL: f"T{i}", CONF_ENTITY_ID: f"sensor.s{i}"} for i in range(BOARD_MAX_TILES + 1)]
    result = await _add_entity_subentry(
        hass,
        entry,
        template="board",
        details_overrides={CONF_TILES: tiles},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TILES: "too_many_tiles"}


async def test_flow_tile_label_over_cap(hass: HomeAssistant) -> None:
    """A tile label past the server cap bounces (the old whole-blob length is gone)."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="board",
        details_overrides={CONF_TILES: [{CONF_LABEL: "x" * (BOARD_TILE_LABEL_MAX + 1), CONF_ENTITY_ID: "sensor.c"}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TILES: "invalid_tile"}


async def test_flow_tile_url_action_over_cap(hass: HomeAssistant) -> None:
    """A tile url_action past MAX_URL_LEN bounces instead of 400ing the whole board push."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    long_url = "https://example.com/deep?token=" + "a" * (MAX_URL_LEN + 1)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="board",
        details_overrides={CONF_TILES: [{CONF_LABEL: "Kitchen", CONF_ENTITY_ID: "sensor.k", "url_action": long_url}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TILES: "invalid_tile"}


async def test_flow_board_tiles_persist_color_and_url(hass: HomeAssistant) -> None:
    """A board created through the row editor stores per-tile color and url_action."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="board",
        details_overrides={
            CONF_TILES: [
                {
                    CONF_LABEL: "CPU",
                    CONF_ENTITY_ID: "sensor.cpu",
                    "color": "red",
                    "url_action": "https://ha.local/cpu",
                }
            ]
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    stored = next(iter(entry.subentries.values())).data
    assert stored[CONF_TILES] == [
        {
            CONF_LABEL: "CPU",
            CONF_ENTITY_ID: "sensor.cpu",
            "color": "red",
            "url_action": "https://ha.local/cpu",
        }
    ]


async def test_flow_invalid_series_entity(hass: HomeAssistant) -> None:
    """A series row with no entity bounces on the series_entities field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_SERIES_ENTITIES: [{CONF_LABEL: "Air"}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_SERIES_ENTITIES: "invalid_series_entity"}


async def test_flow_series_entity_empty_entity_string_bounces_cleanly(hass: HomeAssistant) -> None:
    """A row with an empty entity string yields our invalid_series_entity.

    The entity_id sub-field is a text selector so the empty string reaches the parse
    layer instead of a raw untranslated schema-side rejection.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_SERIES_ENTITIES: [{CONF_LABEL: "Air", CONF_ENTITY_ID: ""}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_SERIES_ENTITIES: "invalid_series_entity"}


async def test_flow_invalid_log_column(hass: HomeAssistant) -> None:
    """A column row with neither entity nor attribute bounces."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="log",
        details_overrides={CONF_LOG_COLUMNS: [{CONF_LABEL: "Empty"}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_LOG_COLUMNS: "invalid_log_column"}


async def test_flow_log_columns_source_modes_persist(hass: HomeAssistant) -> None:
    """The three log-column source modes create the subentry with keys intact."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    columns = [
        {"attribute": "brightness"},
        {CONF_ENTITY_ID: "binary_sensor.door"},
        {CONF_LABEL: "Temp", CONF_ENTITY_ID: "sensor.t", "attribute": "temperature", CONF_UNIT: "C"},
    ]
    result = await _add_entity_subentry(
        hass,
        entry,
        template="log",
        details_overrides={CONF_LOG_COLUMNS: columns},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    stored = next(iter(entry.subentries.values())).data
    assert stored[CONF_LOG_COLUMNS] == columns


async def test_flow_too_many_log_columns(hass: HomeAssistant) -> None:
    """More than LOG_MAX_COLUMNS columns bounces."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    columns = [{CONF_ENTITY_ID: f"sensor.s{i}"} for i in range(LOG_MAX_COLUMNS + 1)]
    result = await _add_entity_subentry(
        hass,
        entry,
        template="log",
        details_overrides={CONF_LOG_COLUMNS: columns},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_LOG_COLUMNS: "too_many_log_columns"}


async def test_flow_invalid_threshold(hass: HomeAssistant) -> None:
    """A threshold row with no value bounces on the thresholds field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_THRESHOLDS: [{"color": "red", "label": "Hot"}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"timeline_options": "invalid_threshold"}


async def test_flow_threshold_label_over_cap(hass: HomeAssistant) -> None:
    """A threshold label past the server cap bounces (per-row length enforced)."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_THRESHOLDS: [{"value": 25.0, "label": "x" * (THRESHOLD_LABEL_MAX + 1)}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"timeline_options": "invalid_threshold"}


async def test_flow_too_many_thresholds(hass: HomeAssistant) -> None:
    """More than THRESHOLDS_MAX thresholds bounces instead of silently truncating."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    rows = [{"value": float(i)} for i in range(THRESHOLDS_MAX + 1)]
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_THRESHOLDS: rows},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"timeline_options": "too_many_thresholds"}


async def test_flow_thresholds_persist_through_row_editor(hass: HomeAssistant) -> None:
    """A timeline created through the threshold row editor stores value/color/label."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_THRESHOLDS: [{"value": 25.0, "color": "red", "label": "Hot"}, {"value": 18.0}]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    stored = next(iter(entry.subentries.values())).data
    assert stored[CONF_THRESHOLDS] == [{"value": 25.0, "color": "red", "label": "Hot"}, {"value": 18.0}]


async def test_gauge_stores_its_target_and_threshold_rows(hass: HomeAssistant) -> None:
    """A gauge's form has the target source and the threshold rows, top-level, and stores both."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    rows = [{"value": 80.0, "color": "orange"}, {"value": 90.0, "color": "red", "label": "Hot"}]
    result = await _add_entity_subentry(
        hass,
        entry,
        template="gauge",
        details_overrides={CONF_TARGET_ENTITY: "input_number.set_point", CONF_THRESHOLDS: rows},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    stored = next(iter(entry.subentries.values())).data
    assert stored[CONF_TARGET_ENTITY] == "input_number.set_point"
    assert stored[CONF_TARGET_ATTRIBUTE] == ""
    assert stored[CONF_THRESHOLDS] == rows


@pytest.mark.parametrize("count", [GAUGE_THRESHOLDS_MAX + 1, THRESHOLDS_MAX + 1])
async def test_gauge_takes_at_most_four_thresholds(hass: HomeAssistant, count: int) -> None:
    """Past 4 rows a gauge bounces with its own message, also past the timeline's 5."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    rows = [{"value": float(i)} for i in range(count)]
    result = await _add_entity_subentry(hass, entry, template="gauge", details_overrides={CONF_THRESHOLDS: rows})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_THRESHOLDS: "too_many_gauge_thresholds"}
    # The timeline keeps its own cap of 5.
    assert len(_parse_thresholds(rows[:THRESHOLDS_MAX])) == THRESHOLDS_MAX


async def test_thermostat_suggests_a_gauge_aimed_at_its_set_point(hass: HomeAssistant) -> None:
    """climate suggests gauge, and the new gauge reads the current temperature with the set point as target."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    hass.states.async_set(
        "climate.hallway", "heat", {"current_temperature": 19.5, "temperature": 21, "min_temp": 7, "max_temp": 35}
    )
    assert _suggest_template(hass, "water_heater.boiler") == "gauge"
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "climate.hallway", CONF_TEMPLATE: "generic"}
    )
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "climate.hallway", CONF_TEMPLATE: "gauge"}
    )
    assert result["step_id"] == "details"
    suggested = _suggested_values(result)
    assert suggested[CONF_VALUE_ATTRIBUTE] == "current_temperature"
    assert suggested[CONF_TARGET_ATTRIBUTE] == "temperature"
    assert suggested[CONF_UNIT] == hass.config.units.temperature_unit
    # The state is the mode, so it runs in any mode but off.
    keys = (CONF_MIN_VALUE, CONF_MAX_VALUE, CONF_START_STATES, CONF_END_STATES)
    defaults = {k.schema: k.default() for k in result["data_schema"].schema if k in keys}
    assert defaults == {CONF_MIN_VALUE: 7, CONF_MAX_VALUE: 35, CONF_START_STATES: ["*"], CONF_END_STATES: ["off"]}


async def test_thermostat_gauge_defaults_only_for_a_thermostat_gauge(hass: HomeAssistant) -> None:
    """Another template or domain gets no prefill; a thermostat without a usable range keeps 0-100."""
    hass.states.async_set("water_heater.boiler", "eco", {"min_temp": 60, "max_temp": 40})
    assert _thermostat_gauge_defaults(hass, "climate.hallway", "generic") == {}
    assert _thermostat_gauge_defaults(hass, "sensor.temperature", "gauge") == {}
    defaults = _thermostat_gauge_defaults(hass, "water_heater.boiler", "gauge")
    assert CONF_MIN_VALUE not in defaults
    assert defaults[CONF_TARGET_ATTRIBUTE] == "temperature"


async def test_flow_invalid_number_nan_gauge(hass: HomeAssistant) -> None:
    """A nan min_value bounces as invalid_number (it never trips the min >= max check)."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="gauge",
        details_overrides={CONF_MIN_VALUE: float("nan"), CONF_MAX_VALUE: 100.0},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_MIN_VALUE: "invalid_number"}


async def test_flow_unknown_primary_series(hass: HomeAssistant) -> None:
    """A primary_series naming no configured series label bounces.

    With neither series nor series_entities set, the only valid label is the
    entity's own default single-series label (its friendly name, or the
    entity_id when the entity has no state yet); "Nope" is not it.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_PRIMARY_SERIES: "Nope"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"timeline_options": "unknown_primary_series"}


async def test_flow_primary_series_matching_configured_label_passes(hass: HomeAssistant) -> None:
    """A primary_series that matches a configured series-entity label is accepted."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={
            CONF_SERIES_ENTITIES: [{CONF_LABEL: "Air", CONF_ENTITY_ID: "sensor.air_quality"}],
            CONF_PRIMARY_SERIES: "Air",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data[CONF_PRIMARY_SERIES] == "Air"


async def test_flow_primary_series_matching_default_entity_label_passes(hass: HomeAssistant) -> None:
    """With no series configured, primary_series may name the entity's own default label.

    _get_timeline_values labels the single fallback series with the tracked
    entity's friendly name, or the entity_id when it has no state. The washer
    entity has no state here, so its default label is the entity_id.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="timeline",
        details_overrides={CONF_PRIMARY_SERIES: "binary_sensor.washer"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_flow_primary_series_default_label_is_capped_like_the_mapper(hass: HomeAssistant) -> None:
    """The mapper caps the default series label, so primary_series must name the capped one."""
    name = "Basement laundry room washer power draw kW"
    assert len(name) == 42
    hass.states.async_set("binary_sensor.washer", "off", {"friendly_name": name})
    capped = name[:TIMELINE_SERIES_LABEL_MAX]

    assert _timeline_series_labels({}, [], "binary_sensor.washer", hass) == {capped}

    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass, entry, template="timeline", details_overrides={CONF_PRIMARY_SERIES: capped}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PRIMARY_SERIES] == capped


async def test_flow_invalid_stat_row(hass: HomeAssistant) -> None:
    """A row missing its entity bounces on the stat_rows field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass,
        entry,
        template=WIDGET_TEMPLATE_STAT_LIST,
        details={CONF_STAT_ROWS: [{CONF_LABEL: "Users"}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STAT_ROWS: "invalid_stat_row"}


async def test_flow_stat_row_empty_entity_string_bounces_cleanly(hass: HomeAssistant) -> None:
    """A stat row with an empty entity string yields our invalid_stat_row.

    Same reason as the board-tile case: entity_id is a text sub-field so the
    empty string reaches the parse layer instead of a raw schema-side rejection.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass,
        entry,
        template=WIDGET_TEMPLATE_STAT_LIST,
        details={CONF_STAT_ROWS: [{CONF_LABEL: "Users", CONF_ENTITY_ID: ""}]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STAT_ROWS: "invalid_stat_row"}


async def test_flow_too_many_stat_rows(hass: HomeAssistant) -> None:
    """More than WIDGET_MAX_STAT_ROWS rows bounces instead of silently truncating."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    rows = [{CONF_LABEL: f"L{i}", CONF_ENTITY_ID: f"sensor.s{i}"} for i in range(WIDGET_MAX_STAT_ROWS + 1)]
    result = await _add_widget_subentry(
        hass,
        entry,
        template=WIDGET_TEMPLATE_STAT_LIST,
        details={CONF_STAT_ROWS: rows},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STAT_ROWS: "too_many_stat_rows"}


async def test_flow_stat_row_unit_over_cap(hass: HomeAssistant) -> None:
    """A stat-row unit past the server cap bounces (per-row length now enforced)."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass,
        entry,
        template=WIDGET_TEMPLATE_STAT_LIST,
        details={
            CONF_STAT_ROWS: [{CONF_LABEL: "U", CONF_ENTITY_ID: "sensor.u", CONF_UNIT: "x" * (WIDGET_STAT_UNIT_MAX + 1)}]
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STAT_ROWS: "invalid_stat_row"}


async def test_flow_valid_step_lists_pass(hass: HomeAssistant) -> None:
    """A full editor (one row per step) decomposes into the four stored step keys."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 3,
            CONF_STEPS_EDITOR: [
                {CONF_LABEL: "Build", "row": 1, "weight": 1, "color": "red"},
                {CONF_LABEL: "Test", "row": 2, "weight": 2.5},
                {CONF_LABEL: "Deploy", "row": 3, "weight": 1, "color": "#00ff00"},
            ],
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data[CONF_STEP_LABELS] == {"1": "Build", "2": "Test", "3": "Deploy"}
    assert data[CONF_STEP_ROWS] == [1, 2, 3]
    assert data[CONF_STEP_WEIGHTS] == [1.0, 2.5, 1.0]
    assert data[CONF_STEP_COLORS] == ["red", "", "#00ff00"]


async def test_flow_error_preserves_submitted_dsl(hass: HomeAssistant) -> None:
    """A bounced steps editor re-renders the form pre-filled with the typed rows."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    rows = [{"weight": 1}, {"weight": 0}, {"weight": 2}]
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 3,
            CONF_STEPS_EDITOR: rows,
            CONF_ACTIVITY_NAME: "My Steps",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"steps_options": "invalid_step_weights"}
    suggested = _suggested_values(result)
    assert suggested[CONF_STEPS_EDITOR] == rows
    assert suggested[CONF_ACTIVITY_NAME] == "My Steps"


# --- Phase 6: unified steps editor + k/v map row editors + primary_series dropdown ---


def test_decompose_steps_rows_full() -> None:
    """A row per step decomposes into 1-based labels and positional row/weight/color lists."""
    rows = [
        {CONF_LABEL: "Build", "row": 1, "weight": 1, "color": "red"},
        {CONF_LABEL: "Test", "row": 2, "weight": 2.5, "color": ""},
        {CONF_LABEL: "Deploy", "row": 3, "weight": 1, "color": "#00ff00"},
    ]
    out = _decompose_steps_rows(rows, 3)
    assert out[CONF_STEP_LABELS] == {"1": "Build", "2": "Test", "3": "Deploy"}
    assert out[CONF_STEP_ROWS] == [1, 2, 3]
    assert out[CONF_STEP_WEIGHTS] == [1.0, 2.5, 1.0]
    assert out[CONF_STEP_COLORS] == ["red", "", "#00ff00"]


def test_decompose_steps_rows_blank_colors_stay_positional() -> None:
    """A blank color holds its slot so later colors don't shift onto the wrong step."""
    rows = [{"color": "red"}, {"color": ""}, {"color": "blue"}]
    out = _decompose_steps_rows(rows, 3)
    assert out[CONF_STEP_COLORS] == ["red", "", "blue"]
    # No labels/rows/weights were set, so those stay empty.
    assert out[CONF_STEP_LABELS] == {}
    assert out[CONF_STEP_ROWS] == []
    assert out[CONF_STEP_WEIGHTS] == []


def test_decompose_steps_rows_row_and_weight_are_all_or_none() -> None:
    """A partial row/weight column is dropped whole (the server needs total_steps entries)."""
    rows = [{"row": 1, "weight": 1}, {"weight": 2}, {"row": 3, "weight": 1}]
    out = _decompose_steps_rows(rows, 3)
    assert out[CONF_STEP_ROWS] == []  # middle row has no height
    assert out[CONF_STEP_WEIGHTS] == [1.0, 2.0, 1.0]  # every row has a weight


def test_decompose_steps_rows_empty_never_mismatches() -> None:
    """Zero rows is always valid, even when total_steps is set."""
    assert _decompose_steps_rows([], 5) == {
        CONF_STEP_LABELS: {},
        CONF_STEP_ROWS: [],
        CONF_STEP_WEIGHTS: [],
        CONF_STEP_COLORS: [],
    }


def test_decompose_steps_rows_length_mismatch_strict() -> None:
    """A non-zero row count != total_steps raises step_length_mismatch on the editor field."""
    with pytest.raises(vol.Invalid) as exc:
        _decompose_steps_rows([{"weight": 1}, {"weight": 2}], 3)
    assert exc.value.path == [CONF_STEPS_EDITOR]
    assert "step_length_mismatch" in str(exc.value)


def test_steps_rows_compose_decompose_round_trip() -> None:
    """compose(stored) then decompose(rows) returns the original four stored keys."""
    stored = {
        CONF_TOTAL_STEPS: 3,
        CONF_STEP_LABELS: {"1": "Build", "3": "Deploy"},
        CONF_STEP_ROWS: [1, 2, 3],
        CONF_STEP_WEIGHTS: [1.0, 2.5, 1.0],
        CONF_STEP_COLORS: ["red", "", "blue"],
    }
    rows = _compose_steps_rows(stored)
    assert rows == [
        {CONF_LABEL: "Build", "row": 1, "weight": 1.0, "color": "red"},
        {"row": 2, "weight": 2.5},
        {CONF_LABEL: "Deploy", "row": 3, "weight": 1.0, "color": "blue"},
    ]
    back = _decompose_steps_rows(rows, 3)
    assert back[CONF_STEP_LABELS] == stored[CONF_STEP_LABELS]
    assert back[CONF_STEP_ROWS] == stored[CONF_STEP_ROWS]
    assert back[CONF_STEP_WEIGHTS] == stored[CONF_STEP_WEIGHTS]
    assert back[CONF_STEP_COLORS] == stored[CONF_STEP_COLORS]


def test_compose_steps_rows_empty_when_no_step_config() -> None:
    """A steps config with no per-step data composes to an empty editor."""
    assert _compose_steps_rows({CONF_TOTAL_STEPS: 3}) == []


def test_kv_rows_to_map_and_back() -> None:
    """Row list <-> dict adapters round-trip and skip half-filled rows."""
    rows = [{"state": "on", CONF_LABEL: "Running"}, {"state": "off", CONF_LABEL: "Idle"}]
    assert _kv_rows_to_map(rows, "state", CONF_LABEL) == {"on": "Running", "off": "Idle"}
    assert _map_to_kv_rows({"on": "Running", "off": "Idle"}, "state", CONF_LABEL) == rows
    # A row missing either side is skipped.
    assert _kv_rows_to_map([{"state": "on"}, {CONF_LABEL: "x"}], "state", CONF_LABEL) == {}


def test_kv_rows_to_map_accepts_legacy_string() -> None:
    """The legacy 'k=v, k2=v2' string still decomposes (stored-string edge cases)."""
    assert _kv_rows_to_map("on=Running, off=Idle", "state", CONF_LABEL) == {"on": "Running", "off": "Idle"}
    assert _kv_rows_to_map({"on": "Running"}, "state", CONF_LABEL) == {"on": "Running"}


def test_primary_series_options_from_series_and_entities() -> None:
    """The dropdown lists series-map labels plus resolved series-entity labels, de-duped."""
    config = {
        CONF_SERIES: [{"attribute": "temp", CONF_LABEL: "Indoor"}, {"attribute": "hum", CONF_LABEL: "Humidity"}],
        CONF_SERIES_ENTITIES: [{CONF_LABEL: "Outdoor", CONF_ENTITY_ID: "sensor.out"}, {CONF_LABEL: "Indoor"}],
    }
    assert _primary_series_options(config) == ["Indoor", "Humidity", "Outdoor"]


def test_primary_series_options_from_stored_dict() -> None:
    """A stored CONF_SERIES dict (not yet row-adapted) also yields its label values."""
    assert _primary_series_options({CONF_SERIES: {"temp": "Indoor"}}) == ["Indoor"]


def test_primary_series_options_empty_on_add() -> None:
    """A fresh add has no configured series, so the dropdown starts empty (custom_value)."""
    assert _primary_series_options({}) == []


def _primary_series_selector(schema: vol.Schema):
    """Find the primary_series SelectSelector inside the timeline_options section."""
    for value in schema.schema.values():
        if isinstance(value, section):
            for ik, iv in value.schema.schema.items():
                name = ik.schema if isinstance(ik, vol.Marker) else ik
                if name == CONF_PRIMARY_SERIES:
                    return iv
    raise AssertionError("primary_series selector not found")


async def test_reconfigure_primary_series_dropdown_lists_stored_labels(hass: HomeAssistant) -> None:
    """On reconfigure the primary_series dropdown offers the stored series labels."""
    entry = _mock_entry(
        subentries_data=[
            _entity_subentry_data(
                template="timeline",
                series={"current_temperature": "Indoor"},
                series_entities=[{CONF_LABEL: "Outdoor", CONF_ENTITY_ID: "sensor.out"}],
                primary_series="Indoor",
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_ENTITY_ID: "sensor.temp", CONF_TEMPLATE: "timeline"}),
    )
    assert result["step_id"] == "details"
    selector = _primary_series_selector(result["data_schema"])
    assert list(selector.config["options"]) == ["Indoor", "Outdoor"]
    assert selector.config["custom_value"] is True


# --- a malformed legacy string bounces like a malformed row ---


@pytest.mark.parametrize(
    ("parse", "raw", "code"),
    [
        (_parse_thresholds, "abc", "invalid_threshold"),
        (_parse_thresholds, ", ".join(str(i) for i in range(THRESHOLDS_MAX + 1)), "too_many_thresholds"),
        (_parse_board_tiles, "nope", "invalid_tile"),
        (_parse_board_tiles, ", ".join(f"R{i}=sensor.s{i}" for i in range(BOARD_MAX_TILES + 1)), "too_many_tiles"),
        (_parse_series_entities, "brightness", "invalid_series_entity"),
        (_parse_log_columns, "Label=", "invalid_log_column"),
        (_parse_log_columns, ", ".join(f"attr{i}" for i in range(LOG_MAX_COLUMNS + 1)), "too_many_log_columns"),
        (_parse_widget_stat_rows, "nope", "invalid_stat_row"),
        (
            _parse_widget_stat_rows,
            ", ".join(f"R{i}=sensor.s{i}" for i in range(WIDGET_MAX_STAT_ROWS + 1)),
            "too_many_stat_rows",
        ),
    ],
)
def test_row_parsers_raise_on_a_malformed_legacy_string(parse, raw: str, code: str) -> None:
    with pytest.raises(vol.Invalid) as exc:
        parse(raw)
    assert code in str(exc.value)


# --- reconfigure round-trip: stored valid DSL re-serializes and re-parses strict cleanly ---
#
# Opening reconfigure re-serializes the stored lists to CSV strings and pressing
# Save resubmits them through the same strict parse the add flow uses. Data the
# strict parsers accept must survive that round trip untouched, so no field a user
# never edited can trip one of the new errors.


def _reconfigure_details_defaults(result: dict) -> dict:
    """Every rehydrated default from a reconfigure details form, in nested shape.

    Submitting this unchanged is what opening reconfigure and pressing Save
    without editing does: structured fields (tiles, stat_rows, series_entities,
    thresholds, log_columns) come back as their stored lists via the row editors,
    the remaining key=value fields come back as serialized strings, and each
    section's defaults come back nested under its key (the shape HA submits).

    Composed from the same helpers the flat/nest tests use: pull every suggested value
    and baked-in default flat (the frontend prefills both), then reshape it into the
    schema's section layout (every section key present, empty when it has no field).
    """
    schema = result["data_schema"]
    suggested = {key: value for key, value in _suggested_values(result).items() if value is not None}
    return _nest_for_schema(schema, {**suggested, **_all_field_defaults(schema)})


@pytest.mark.parametrize(
    ("template", "stored"),
    [
        (
            "steps",
            {
                CONF_TOTAL_STEPS: 3,
                CONF_STEP_ROWS: [1, 2, 3],
                CONF_STEP_WEIGHTS: [1.0, 2.5, 1.0],
                CONF_STEP_COLORS: ["red", "", "#00ff00"],
            },
        ),
        ("board", {CONF_TILES: [{CONF_LABEL: "CPU", CONF_ENTITY_ID: "sensor.cpu"}]}),
        (
            "timeline",
            {
                CONF_SERIES_ENTITIES: [{CONF_LABEL: "Air", CONF_ENTITY_ID: "sensor.air"}],
                CONF_PRIMARY_SERIES: "Air",
                CONF_THRESHOLDS: [{"value": 25.0, "color": "red", "label": "Hot"}],
            },
        ),
        ("log", {CONF_LOG_COLUMNS: [{CONF_LABEL: "Bright", "attribute": "brightness"}]}),
    ],
)
async def test_reconfigure_round_trip_preserves_valid_dsl(hass: HomeAssistant, template: str, stored: dict) -> None:
    """Reconfiguring a valid subentry and saving it unchanged must not trip strict errors."""
    entry = _mock_entry(subentries_data=[_entity_subentry_data(template=template, **stored)])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**{CONF_TEMPLATE: template})
    )
    assert result["step_id"] == "details"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"


# --- Section flattening ---


def test_flatten_section_input_unwraps_known_sections() -> None:
    """A per-section submission is lifted back to a flat field dict for storage."""
    nested = {
        CONF_START_STATES: ["on"],
        "colors": {CONF_ACCENT_COLOR: [255, 0, 0], CONF_BACKGROUND_COLOR: [0, 0, 0]},
        "advanced": {CONF_ENDED_TTL: 60},
    }
    flat = _flatten_section_input(nested, ENTITY_SECTIONS)
    assert flat == {
        CONF_START_STATES: ["on"],
        CONF_ACCENT_COLOR: [255, 0, 0],
        CONF_BACKGROUND_COLOR: [0, 0, 0],
        CONF_ENDED_TTL: 60,
    }
    assert "colors" not in flat
    assert "advanced" not in flat


def test_flatten_section_input_is_idempotent_on_flat_input() -> None:
    """Already-flat input passes through unchanged, and flattening twice is a no-op."""
    flat = {CONF_START_STATES: ["on"], CONF_ACCENT_COLOR: [1, 2, 3]}
    assert _flatten_section_input(flat, ENTITY_SECTIONS) == flat
    once = _flatten_section_input({"colors": {CONF_ACCENT_COLOR: [1, 2, 3]}}, ENTITY_SECTIONS)
    assert _flatten_section_input(once, ENTITY_SECTIONS) == once


def test_flatten_section_input_leaves_non_section_dict_values_alone() -> None:
    """A dict-valued field that is not a section key (state_labels) is not unwrapped."""
    nested = {CONF_STATE_LABELS: {"on": "Running"}, "colors": {CONF_ACCENT_COLOR: [1, 2, 3]}}
    flat = _flatten_section_input(nested, ENTITY_SECTIONS)
    assert flat[CONF_STATE_LABELS] == {"on": "Running"}
    assert flat[CONF_ACCENT_COLOR] == [1, 2, 3]


def test_flatten_section_input_works_for_widget_sections() -> None:
    """The widget section keys unwrap the same way."""
    nested = {CONF_WIDGET_NAME: "Board", "refresh": {CONF_WIDGET_POLL_INTERVAL: 30}}
    flat = _flatten_section_input(nested, WIDGET_SECTIONS)
    assert flat == {CONF_WIDGET_NAME: "Board", CONF_WIDGET_POLL_INTERVAL: 30}


def _section_collapsed(schema: vol.Schema) -> dict[str, bool]:
    """Map each section key in a form schema to its collapsed flag."""
    out: dict[str, bool] = {}
    for key, value in schema.schema.items():
        if isinstance(value, section):
            name = key.schema if isinstance(key, vol.Marker) else key
            out[name] = bool(value.options.get("collapsed"))
    return out


async def test_details_error_expands_only_the_offending_section(hass: HomeAssistant) -> None:
    """A validation error inside a collapsed section re-renders that section open, others shut."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    # steps_editor lives in the steps_options section; a non-positive weight raises there.
    result = await _add_entity_subentry(
        hass,
        entry,
        template="steps",
        details_overrides={
            CONF_TOTAL_STEPS: 3,
            CONF_STEPS_EDITOR: [{"weight": 1}, {"weight": 0}, {"weight": 2}],
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"steps_options": "invalid_step_weights"}

    collapsed = _section_collapsed(result["data_schema"])
    assert "steps_options" in collapsed
    assert collapsed["steps_options"] is False, "section holding the error should render open"
    assert collapsed["colors"] is True, "unrelated section stays collapsed"


async def test_details_no_error_leaves_every_section_collapsed(hass: HomeAssistant) -> None:
    """With no error the initial details form ships every section collapsed."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**{CONF_TEMPLATE: "steps"}),
    )
    assert result["step_id"] == "details"
    collapsed = _section_collapsed(result["data_schema"])
    assert collapsed, "steps form should have sections"
    assert all(collapsed.values()), f"a section opened without an error: {collapsed}"


async def test_sectioned_submission_stores_flat_and_reconfigure_prefills(hass: HomeAssistant) -> None:
    """Nested section input persists flat, and reconfigure prefills every sectioned field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        template="generic",
        details_overrides={
            CONF_ICON: "mdi:washing-machine",
            CONF_ENDED_TTL: 120,
            CONF_UPDATE_INTERVAL: 45,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY

    stored = next(iter(entry.subentries.values())).data
    # Storage is flat: no section wrapper keys, real field keys present.
    assert not (set(stored) & set(ENTITY_SECTIONS)), "section keys leaked into storage"
    assert stored[CONF_ICON] == "mdi:washing-machine"
    assert stored[CONF_ENDED_TTL] == 120
    assert stored[CONF_UPDATE_INTERVAL] == 45

    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**{CONF_TEMPLATE: "generic"})
    )
    assert result["step_id"] == "details"

    # Sectioned fields come back prefilled (the optional ones via suggested_value, the rest via default).
    suggested = _suggested_values(result)
    assert suggested.get(CONF_ICON) == "mdi:washing-machine"
    assert suggested.get(CONF_ENDED_TTL) == 120
    defaults = _all_field_defaults(result["data_schema"])
    assert defaults[CONF_UPDATE_INTERVAL] == 45


# Per template: optional fields as {field: (set value, value once cleared)}. A cleared
# field gets what a never-set one gets: empty text, no TTL, the derived slug and name.
_CLEARED_ENTITY_FIELDS: dict[str, dict] = {
    "alert": {
        CONF_TAP_ACTION_URL: ("https://example.com/tap", ""),
        CONF_URL: ("https://example.com/a", ""),
        CONF_URL_TITLE: ("Open", ""),
        CONF_SECONDARY_URL: ("https://example.com/b", ""),
        CONF_SECONDARY_URL_TITLE: ("More", ""),
        CONF_SEVERITY_LABEL: ("Leak", ""),
        CONF_ENDED_TTL: (120, None),
        CONF_STALE_TTL: (600, None),
        CONF_DISMISSAL_TTL: (60, None),
        CONF_SLUG: ("my-washer", "ha-binary_sensor-washer"),
        CONF_ACTIVITY_NAME: ("My Washer", "binary_sensor.washer"),
    },
    "countdown": {CONF_COMPLETION_MESSAGE: ("Done!", "")},
    "gauge": {CONF_UNIT: ("%", "")},
    "generic": {CONF_IMAGE_URL: (IMAGE_URL, ""), CONF_IMAGE_THUMBHASH: (IMAGE_THUMBHASH, "")},
    "timeline": {CONF_UNIT: ("W", ""), CONF_PRIMARY_SERIES: ("Washer", "")},
}


@pytest.mark.parametrize("template", list(_CLEARED_ENTITY_FIELDS))
async def test_reconfigure_stores_an_emptied_optional_field_as_cleared(hass: HomeAssistant, template: str) -> None:
    """HA leaves a cleared field out of the submit; the stored value must not come back."""
    hass.states.async_set("binary_sensor.washer", "off", {"friendly_name": "Washer"})
    fields = _CLEARED_ENTITY_FIELDS[template]
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass, entry, template=template, details_overrides={key: value for key, (value, _) in fields.items()}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**{CONF_TEMPLATE: template})
    )
    details = _reconfigure_details_defaults(result)
    _omit_fields(details, *fields)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=details)

    assert result["reason"] == "reconfigure_successful"
    data = entry.subentries[subentry_id].data
    assert {key: data[key] for key in fields} == {key: cleared for key, (_, cleared) in fields.items()}


@pytest.mark.parametrize("template", list(_CLEARED_ENTITY_FIELDS))
async def test_add_form_submitted_as_offered_creates_with_the_optional_fields_unset(
    hass: HomeAssistant, template: str
) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY), context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**{CONF_TEMPLATE: template})
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    fields = _CLEARED_ENTITY_FIELDS[template]
    assert {key: result["data"][key] for key in fields} == {key: cleared for key, (_, cleared) in fields.items()}


async def _submit_cleared_with_a_bad_url(hass: HomeAssistant, result: dict) -> dict:
    """Clear the tap URL and break the second button's URL in one submit, then submit the re-shown form fixed."""
    details = _reconfigure_details_defaults(result)
    _omit_fields(details, CONF_TAP_ACTION_URL)
    details["tap_actions"][CONF_SECONDARY_URL] = "javascript:x"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=details)
    assert result["errors"] == {"tap_actions": "invalid_url"}
    assert _suggested_values(result)[CONF_TAP_ACTION_URL] is None

    fixed = _reconfigure_details_defaults(result)
    _omit_fields(fixed, CONF_SECONDARY_URL)
    return await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=fixed)


async def test_error_reshow_keeps_a_cleared_field_cleared(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.washer", "off")
    entry = _mock_entry()
    entry.add_to_hass(hass)
    await _add_entity_subentry(
        hass, entry, template="alert", details_overrides={CONF_TAP_ACTION_URL: "https://example.com/tap"}
    )
    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**{CONF_TEMPLATE: "alert"})
    )

    result = await _submit_cleared_with_a_bad_url(hass, result)

    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_TAP_ACTION_URL] == ""


async def test_widget_error_reshow_keeps_a_cleared_field_cleared(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    await _add_widget_subentry(hass, entry, WIDGET_TEMPLATE_VALUE, {CONF_TAP_ACTION_URL: "https://example.com/tap"})
    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE}
    )

    result = await _submit_cleared_with_a_bad_url(hass, result)

    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_TAP_ACTION_URL] == ""


_CLEARED_WIDGET_FIELDS: dict[str, dict] = {
    WIDGET_TEMPLATE_VALUE: {
        CONF_WIDGET_NAME: ("Online", ""),
        CONF_UNIT: ("ppl", ""),
        CONF_LABEL: ("Now", ""),
        CONF_TAP_ACTION_URL: ("https://example.com/tap", ""),
        CONF_URL: ("https://example.com/a", ""),
        CONF_URL_TITLE: ("Open", ""),
        CONF_SECONDARY_URL: ("https://example.com/b", ""),
        CONF_SECONDARY_URL_TITLE: ("More", ""),
        CONF_WIDGET_STALE_AFTER: (900, None),
    },
    WIDGET_TEMPLATE_STATUS: {CONF_SEVERITY: ("warning", "")},
    WIDGET_TEMPLATE_COUNTDOWN: {CONF_EXPIRED_TEXT: ("Over", "")},
    WIDGET_TEMPLATE_SCHEDULE: {
        CONF_SCHEDULE_ATTRIBUTES: ("raw_today", []),
        # A cleared key falls back to the default a never-set one gets.
        CONF_SCHEDULE_START_KEY: ("begin", DEFAULT_SCHEDULE_START_KEY),
        CONF_SCHEDULE_VALUE_KEY: ("level", DEFAULT_SCHEDULE_VALUE_KEY),
    },
}


@pytest.mark.parametrize("template", list(_CLEARED_WIDGET_FIELDS))
async def test_widget_reconfigure_stores_an_emptied_optional_field_as_cleared(
    hass: HomeAssistant, template: str
) -> None:
    fields = _CLEARED_WIDGET_FIELDS[template]
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass,
        entry,
        template,
        {key: value for key, (value, _) in fields.items()},
        step1_extra={CONF_SLUG: "my-users"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentry_id = next(iter(entry.subentries))
    assert all(entry.subentries[subentry_id].data[key] != cleared for key, (_, cleared) in fields.items())

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    # The slug left out of step 1 as well: it falls back to the one derived from the entity.
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: template}
    )
    details = _reconfigure_details_defaults(result)
    _omit_fields(details, *fields)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=details)

    assert result["reason"] == "reconfigure_successful"
    subentry = entry.subentries[subentry_id]
    assert {key: subentry.data[key] for key in fields} == {key: cleared for key, (_, cleared) in fields.items()}
    assert subentry.data[CONF_SLUG] == subentry.unique_id == "ha-sensor-users"


@pytest.mark.parametrize("template", list(_CLEARED_WIDGET_FIELDS))
async def test_widget_add_form_submitted_as_offered_creates_with_the_optional_fields_unset(
    hass: HomeAssistant, template: str
) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET), context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: template}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    fields = _CLEARED_WIDGET_FIELDS[template]
    assert {key: result["data"][key] for key in fields} == {key: cleared for key, (_, cleared) in fields.items()}


async def test_reconfigure_round_trip_preserves_widget_stat_rows(hass: HomeAssistant) -> None:
    """A stat_list widget reconfigured and saved unchanged survives the strict re-parse."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass,
        entry,
        template=WIDGET_TEMPLATE_STAT_LIST,
        details={
            CONF_STAT_ROWS: [
                {CONF_LABEL: "Users", CONF_ENTITY_ID: "sensor.users"},
                {CONF_LABEL: "Load", CONF_ENTITY_ID: "sensor.load1", CONF_VALUE_ATTRIBUTE: "load"},
            ]
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STAT_LIST},
    )
    assert result["step_id"] == "details"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"


# ----- widget style and row density -----

_STAT_ROW = {CONF_LABEL: "Users", CONF_ENTITY_ID: "sensor.users"}


def _look_section(schema: vol.Schema) -> dict:
    """{field: (vol key, selector)} of the collapsed look section."""
    inner = schema.schema[next(k for k in schema.schema if k == "look")].schema
    return {key.schema: (key, value) for key, value in inner.schema.items()}


@pytest.mark.parametrize("template", WIDGET_TEMPLATES)
def test_look_selectors_per_template(template: str) -> None:
    """Every template offers all three styles for every size; Row Density is stat_list only. All default to not set.

    Segments shares the section on progress and gauge only.
    """
    fields = _look_section(_widget_details_schema("sensor.users", template, {}))
    segments = fields.pop(CONF_WIDGET_SEGMENTS, None)
    assert (segments is not None) == (template in (WIDGET_TEMPLATE_PROGRESS, WIDGET_TEMPLATE_GAUGE))
    expected = {key: [WIDGET_LOOK_UNSET, *WIDGET_STYLES] for key in widget_look_keys(CONF_WIDGET_STYLE)}
    if template == WIDGET_TEMPLATE_STAT_LIST:
        expected |= {key: [WIDGET_LOOK_UNSET, *WIDGET_DENSITIES] for key in widget_look_keys(CONF_WIDGET_DENSITY)}
    assert {name: selector.config["options"] for name, (_, selector) in fields.items()} == expected
    assert {key.default() for key, _ in fields.values()} == {WIDGET_LOOK_UNSET}


async def test_widget_looks_not_set_store_nothing_to_send(hass: HomeAssistant) -> None:
    """Leaving every dropdown on "not set" stores empty values, which the mapper never sends."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass, entry, template=WIDGET_TEMPLATE_STAT_LIST, details={CONF_STAT_ROWS: [_STAT_ROW]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    for key in (*widget_look_keys(CONF_WIDGET_STYLE), *widget_look_keys(CONF_WIDGET_DENSITY)):
        assert data[key] == ""


async def test_widget_looks_set_are_stored_and_prefilled(hass: HomeAssistant) -> None:
    """Picked values are stored and come back as the reconfigure defaults for the same template."""
    picks = {
        CONF_WIDGET_STYLE: "bold",
        "widget_style_lock_screen": "classic",
        CONF_WIDGET_DENSITY: "compact",
        "widget_density_small": "comfortable",
    }
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass, entry, template=WIDGET_TEMPLATE_STAT_LIST, details={CONF_STAT_ROWS: [_STAT_ROW], **picks}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentry_id = next(iter(entry.subentries))
    data = entry.subentries[subentry_id].data
    assert {key: data[key] for key in picks} == picks
    assert data["widget_style_small"] == data["widget_density_large"] == ""

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STAT_LIST}
    )
    defaults = _all_field_defaults(result["data_schema"])
    assert {key: defaults[key] for key in picks} == picks
    assert defaults["widget_style_small"] == defaults["widget_density_large"] == WIDGET_LOOK_UNSET


async def test_reconfigure_off_stat_list_drops_the_density(hass: HomeAssistant) -> None:
    """stat_list moved to value: the density fields go away and are stored empty; the style stays."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    await _add_widget_subentry(
        hass,
        entry,
        template=WIDGET_TEMPLATE_STAT_LIST,
        details={
            CONF_STAT_ROWS: [_STAT_ROW],
            CONF_WIDGET_STYLE: "bold",
            CONF_WIDGET_DENSITY: "compact",
            "widget_density_lock_screen": "auto",
        },
    )
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE}
    )
    assert set(_look_section(result["data_schema"])) == set(widget_look_keys(CONF_WIDGET_STYLE))

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )
    assert result["reason"] == "reconfigure_successful"
    stored = entry.subentries[subentry_id].data
    assert stored[CONF_WIDGET_TEMPLATE] == WIDGET_TEMPLATE_VALUE
    assert stored[CONF_WIDGET_STYLE] == "bold"
    assert all(stored[key] == "" for key in widget_look_keys(CONF_WIDGET_DENSITY))


def test_parse_widget_input_drops_looks_the_template_does_not_take() -> None:
    """The parse is the backstop for a submission the selectors would not have offered."""
    step1 = {CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_GAUGE}
    parsed = _parse_widget_input(
        {
            CONF_WIDGET_STYLE: "fancy",
            "widget_style_small": "classic",
            "widget_style_large": WIDGET_LOOK_UNSET,
            CONF_WIDGET_DENSITY: "compact",
            "widget_density_medium": "auto",
        },
        step1,
    )
    assert parsed[CONF_WIDGET_STYLE] == ""
    assert parsed["widget_style_small"] == "classic"
    assert parsed["widget_style_large"] == ""
    assert parsed[CONF_WIDGET_DENSITY] == parsed["widget_density_medium"] == ""


# ----- 1.6 widget templates: parse + schema round trips -----


def test_parse_widget_input_trend_bounds_stay_unset() -> None:
    """A blank trend bound must persist as None, not as the gauge's 0/100 default."""
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_TREND})
    result = _parse_widget_input(_widget_details(**{CONF_HISTORY_PERIOD: 1440}), step1)
    assert result[CONF_MIN_VALUE] is None
    assert result[CONF_MAX_VALUE] is None
    assert result[CONF_HISTORY_PERIOD] == 1440


def test_parse_widget_input_trend_bounds_ordered() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_TREND})
    result = _parse_widget_input(_widget_details(**{CONF_MIN_VALUE: 0, CONF_MAX_VALUE: 50}), step1)
    assert (result[CONF_MIN_VALUE], result[CONF_MAX_VALUE]) == (0.0, 50.0)

    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_MIN_VALUE: 50, CONF_MAX_VALUE: 10}), step1)
    assert exc.value.path == [CONF_MIN_VALUE]


def test_parse_widget_input_countdown_keeps_expired_text() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_COUNTDOWN})
    details = _widget_details(**{CONF_END_DATE_ATTRIBUTE: "finishes_at", CONF_EXPIRED_TEXT: "Out now"})
    result = _parse_widget_input(details, step1)
    assert result[CONF_END_DATE_ATTRIBUTE] == "finishes_at"
    assert result[CONF_EXPIRED_TEXT] == "Out now"


def test_parse_widget_input_battery_rows_round_trip() -> None:
    rows = [{"name": "Phone", "entity_id": "sensor.phone", "charging_entity": "binary_sensor.chg"}]
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_BATTERY})
    result = _parse_widget_input(_widget_details(**{CONF_BATTERY_DEVICES: rows}), step1)
    assert result[CONF_BATTERY_DEVICES] == rows
    # Reconfigure feeds the stored list straight back in.
    assert (
        _parse_widget_input(_widget_details(**{CONF_BATTERY_DEVICES: result[CONF_BATTERY_DEVICES]}), step1)[
            CONF_BATTERY_DEVICES
        ]
        == rows
    )


def test_parse_widget_input_battery_requires_rows() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_BATTERY})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_BATTERY_DEVICES: []}), step1)
    assert str(exc.value.msg) == "battery_devices_required"


@pytest.mark.parametrize(
    "row",
    [
        pytest.param({"name": "No entity"}, id="missing_entity"),
        pytest.param({"name": "x" * 33, "entity_id": "sensor.a"}, id="name_too_long"),
        pytest.param({"entity_id": "sensor.a", "icon": "x" * 129}, id="icon_too_long"),
        pytest.param({"entity_id": "sensor.a", "color": "chartreuse"}, id="bad_color"),
    ],
)
def test_parse_widget_input_invalid_battery_device(row) -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_BATTERY})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_BATTERY_DEVICES: [row]}), step1)
    assert str(exc.value.msg) == "invalid_battery_device"


def test_parse_widget_input_too_many_battery_devices() -> None:
    rows = [{"entity_id": f"sensor.b{i}"} for i in range(9)]
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_BATTERY})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_BATTERY_DEVICES: rows}), step1)
    assert str(exc.value.msg) == "too_many_battery_devices"


# ----- status checks, segments, stat row progress -----

_CHECK_ROWS = [
    {CONF_ENTITY_ID: "binary_sensor.front_door"},
    {CONF_LABEL: "Patio", CONF_ENTITY_ID: "binary_sensor.patio_door"},
]


async def test_status_widget_stores_its_check_rows(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    rows = [{**_CHECK_ROWS[0], CONF_LABEL: "  "}, {**_CHECK_ROWS[1], CONF_ENTITY_ID: " binary_sensor.patio_door "}]
    result = await _add_widget_subentry(
        hass, entry, template=WIDGET_TEMPLATE_STATUS, details={CONF_STATUS_CHECKS: rows}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data[CONF_STATUS_CHECKS] == _CHECK_ROWS
    assert CONF_WIDGET_SEGMENTS not in data


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        pytest.param([{CONF_LABEL: "No entity"}], "invalid_status_check", id="missing_entity"),
        pytest.param(
            [{CONF_LABEL: "x" * 33, CONF_ENTITY_ID: "binary_sensor.a"}], "invalid_status_check", id="label_too_long"
        ),
        pytest.param(
            [{CONF_ENTITY_ID: f"binary_sensor.w{i}"} for i in range(21)], "too_many_status_checks", id="21_rows"
        ),
    ],
)
async def test_status_widget_check_errors(hass: HomeAssistant, rows: list, error: str) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass, entry, template=WIDGET_TEMPLATE_STATUS, details={CONF_STATUS_CHECKS: rows}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STATUS_CHECKS: error}


async def test_status_widget_on_a_group_starts_with_its_members_as_checks(hass: HomeAssistant) -> None:
    """A group's rated members prefill Checks, labels left to the friendly names; such a group suggests status."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    members = ["binary_sensor.front_door", "binary_sensor.back_door"]
    # The light would always read as info, so it is left out.
    hass.states.async_set("binary_sensor.all_doors", "off", {"entity_id": [*members, "light.porch"]})
    hass.states.async_set("group.windows", "off", {"entity_id": ("binary_sensor.kitchen_window",)})
    assert _suggest_widget_template(hass, "group.windows") == WIDGET_TEMPLATE_STATUS
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={CONF_ENTITY_ID: "binary_sensor.all_doors", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STATUS},
    )
    assert result["step_id"] == "details"
    checks = next(k for k in result["data_schema"].schema if getattr(k, "schema", None) == CONF_STATUS_CHECKS)
    assert checks.default() == [{CONF_ENTITY_ID: m} for m in members]


def test_group_checks_prefill_is_capped_and_never_replaces_a_stored_list() -> None:
    members = [f"binary_sensor.w{i}" for i in range(WIDGET_MAX_CHECKS + 5)]
    prefilled = _widget_details_defaults(WIDGET_TEMPLATE_STATUS, {}, {}, members)[CONF_STATUS_CHECKS]
    assert prefilled == [{CONF_ENTITY_ID: m} for m in members[:WIDGET_MAX_CHECKS]]
    # A status widget whose checks were cleared keeps them cleared on reconfigure.
    assert _widget_details_defaults(WIDGET_TEMPLATE_STATUS, {CONF_STATUS_CHECKS: []}, {}, members) == {
        CONF_STATUS_CHECKS: []
    }
    assert CONF_STATUS_CHECKS not in _widget_details_defaults(WIDGET_TEMPLATE_VALUE, {}, {}, members)
    # A status widget saved before checks existed stores no list: it stays without one.
    released = {CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STATUS}
    assert CONF_STATUS_CHECKS not in _widget_details_defaults(WIDGET_TEMPLATE_STATUS, released, {}, members)
    switched = {CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_VALUE}
    assert _widget_details_defaults(WIDGET_TEMPLATE_STATUS, switched, {}, members)[CONF_STATUS_CHECKS] == prefilled


async def test_groups_whose_members_checks_cannot_rate_get_no_prefill(hass: HomeAssistant) -> None:
    """Switches, lights and persons always read as info: no members, and no status suggestion for their group."""
    hass.states.async_set("switch.pumps", "on", {"entity_id": ["switch.a", "switch.b"]})
    hass.states.async_set("group.lights", "on", {"entity_id": ["light.hall", "light.porch"]})
    hass.states.async_set("group.family", "home", {"entity_id": ["person.anna"]})
    assert _group_members(hass, "switch.pumps") == []
    assert _suggest_widget_template(hass, "switch.pumps") == WIDGET_TEMPLATE_STATUS  # the switch domain, as before
    assert _suggest_widget_template(hass, "group.lights") == WIDGET_TEMPLATE_VALUE
    assert _suggest_widget_template(hass, "group.family") == WIDGET_TEMPLATE_VALUE
    hass.states.async_set("light.downstairs", "on", {"entity_id": ["light.hall"], "brightness": 128})
    assert _group_members(hass, "light.downstairs") == []


async def test_reconfiguring_a_released_status_widget_on_a_group_adds_no_checks(hass: HomeAssistant) -> None:
    """A status widget saved without a checks list keeps sending what it did; a switch into status gets the members."""
    members = ["binary_sensor.front_door", "binary_sensor.back_door"]
    hass.states.async_set("binary_sensor.all_doors", "off", {"entity_id": members})
    status = _widget_subentry_data(
        **{CONF_ENTITY_ID: "binary_sensor.all_doors", CONF_SLUG: "ha-doors", CONF_WIDGET_TEMPLATE: "status"}
    )
    value = _widget_subentry_data(**{CONF_ENTITY_ID: "binary_sensor.all_doors", CONF_SLUG: "ha-doors-value"})
    entry = _mock_entry(subentries_data=[status, value])
    entry.add_to_hass(hass)
    ids = {sub.data[CONF_SLUG]: sid for sid, sub in entry.subentries.items()}

    async def reconfigure(slug: str) -> dict:
        step1 = {CONF_ENTITY_ID: "binary_sensor.all_doors", CONF_WIDGET_TEMPLATE: "status", CONF_SLUG: slug}
        result = await entry.start_subentry_reconfigure_flow(hass, ids[slug])
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=step1)
        assert result["step_id"] == "details"
        # Submitted without touching Checks, so the form's default is what gets saved.
        details = _nest_widget(WIDGET_TEMPLATE_STATUS, {CONF_WIDGET_NAME: "Doors"})
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input=details)
        assert result["reason"] == "reconfigure_successful"
        return dict(entry.subentries[ids[slug]].data)

    assert (await reconfigure("ha-doors"))[CONF_STATUS_CHECKS] == []
    assert (await reconfigure("ha-doors-value"))[CONF_STATUS_CHECKS] == [{CONF_ENTITY_ID: m} for m in members]


def test_parse_widget_input_checks_stay_optional_and_status_only() -> None:
    status = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STATUS})
    assert _parse_widget_input(_widget_details(), status)[CONF_STATUS_CHECKS] == []
    twenty = [{CONF_ENTITY_ID: f"binary_sensor.w{i}"} for i in range(20)]
    assert _parse_widget_input(_widget_details(**{CONF_STATUS_CHECKS: twenty}), status)[CONF_STATUS_CHECKS] == twenty
    # A move off status stores no checks, so the server is never sent any.
    moved = _parse_widget_input(_widget_details(**{CONF_STATUS_CHECKS: _CHECK_ROWS}), _widget_step1())
    assert CONF_STATUS_CHECKS not in moved


@pytest.mark.parametrize("template", [WIDGET_TEMPLATE_PROGRESS, WIDGET_TEMPLATE_GAUGE])
async def test_progress_and_gauge_store_segments(hass: HomeAssistant, template: str) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(hass, entry, template=template, details={CONF_WIDGET_SEGMENTS: 6.0})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    subentry_id = next(iter(entry.subentries))
    stored = entry.subentries[subentry_id].data[CONF_WIDGET_SEGMENTS]
    assert stored == 6
    assert type(stored) is int

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: template}
    )
    look = _look_section(result["data_schema"])
    assert look[CONF_WIDGET_SEGMENTS][0].description == {"suggested_value": 6}


async def test_segments_must_be_whole(hass: HomeAssistant) -> None:
    """2.5 passes the number box; the parse refuses it and opens the Style section with the error."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_widget_subentry(
        hass, entry, template=WIDGET_TEMPLATE_PROGRESS, details={CONF_WIDGET_SEGMENTS: 2.5}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"look": "invalid_segments"}


def test_parse_widget_input_segments() -> None:
    progress = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_PROGRESS})
    assert _parse_widget_input(_widget_details(), progress)[CONF_WIDGET_SEGMENTS] is None
    for bad in (1, 11, 4.5):
        with pytest.raises(vol.Invalid) as exc:
            _parse_widget_input(_widget_details(**{CONF_WIDGET_SEGMENTS: bad}), progress)
        assert (str(exc.value.msg), exc.value.path) == ("invalid_segments", [CONF_WIDGET_SEGMENTS])
    # Moved to value: not stored, so nothing the server would refuse is left behind.
    moved = _parse_widget_input(_widget_details(**{CONF_WIDGET_SEGMENTS: 5}), _widget_step1())
    assert CONF_WIDGET_SEGMENTS not in moved


def test_parse_widget_stat_rows_keep_the_progress_entity() -> None:
    rows = [
        {CONF_LABEL: "Encode", CONF_ENTITY_ID: "sensor.step", CONF_PROGRESS_ENTITY: " sensor.encode_progress "},
        {CONF_LABEL: "Queue", CONF_ENTITY_ID: "sensor.queue", CONF_PROGRESS_ENTITY: ""},
    ]
    assert _parse_widget_stat_rows(rows) == [
        {CONF_LABEL: "Encode", CONF_ENTITY_ID: "sensor.step", CONF_PROGRESS_ENTITY: "sensor.encode_progress"},
        {CONF_LABEL: "Queue", CONF_ENTITY_ID: "sensor.queue"},
    ]


def test_parse_widget_input_flow_nodes_round_trip() -> None:
    rows = [
        {"slot": "input", "entity_id": "sensor.solar", "name": "Solar"},
        {"slot": "output", "entity_id": "sensor.house"},
    ]
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_FLOW})
    result = _parse_widget_input(_widget_details(**{CONF_FLOW_NODES: rows}), step1)
    assert result[CONF_FLOW_NODES] == rows


def test_parse_widget_input_flow_requires_nodes() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_FLOW})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_FLOW_NODES: []}), step1)
    assert str(exc.value.msg) == "flow_nodes_required"


@pytest.mark.parametrize(
    "row,code",
    [
        pytest.param({"entity_id": "sensor.a"}, "invalid_flow_node", id="missing_slot"),
        pytest.param({"slot": "sideways", "entity_id": "sensor.a"}, "invalid_flow_node", id="unknown_slot"),
        pytest.param({"slot": "input"}, "invalid_flow_node", id="missing_entity"),
    ],
)
def test_parse_widget_input_invalid_flow_node(row, code) -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_FLOW})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_FLOW_NODES: [row]}), step1)
    assert str(exc.value.msg) == code


def test_parse_widget_input_too_many_flow_inputs() -> None:
    rows = [{"slot": "input", "entity_id": f"sensor.i{i}"} for i in range(4)]
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_FLOW})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_FLOW_NODES: rows}), step1)
    assert str(exc.value.msg) == "too_many_flow_inputs"


def test_parse_widget_input_duplicate_flow_slot() -> None:
    rows = [
        {"slot": "storage", "entity_id": "sensor.a"},
        {"slot": "storage", "entity_id": "sensor.b"},
    ]
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_FLOW})
    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_FLOW_NODES: rows}), step1)
    assert str(exc.value.msg) == "duplicate_flow_slot"


def test_parse_widget_input_schedule_attributes_split_from_csv() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_SCHEDULE})
    details = _widget_details(**{CONF_SCHEDULE_ATTRIBUTES: "raw_today, raw_tomorrow"})
    result = _parse_widget_input(details, step1)
    assert result[CONF_SCHEDULE_ATTRIBUTES] == ["raw_today", "raw_tomorrow"]
    assert result[CONF_SCHEDULE_START_KEY] == DEFAULT_SCHEDULE_START_KEY
    assert result[CONF_SCHEDULE_VALUE_KEY] == DEFAULT_SCHEDULE_VALUE_KEY


def test_parse_widget_input_schedule_thresholds_ordered() -> None:
    step1 = _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_SCHEDULE})
    ok = _parse_widget_input(_widget_details(**{CONF_SCHEDULE_LOW_MAX: 0.1, CONF_SCHEDULE_HIGH_MIN: 0.5}), step1)
    assert (ok[CONF_SCHEDULE_LOW_MAX], ok[CONF_SCHEDULE_HIGH_MIN]) == (0.1, 0.5)

    with pytest.raises(vol.Invalid) as exc:
        _parse_widget_input(_widget_details(**{CONF_SCHEDULE_LOW_MAX: 0.9, CONF_SCHEDULE_HIGH_MIN: 0.2}), step1)
    assert str(exc.value.msg) == "invalid_schedule_thresholds"
    assert exc.value.path == [CONF_SCHEDULE_LOW_MAX]


@pytest.mark.parametrize(
    "raw,expected",
    [
        pytest.param("", None, id="blank_means_never_stale"),
        pytest.param(3600, 3600, id="in_range"),
        pytest.param(5, WIDGET_STALE_AFTER_MIN, id="clamped_up"),
        pytest.param(999999999, WIDGET_STALE_AFTER_MAX, id="clamped_down"),
        pytest.param("nonsense", None, id="unparseable_means_unset"),
    ],
)
def test_parse_widget_input_stale_after(raw, expected) -> None:
    result = _parse_widget_input(_widget_details(**{CONF_WIDGET_STALE_AFTER: raw}), _widget_step1())
    assert result[CONF_WIDGET_STALE_AFTER] == expected


def test_parse_widget_input_subtitle_timer_style_coerced() -> None:
    result = _parse_widget_input(_widget_details(**{CONF_SUBTITLE_TIMER_STYLE: "TICKING"}), _widget_step1())
    assert result[CONF_SUBTITLE_TIMER_STYLE] == DEFAULT_SUBTITLE_TIMER_STYLE
    relative = _parse_widget_input(_widget_details(**{CONF_SUBTITLE_TIMER_STYLE: "relative"}), _widget_step1())
    assert relative[CONF_SUBTITLE_TIMER_STYLE] == "relative"


def test_parse_widget_stat_rows_accepts_timer_style() -> None:
    rows = [{"label": "Next", "entity_id": "sensor.next", "timer_style": "relative"}]
    assert _parse_widget_stat_rows(rows) == rows
    with pytest.raises(vol.Invalid):
        _parse_widget_stat_rows([{"label": "L", "entity_id": "sensor.a", "timer_style": "wrong"}])


@pytest.mark.parametrize("template", WIDGET_TEMPLATES)
def test_widget_details_schema_builds_for_every_template(template) -> None:
    """Every template renders a schema, and every new row editor rehydrates its stored list."""
    stored = {
        CONF_BATTERY_DEVICES: [{"name": "Phone", "entity_id": "sensor.phone"}],
        CONF_FLOW_NODES: [{"slot": "input", "entity_id": "sensor.solar"}],
        CONF_SCHEDULE_ATTRIBUTES: ["raw_today", "raw_tomorrow"],
    }
    schema = _widget_details_schema("sensor.users", template, defaults=stored)
    keys = {k.schema if isinstance(k, vol.Marker) else k for k in schema.schema}
    assert CONF_WIDGET_NAME in keys
    if template == WIDGET_TEMPLATE_BATTERY:
        marker = next(k for k in schema.schema if getattr(k, "schema", None) == CONF_BATTERY_DEVICES)
        assert marker.default() == stored[CONF_BATTERY_DEVICES]
    if template == WIDGET_TEMPLATE_FLOW:
        marker = next(k for k in schema.schema if getattr(k, "schema", None) == CONF_FLOW_NODES)
        assert marker.default() == stored[CONF_FLOW_NODES]
    if template == WIDGET_TEMPLATE_SCHEDULE:
        # The stored list is a CSV string in the form.
        marker = next(k for k in schema.schema if getattr(k, "schema", None) == CONF_SCHEDULE_ATTRIBUTES)
        assert marker.description == {"suggested_value": "raw_today, raw_tomorrow"}


@pytest.mark.parametrize(
    "entity_id,attributes,expected",
    [
        pytest.param("timer.laundry", {}, WIDGET_TEMPLATE_COUNTDOWN, id="timer_domain"),
        pytest.param("input_datetime.alarm", {}, WIDGET_TEMPLATE_COUNTDOWN, id="input_datetime_domain"),
        pytest.param("calendar.bins", {}, WIDGET_TEMPLATE_COUNTDOWN, id="calendar_domain"),
        pytest.param("sensor.next_bus", {"device_class": "timestamp"}, WIDGET_TEMPLATE_COUNTDOWN, id="timestamp"),
        pytest.param("sensor.phone_battery", {"device_class": "battery"}, WIDGET_TEMPLATE_BATTERY, id="battery"),
    ],
)
def test_suggest_widget_template_new_templates(hass, entity_id, attributes, expected) -> None:
    hass.states.async_set(entity_id, "42", attributes)
    assert _suggest_widget_template(hass, entity_id) == expected


# --- image trio ------------------------------------------------------------


@pytest.mark.parametrize("template", IMAGE_TEMPLATES)
def test_image_templates_offer_the_image_fields(template: str) -> None:
    """Only the templates with an image slot server-side show the fields for one."""
    schema_keys = _flow_schema_keys(_details_schema("binary_sensor.washer", template, {}))
    assert CONF_IMAGE_URL in schema_keys
    assert CONF_IMAGE_SHAPE in schema_keys
    assert CONF_IMAGE_THUMBHASH in schema_keys


@pytest.mark.parametrize("template", [t for t in TEMPLATES if t not in IMAGE_TEMPLATES])
def test_other_templates_hide_the_image_fields(template: str) -> None:
    """Offering them would let a user configure artwork the server then rejects."""
    schema_keys = _flow_schema_keys(_details_schema("binary_sensor.washer", template, {}))
    assert CONF_IMAGE_URL not in schema_keys
    assert CONF_IMAGE_SHAPE not in schema_keys
    assert CONF_IMAGE_THUMBHASH not in schema_keys


def test_parse_entity_input_keeps_a_valid_image_trio() -> None:
    result = _parse_entity_input(
        _base_user_input(
            **{
                CONF_IMAGE_URL: f"  {IMAGE_URL}  ",
                CONF_IMAGE_SHAPE: "poster",
                CONF_IMAGE_THUMBHASH: IMAGE_THUMBHASH,
            }
        )
    )
    assert result[CONF_IMAGE_URL] == IMAGE_URL
    assert result[CONF_IMAGE_SHAPE] == "poster"
    assert result[CONF_IMAGE_THUMBHASH] == IMAGE_THUMBHASH


def test_parse_entity_input_defaults_the_shape_to_square() -> None:
    result = _parse_entity_input(_base_user_input(**{CONF_IMAGE_URL: IMAGE_URL}))
    assert result[CONF_IMAGE_SHAPE] == DEFAULT_IMAGE_SHAPE
    assert result[CONF_IMAGE_THUMBHASH] == ""


def test_parse_entity_input_clears_the_trio_without_a_url() -> None:
    """A shape or a hash with no image to frame would only confuse the next reader."""
    result = _parse_entity_input(
        _base_user_input(**{CONF_IMAGE_URL: "", CONF_IMAGE_SHAPE: "circle", CONF_IMAGE_THUMBHASH: IMAGE_THUMBHASH})
    )
    assert result[CONF_IMAGE_URL] == ""
    assert result[CONF_IMAGE_SHAPE] == ""
    assert result[CONF_IMAGE_THUMBHASH] == ""


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("http://example.com/a.jpg", id="plain_http"),
        pytest.param("https:///a.jpg", id="no_host"),
        pytest.param("https://u:p@example.com/a.jpg", id="userinfo"),
        pytest.param("homeassistant://navigate/0", id="custom_scheme"),
        # urlparse raises on a bracketed non-IP host. Before the guard the bare
        # ValueError escaped this function and the form showed "unknown error".
        pytest.param("https://[camera]/snap.jpg", id="bracketed_host"),
        pytest.param("https://@example.com/a.jpg", id="empty_userinfo"),
        pytest.param("https://ex ample.com/a.jpg", id="space_in_host"),
        pytest.param("https://example.com/a b.jpg", id="space_in_path"),
        pytest.param("https://exa\x01mple.com/a.jpg", id="control_char"),
        pytest.param("https://ex^ample.com/a.jpg", id="caret_in_host"),
        pytest.param("https://ex%41mple.com/a.jpg", id="escape_in_host"),
        pytest.param("https://example.com:port/a.jpg", id="non_numeric_port"),
    ],
)
def test_parse_entity_input_rejects_an_image_url_the_server_would_reject(url: str) -> None:
    """The device fetches this URL, so it is https-only with no embedded credentials."""
    with pytest.raises(vol.Invalid) as err:
        _parse_entity_input(_base_user_input(**{CONF_IMAGE_URL: url}))
    assert err.value.error_message == "invalid_image_url"
    assert err.value.path == [CONF_IMAGE_URL]


async def test_details_image_url_error_surfaces_and_reopens_the_image_section(hass: HomeAssistant) -> None:
    """A bad image URL comes back as a translated error on its section, which opens.

    The bracketed-host form is the one that used to escape ``_parse_entity_input`` as
    a bare ValueError out of urlparse, which the flow reported as a generic unknown
    error with no field attached and the section still collapsed over it.
    """
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        details_overrides={CONF_IMAGE_URL: "https://[camera]/snap.jpg"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"image_options": "invalid_image_url"}

    collapsed = _section_collapsed(result["data_schema"])
    assert "image_options" in collapsed
    assert collapsed["image_options"] is False, "the section holding the bad URL should render open"


async def test_details_error_in_a_section_is_keyed_by_the_section(hass: HomeAssistant) -> None:
    """HA's form shows an error only on a top-level item, so a sectioned field's error moves to its section."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        template="alert",
        details_overrides={CONF_TAP_ACTION_URL: "javascript:alert(1)", CONF_SECONDARY_URL: "javascript:alert(2)"},
    )

    assert result["errors"] == {"tap_actions": "invalid_url"}
    assert _section_collapsed(result["data_schema"])["tap_actions"] is False


async def test_details_top_level_error_keeps_its_field(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass, entry, template="gauge", details_overrides={CONF_MIN_VALUE: 100.0, CONF_MAX_VALUE: 50.0}
    )

    assert result["errors"] == {CONF_MIN_VALUE: "invalid_gauge_range"}
    assert not any(collapsed is False for collapsed in _section_collapsed(result["data_schema"]).values())


async def test_widget_details_error_in_a_section_is_keyed_by_the_section(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_widget_subentry(
        hass, entry, WIDGET_TEMPLATE_VALUE, _widget_details(**{CONF_TAP_ACTION_URL: "javascript:alert(1)"})
    )

    assert result["errors"] == {"tap_actions": "invalid_url"}
    assert _section_collapsed(result["data_schema"])["tap_actions"] is False


def test_section_errors_keeps_base_and_fields_top_level_for_the_template() -> None:
    """remaining_time sits in data_sources on generic but stays top-level on countdown."""
    errors = {"base": "unknown", CONF_REMAINING_TIME_ENTITY: "invalid_number"}

    assert _section_errors(ENTITY_SECTIONS, _entity_toplevel_fields("countdown"), errors) == errors
    assert _section_errors(ENTITY_SECTIONS, _entity_toplevel_fields("generic"), errors) == {
        "base": "unknown",
        "data_sources": "invalid_number",
    }


def test_parse_entity_input_rejects_an_unknown_image_shape() -> None:
    with pytest.raises(vol.Invalid) as err:
        _parse_entity_input(_base_user_input(**{CONF_IMAGE_URL: IMAGE_URL, CONF_IMAGE_SHAPE: "oval"}))
    assert err.value.error_message == "invalid_image_shape"
    assert err.value.path == [CONF_IMAGE_SHAPE]


@pytest.mark.parametrize(
    "thumbhash",
    [
        pytest.param("3gYKnZp4iHiAeHiHiHiId4B1CPe", id="unpadded"),
        pytest.param("3gYKnZp4iHiAeHiHiHiId4B1CP_I", id="urlsafe_alphabet"),
        pytest.param("A" * (IMAGE_THUMBHASH_MAX + 4), id="too_long"),
    ],
)
def test_parse_entity_input_rejects_an_unusable_thumbhash(thumbhash: str) -> None:
    """A hash iOS cannot decode fails silently on device, so it is refused here."""
    with pytest.raises(vol.Invalid) as err:
        _parse_entity_input(_base_user_input(**{CONF_IMAGE_URL: IMAGE_URL, CONF_IMAGE_THUMBHASH: thumbhash}))
    assert err.value.error_message == "invalid_image_thumbhash"
    assert err.value.path == [CONF_IMAGE_THUMBHASH]


# --- media template --------------------------------------------------------


_MEDIA_CORE = {CONF_ENTITY_ID: "media_player.living_room", CONF_TEMPLATE: "media"}


async def test_suggest_template_media_for_a_player(hass: HomeAssistant) -> None:
    hass.states.async_set("media_player.living_room", "playing")
    assert _suggest_template(hass, "media_player.living_room") == "media"


async def test_add_media_subentry_mints_a_control_token(hass: HomeAssistant) -> None:
    """The controls have to authenticate somehow, and the token is never a form field."""
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _add_entity_subentry(
        hass,
        entry,
        core_overrides=_MEDIA_CORE,
        details_overrides={CONF_MEDIA_FAVORITE_SCRIPT: "script.star_track"},
        template="media",
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY

    data = entry.subentries[next(iter(entry.subentries))].data
    assert data[CONF_TEMPLATE] == "media"
    assert data[CONF_MEDIA_CONTROLS] is True
    assert data[CONF_MEDIA_FAVORITE_SCRIPT] == "script.star_track"
    assert len(data[CONF_MEDIA_TOKEN]) >= 32


async def test_other_templates_carry_no_control_token(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)

    await _add_entity_subentry(hass, entry)

    assert entry.subentries[next(iter(entry.subentries))].data[CONF_MEDIA_TOKEN] == ""


async def test_the_control_token_is_never_a_form_field(hass: HomeAssistant) -> None:
    """The secret is minted and stored, not typed - a form field would render it."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_ENTITY), context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_core_input(**_MEDIA_CORE)
    )
    assert result["step_id"] == "details"

    def field_names(schema):
        names = set()
        for key, value in schema.schema.items():
            names.add(str(key.schema if hasattr(key, "schema") else key))
            if hasattr(value, "schema") and hasattr(value.schema, "schema"):
                names.update(str(k.schema if hasattr(k, "schema") else k) for k in value.schema.schema)
        return names

    assert CONF_MEDIA_TOKEN not in field_names(result["data_schema"])


async def test_reconfigure_media_keeps_the_control_token(hass: HomeAssistant) -> None:
    """Minting a new one would silently break the buttons on a card already pushed."""
    entry = _mock_entry()
    entry.add_to_hass(hass)
    await _add_entity_subentry(hass, entry, core_overrides=_MEDIA_CORE, template="media")
    subentry_id = next(iter(entry.subentries))
    token = entry.subentries[subentry_id].data[CONF_MEDIA_TOKEN]

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_core_input(**_MEDIA_CORE),
    )
    assert result["step_id"] == "details"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_mock_details_input("media", **{CONF_MEDIA_CONTROLS: False}),
    )
    assert result["type"] is FlowResultType.ABORT

    data = entry.subentries[subentry_id].data
    assert data[CONF_MEDIA_TOKEN] == token
    assert data[CONF_MEDIA_CONTROLS] is False


def test_parse_entity_input_rejects_a_favorite_that_is_not_a_script() -> None:
    with pytest.raises(vol.Invalid) as err:
        _parse_entity_input(_base_user_input(**{CONF_TEMPLATE: "media", CONF_MEDIA_FAVORITE_SCRIPT: "light.kitchen"}))
    assert err.value.msg == "invalid_favorite_script"


def test_parse_entity_input_defaults_media_controls_on() -> None:
    result = _parse_entity_input(_base_user_input(**{CONF_TEMPLATE: "media"}))
    assert result[CONF_MEDIA_CONTROLS] is True
    assert result[CONF_MEDIA_FAVORITE_SCRIPT] == ""


# --- heatmap widget ------------------------------------------------------------

# What the recorder's list_statistic_ids reports for a total and for a measurement.
_TOTAL_STATS = {"statistic_id": "sensor.energy", "has_sum": True, "has_mean": False, "mean_type": 0}
_MEASUREMENT_STATS = {"statistic_id": "sensor.temperature", "has_sum": False, "has_mean": True, "mean_type": 1}
# A measurement_angle sensor: a circular mean, compiled without min or max.
_ANGLE_STATS = {"statistic_id": "sensor.wind_direction", "has_sum": False, "has_mean": False, "mean_type": 2}
_STATS_LOOKUP = "custom_components.pushward.config_flow.async_statistics_info"


async def _heatmap_step1(hass: HomeAssistant, entry: MockConfigEntry, info: dict | None, entity_id: str) -> dict:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_WIDGET),
        context={"source": config_entries.SOURCE_USER},
    )
    with patch(_STATS_LOOKUP, AsyncMock(return_value=info)) as lookup:
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input={CONF_ENTITY_ID: entity_id, CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_HEATMAP, CONF_SLUG: ""},
        )
    lookup.assert_awaited_once_with(hass, entity_id)
    return result


@pytest.mark.parametrize(
    ("entity_id", "info", "default"),
    [
        pytest.param("sensor.energy", _TOTAL_STATS, "change", id="total"),
        pytest.param("sensor.temperature", _MEASUREMENT_STATS, "mean", id="measurement"),
    ],
)
async def test_heatmap_widget_create_defaults_the_daily_value_from_the_statistics(
    hass: HomeAssistant, entity_id: str, info: dict, default: str
) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _heatmap_step1(hass, entry, info, entity_id)
    assert result["step_id"] == "details"
    defaults = _all_field_defaults(result["data_schema"])
    assert defaults[CONF_HEATMAP_AGGREGATE] == default
    assert defaults[CONF_HEATMAP_WEEKS] == 22

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_nest_widget(
            WIDGET_TEMPLATE_HEATMAP,
            {CONF_WIDGET_NAME: "Daily", CONF_HEATMAP_WEEKS: 4.0, CONF_HEATMAP_AGGREGATE: default},
        ),
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data[CONF_WIDGET_TEMPLATE] == WIDGET_TEMPLATE_HEATMAP
    assert (data[CONF_HEATMAP_WEEKS], data[CONF_HEATMAP_AGGREGATE]) == (4, default)
    assert (data[CONF_MIN_VALUE], data[CONF_MAX_VALUE]) == (None, None)


async def test_heatmap_widget_refuses_an_entity_without_statistics(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)

    result = await _heatmap_step1(hass, entry, None, "sensor.plain")

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_ENTITY_ID: "heatmap_no_statistics"}


@pytest.mark.parametrize(
    ("entity_id", "info", "refused", "accepted"),
    [
        pytest.param("sensor.temperature", _MEASUREMENT_STATS, "change", "max", id="change_needs_a_sum"),
        pytest.param("sensor.energy", _TOTAL_STATS, "mean", "change", id="mean_needs_a_measurement"),
        pytest.param("sensor.wind_direction", _ANGLE_STATS, "max", "mean", id="max_needs_an_arithmetic_mean"),
        pytest.param("sensor.wind_direction", _ANGLE_STATS, "min", "mean", id="min_needs_an_arithmetic_mean"),
    ],
)
async def test_heatmap_widget_refuses_a_daily_value_the_statistics_lack(
    hass: HomeAssistant, entity_id: str, info: dict, refused: str, accepted: str
) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _heatmap_step1(hass, entry, info, entity_id)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_nest_widget(WIDGET_TEMPLATE_HEATMAP, {CONF_HEATMAP_AGGREGATE: refused})
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HEATMAP_AGGREGATE: "heatmap_aggregate_unsupported"}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_nest_widget(WIDGET_TEMPLATE_HEATMAP, {CONF_HEATMAP_AGGREGATE: accepted})
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert next(iter(entry.subentries.values())).data[CONF_HEATMAP_AGGREGATE] == accepted


async def test_heatmap_widget_reconfigure_keeps_its_settings(hass: HomeAssistant) -> None:
    widget = make_widget_config(
        widget_template=WIDGET_TEMPLATE_HEATMAP,
        entity_id="sensor.temperature",
        slug="ha-temperature",
        min_value=None,
        max_value=None,
        heatmap_weeks=8,
        heatmap_aggregate="max",
    )
    entry = _mock_entry(
        subentries_data=[
            ConfigSubentryData(
                data=widget,
                subentry_type=SUBENTRY_TYPE_WIDGET,
                title=widget[CONF_WIDGET_NAME],
                unique_id=widget[CONF_SLUG],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    with patch(_STATS_LOOKUP, AsyncMock(return_value=_MEASUREMENT_STATS)):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_HEATMAP},
        )
    assert result["step_id"] == "details"
    defaults = _all_field_defaults(result["data_schema"])
    assert (defaults[CONF_HEATMAP_WEEKS], defaults[CONF_HEATMAP_AGGREGATE]) == (8, "max")

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    data = entry.subentries[subentry_id].data
    assert (data[CONF_HEATMAP_WEEKS], data[CONF_HEATMAP_AGGREGATE]) == (8, "max")


async def test_heatmap_widget_reconfigure_to_another_entity_redefaults_the_daily_value(hass: HomeAssistant) -> None:
    """A stored daily value the new entity's statistics lack is replaced by that entity's default."""
    widget = make_widget_config(
        widget_template=WIDGET_TEMPLATE_HEATMAP,
        entity_id="sensor.energy",
        slug="ha-energy",
        min_value=None,
        max_value=None,
        heatmap_weeks=8,
        heatmap_aggregate="change",
    )
    entry = _mock_entry(
        subentries_data=[
            ConfigSubentryData(
                data=widget,
                subentry_type=SUBENTRY_TYPE_WIDGET,
                title=widget[CONF_WIDGET_NAME],
                unique_id=widget[CONF_SLUG],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    with patch(_STATS_LOOKUP, AsyncMock(return_value=_MEASUREMENT_STATS)):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input={CONF_ENTITY_ID: "sensor.temperature", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_HEATMAP},
        )
    defaults = _all_field_defaults(result["data_schema"])
    assert (defaults[CONF_HEATMAP_WEEKS], defaults[CONF_HEATMAP_AGGREGATE]) == (8, "mean")

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_reconfigure_details_defaults(result)
    )
    assert result["type"] is FlowResultType.ABORT
    data = entry.subentries[subentry_id].data
    assert (data[CONF_ENTITY_ID], data[CONF_HEATMAP_AGGREGATE]) == ("sensor.temperature", "mean")


async def test_reconfigure_to_heatmap_checks_the_entity_statistics(hass: HomeAssistant) -> None:
    widget = make_widget_config()
    entry = _mock_entry(
        subentries_data=[
            ConfigSubentryData(
                data=widget,
                subentry_type=SUBENTRY_TYPE_WIDGET,
                title=widget[CONF_WIDGET_NAME],
                unique_id=widget[CONF_SLUG],
            )
        ]
    )
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    with patch(_STATS_LOOKUP, AsyncMock(return_value=None)):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            user_input={CONF_ENTITY_ID: "sensor.users", CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_HEATMAP},
        )
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {CONF_ENTITY_ID: "heatmap_no_statistics"}
    assert entry.subentries[subentry_id].data == widget


@pytest.mark.parametrize(
    ("weeks", "aggregate", "stored"),
    [
        pytest.param(None, None, (22, "mean"), id="defaults"),
        pytest.param(0, "sum", (1, "mean"), id="clamped_up_unknown_aggregate"),
        pytest.param(40.0, "min", (22, "min"), id="clamped_down"),
    ],
)
def test_parse_widget_input_heatmap_fields(weeks, aggregate, stored) -> None:
    details = _widget_details(**{CONF_HEATMAP_WEEKS: weeks, CONF_HEATMAP_AGGREGATE: aggregate})
    result = _parse_widget_input(details, _widget_step1(**{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_HEATMAP}))
    assert (result[CONF_HEATMAP_WEEKS], result[CONF_HEATMAP_AGGREGATE]) == stored


def test_parse_widget_input_stores_no_heatmap_keys_on_other_templates() -> None:
    """Adding the template leaves every other template's stored data as it was."""
    result = _parse_widget_input(_widget_details(), _widget_step1())
    assert CONF_HEATMAP_WEEKS not in result and CONF_HEATMAP_AGGREGATE not in result


def _entity_selector_suggestions(schema: vol.Schema) -> list[tuple[str, object]]:
    """(field, suggested value or default) of every EntitySelector, sections included."""
    found = []
    for key, value in schema.schema.items():
        if isinstance(value, section):
            found += _entity_selector_suggestions(value.schema)
        elif isinstance(value, EntitySelector):
            description = getattr(key, "description", None) or {}
            default = key.default() if callable(getattr(key, "default", None)) else None
            found.append((str(key), description.get("suggested_value", default)))
    return found


@pytest.mark.parametrize("template", WIDGET_TEMPLATES)
def test_new_widget_form_suggests_no_empty_entity(template: str) -> None:
    """A new widget's form must not pre-fill an EntitySelector with "".

    HA drops an empty value only at the top level of a submit; inside a section the
    "" reaches the EntitySelector, which refuses it, so the form could never be saved.
    """
    schema = _widget_details_schema("sensor.power", template)
    assert [f for f, v in _entity_selector_suggestions(schema) if v == ""] == []


@pytest.mark.parametrize("template", TEMPLATES)
def test_new_activity_form_suggests_no_empty_entity(template: str) -> None:
    """Same guard for the activity details form."""
    schema = _details_schema("sensor.power", template)
    assert [f for f, v in _entity_selector_suggestions(schema) if v == ""] == []


# --- lifecycle: run_while rows and the calendar lead time ---

_ME = "device_tracker.me"


def test_parse_run_while_strict_normalizes_rows() -> None:
    rows = _parse_run_while(
        [
            {CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: " home , work,"},
            {CONF_ENTITY_ID: "input_boolean.trip", CONF_RUN_WHILE_STATES: "on"},
        ],
        strict=True,
    )
    assert rows == [
        {CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: ["home", "work"]},
        {CONF_ENTITY_ID: "input_boolean.trip", CONF_RUN_WHILE_STATES: ["on"]},
    ]
    assert _parse_run_while([], strict=True) == []
    assert _parse_run_while("", strict=True) == []


@pytest.mark.parametrize(
    "rows",
    [
        [{CONF_ENTITY_ID: _ME}],
        [{CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: " , "}],
        [{CONF_RUN_WHILE_STATES: "home"}],
        [{CONF_ENTITY_ID: "me", CONF_RUN_WHILE_STATES: "home"}],
        ["device_tracker.me=home"],
        "device_tracker.me=home",
    ],
)
def test_parse_run_while_strict_rejects_bad_rows(rows) -> None:
    with pytest.raises(vol.Invalid) as exc:
        _parse_run_while(rows, strict=True)
    assert exc.value.msg == "invalid_run_while"
    assert exc.value.path == [CONF_RUN_WHILE]


def test_parse_run_while_strict_rejects_too_many_rows() -> None:
    rows = [{CONF_ENTITY_ID: f"sensor.s{i}", CONF_RUN_WHILE_STATES: "on"} for i in range(RUN_WHILE_MAX + 1)]
    with pytest.raises(vol.Invalid) as exc:
        _parse_run_while(rows, strict=True)
    assert exc.value.msg == "too_many_run_while"


def test_parse_run_while_lenient_skips_and_truncates() -> None:
    rows = [{CONF_ENTITY_ID: f"sensor.s{i}", CONF_RUN_WHILE_STATES: ["on"]} for i in range(RUN_WHILE_MAX + 1)]
    assert len(_parse_run_while([None, {CONF_ENTITY_ID: _ME}, *rows])) == RUN_WHILE_MAX


def _calendar_input(**overrides) -> dict:
    return {
        CONF_ENTITY_ID: "calendar.family",
        CONF_TEMPLATE: "countdown",
        CONF_START_STATES: [],
        CONF_END_STATES: [],
        **overrides,
    }


def test_calendar_lead_time_is_stored_for_calendars_only() -> None:
    assert _parse_entity_input(_calendar_input())[CONF_CALENDAR_LEAD_MINUTES] == DEFAULT_CALENDAR_LEAD_MINUTES
    assert _parse_entity_input(_calendar_input(**{CONF_CALENDAR_LEAD_MINUTES: 0.0}))[CONF_CALENDAR_LEAD_MINUTES] == 0
    stored = _parse_entity_input(_calendar_input(**{CONF_CALENDAR_LEAD_MINUTES: 1440.0}))
    assert stored[CONF_CALENDAR_LEAD_MINUTES] == CALENDAR_LEAD_MINUTES_MAX
    assert stored[CONF_RUN_WHILE] == []

    washer = _parse_entity_input(_calendar_input(**{CONF_ENTITY_ID: "binary_sensor.washer"}))
    assert CONF_CALENDAR_LEAD_MINUTES not in washer


@pytest.mark.parametrize("lead", [-1, CALENDAR_LEAD_MINUTES_MAX + 1, 2.5, "soon", float("nan"), None])
def test_calendar_lead_time_out_of_range_is_a_form_error(lead) -> None:
    cfg, errors = _entity_details_to_config(_calendar_input(), {CONF_CALENDAR_LEAD_MINUTES: lead}, None)
    assert cfg is None
    assert errors == {CONF_CALENDAR_LEAD_MINUTES: "invalid_calendar_lead_minutes"}


def test_calendar_form_offers_the_lead_time_with_its_default() -> None:
    defaults = _all_field_defaults(_details_schema("calendar.family", "countdown", {}))
    assert defaults[CONF_CALENDAR_LEAD_MINUTES] == DEFAULT_CALENDAR_LEAD_MINUTES
    stored = _all_field_defaults(_details_schema("calendar.family", "countdown", {CONF_CALENDAR_LEAD_MINUTES: 10}))
    assert stored[CONF_CALENDAR_LEAD_MINUTES] == 10
    assert CONF_CALENDAR_LEAD_MINUTES not in _flow_schema_keys(_details_schema("binary_sensor.washer", "countdown"))


def test_calendar_subtitles_are_stripped_and_stored_for_calendars_only() -> None:
    stored = _parse_entity_input(
        _calendar_input(
            **{CONF_CALENDAR_SUBTITLE_BEFORE: "  Starts soon ", CONF_CALENDAR_SUBTITLE_DURING: "In progress"}
        )
    )
    assert stored[CONF_CALENDAR_SUBTITLE_BEFORE] == "Starts soon"
    assert stored[CONF_CALENDAR_SUBTITLE_DURING] == "In progress"
    assert _parse_entity_input(_calendar_input())[CONF_CALENDAR_SUBTITLE_DURING] == ""
    washer = _parse_entity_input(
        _calendar_input(**{CONF_ENTITY_ID: "binary_sensor.washer", CONF_CALENDAR_SUBTITLE_DURING: "x"})
    )
    assert CONF_CALENDAR_SUBTITLE_DURING not in washer


@pytest.mark.parametrize("key", [CONF_CALENDAR_SUBTITLE_BEFORE, CONF_CALENDAR_SUBTITLE_DURING])
def test_calendar_subtitle_too_long_is_a_form_error(key) -> None:
    cfg, errors = _entity_details_to_config(_calendar_input(), {key: "x" * (CALENDAR_SUBTITLE_MAX + 1)}, None)
    assert cfg is None
    assert errors == {key: "invalid_calendar_subtitle"}


def test_calendar_subtitles_prefill_as_suggestions_so_clearing_sticks() -> None:
    stored = {CONF_CALENDAR_SUBTITLE_DURING: "In progress"}
    suggested = _suggested_values({"data_schema": _details_schema("calendar.family", "countdown", stored)})
    assert suggested[CONF_CALENDAR_SUBTITLE_DURING] == "In progress"
    assert suggested[CONF_CALENDAR_SUBTITLE_BEFORE] == ""


def test_remove_on_end_is_stored_and_prefilled() -> None:
    assert _parse_entity_input(_calendar_input())[CONF_REMOVE_ON_END] is False
    assert _parse_entity_input(_calendar_input(**{CONF_REMOVE_ON_END: True}))[CONF_REMOVE_ON_END] is True
    defaults = _all_field_defaults(_details_schema("binary_sensor.washer", "generic", {CONF_REMOVE_ON_END: True}))
    assert defaults[CONF_REMOVE_ON_END] is True


async def test_calendar_suggests_the_countdown_template(hass: HomeAssistant) -> None:
    assert _suggest_template(hass, "calendar.family") == "countdown"


async def test_flow_run_while_rows_store_states_as_a_list(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        details_overrides={CONF_RUN_WHILE: [{CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: "home, work"}]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    stored = next(iter(entry.subentries.values())).data
    assert stored[CONF_RUN_WHILE] == [{CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: ["home", "work"]}]


async def test_flow_invalid_run_while(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass, entry, details_overrides={CONF_RUN_WHILE: [{CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: ""}]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_RUN_WHILE: "invalid_run_while"}


async def test_flow_too_many_run_while(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    rows = [{CONF_ENTITY_ID: f"sensor.s{i}", CONF_RUN_WHILE_STATES: "on"} for i in range(RUN_WHILE_MAX + 1)]
    result = await _add_entity_subentry(hass, entry, details_overrides={CONF_RUN_WHILE: rows})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_RUN_WHILE: "too_many_run_while"}


async def test_flow_calendar_stores_the_lead_time(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        core_overrides={CONF_ENTITY_ID: "calendar.family"},
        template="countdown",
        details_overrides={CONF_CALENDAR_LEAD_MINUTES: 45},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert next(iter(entry.subentries.values())).data[CONF_CALENDAR_LEAD_MINUTES] == 45


async def test_flow_calendar_lead_time_out_of_range(hass: HomeAssistant) -> None:
    entry = _mock_entry()
    entry.add_to_hass(hass)
    result = await _add_entity_subentry(
        hass,
        entry,
        core_overrides={CONF_ENTITY_ID: "calendar.family"},
        template="countdown",
        details_overrides={CONF_CALENDAR_LEAD_MINUTES: CALENDAR_LEAD_MINUTES_MAX + 1},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_CALENDAR_LEAD_MINUTES: "invalid_calendar_lead_minutes"}


async def test_reconfigure_run_while_rehydrates_as_comma_strings(hass: HomeAssistant) -> None:
    stored_rows = [{CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: ["home", "work"]}]
    entry = _mock_entry(subentries_data=[_entity_subentry_data(**{CONF_RUN_WHILE: stored_rows})])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))

    result = await _reconfigure_to_details(hass, entry, subentry_id, "generic")
    rows = _all_field_defaults(result["data_schema"])[CONF_RUN_WHILE]
    assert rows == [{CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: "home, work"}]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_mock_details_input("generic", **{CONF_RUN_WHILE: rows})
    )
    assert result["type"] is FlowResultType.ABORT
    assert entry.subentries[subentry_id].data[CONF_RUN_WHILE] == stored_rows


def test_reconfigure_defaults_tolerate_old_and_hand_written_run_while() -> None:
    old = make_entity_config()
    del old[CONF_RUN_WHILE]
    assert _entity_reconfigure_defaults(old)[CONF_RUN_WHILE] == []
    messy = make_entity_config(**{CONF_RUN_WHILE: [{CONF_ENTITY_ID: _ME}, {CONF_ENTITY_ID: _ME, "states": "home"}]})
    assert _entity_reconfigure_defaults(messy)[CONF_RUN_WHILE] == [{CONF_ENTITY_ID: _ME, CONF_RUN_WHILE_STATES: "home"}]
