"""Tests for PushWard HA service registration and handlers."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pushward import async_remove_entry
from custom_components.pushward.api import (
    PushWardApiClient,
    PushWardApiError,
    PushWardAuthError,
    PushWardEmailPermissionError,
    PushWardForbiddenError,
    PushWardNotFoundError,
)
from custom_components.pushward.const import (
    CONF_E2E_KEY,
    CONF_INTEGRATION_KEY,
    CONF_SERVER_URL,
    CONF_STAT_ROWS,
    CONF_WIDGET_TEMPLATE,
    DEFAULT_SERVER_URL,
    DOMAIN,
    IMAGE_THUMBHASH_MAX,
    MAX_COMPACT_TRAILING_ICON_LEN,
    MAX_URL_LEN,
    SERVICE_TEMPLATES,
    SUBENTRY_TYPE_WIDGET,
    WIDGET_TEMPLATE_GAUGE,
    WIDGET_TEMPLATE_STAT_LIST,
    validate_tap_action_url,
)
from custom_components.pushward.e2e import E2EError, open_envelope
from custom_components.pushward.widget_manager import WidgetManager

from .conftest import (
    IMAGE_THUMBHASH,
    IMAGE_URL,
    async_setup_with_api,
    expected_thumbhash,
    make_mock_response,
    make_mock_session,
    make_quota_error,
    make_usage_payload,
    make_widget_config,
    patch_image_download,
    patch_image_fetch_failure,
    png_bytes,
)
from .server_contract import (
    assert_valid_activity_content,
    assert_valid_notification_receipt,
    assert_valid_notification_request,
)

MOCK_INTEGRATION_KEY = "test-key-123"


def _mock_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="PushWard",
        data={
            CONF_SERVER_URL: DEFAULT_SERVER_URL,
            CONF_INTEGRATION_KEY: MOCK_INTEGRATION_KEY,
        },
        version=2,
        unique_id=DOMAIN,
    )


def _mock_api() -> AsyncMock:
    """Create a mock API client with all methods."""
    api = AsyncMock()
    # async_setup_entry validates + seeds the usage coordinator via get_me.
    api.get_me = AsyncMock(return_value=make_usage_payload())
    api.create_activity = AsyncMock()
    api.update_activity = AsyncMock()
    api.delete_activity = AsyncMock()
    api.create_notification = AsyncMock()
    api.send_email = AsyncMock()
    api.delete_widget = AsyncMock()
    return api


async def _setup_entry(hass: HomeAssistant, mock_api: AsyncMock) -> MockConfigEntry:
    """Set up a config entry with a mocked API client."""
    entry = _mock_entry()
    await async_setup_with_api(hass, entry, mock_api)
    return entry


_BASE_SERVICES = (
    "update_activity",
    "create_activity",
    "end_activity",
    "delete_activity",
    "pause_timer",
    "send_notification",
    "send_email",
    "cancel_scheduled_notification",
    "list_scheduled_notifications",
    "cancel_notifications",
    "clear_notification",
    "mute",
    "unmute",
)


async def test_services_registered_on_setup(hass: HomeAssistant) -> None:
    """Services register at component setup and persist after an entry unloads.

    They are registered in async_setup (component lifetime), not per entry, so unloading
    the only entry must not remove them — automations keep validating against them.
    """
    api = _mock_api()
    entry = await _setup_entry(hass, api)

    for name in _BASE_SERVICES:
        assert hass.services.has_service(DOMAIN, name)

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    for name in _BASE_SERVICES:
        assert hass.services.has_service(DOMAIN, name)


async def test_service_update_activity(hass: HomeAssistant) -> None:
    """update_activity service calls api.update_activity with correct args."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "ha-washer", "state": "ongoing", "state_text": "Running", "progress": 0.5},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    call_args = api.update_activity.call_args[0]
    assert call_args[0] == "ha-washer"
    assert call_args[1] == "ongoing"
    content = call_args[2]
    assert content["state"] == "Running"  # state_text mapped to "state"
    assert content["progress"] == 0.5


async def test_service_create_activity(hass: HomeAssistant) -> None:
    """create_activity service calls api.create_activity."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "create_activity",
        {"slug": "ha-washer", "name": "Washer", "priority": 5},
        blocking=True,
    )

    api.create_activity.assert_awaited_once()
    call_kwargs = api.create_activity.call_args[1]
    assert call_kwargs["slug"] == "ha-washer"
    assert call_kwargs["name"] == "Washer"
    assert call_kwargs["priority"] == 5
    # TTLs omitted → None (server defaults)
    assert call_kwargs["ended_ttl"] is None
    assert call_kwargs["stale_ttl"] is None
    assert call_kwargs["dismissal_ttl"] is None


async def test_service_create_activity_with_ttls(hass: HomeAssistant) -> None:
    """create_activity service passes explicit TTLs when provided."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "create_activity",
        {
            "slug": "ha-washer",
            "name": "Washer",
            "priority": 1,
            "ended_ttl": 60,
            "stale_ttl": 120,
            "dismissal_ttl": 0,
        },
        blocking=True,
    )

    call_kwargs = api.create_activity.call_args[1]
    assert call_kwargs["ended_ttl"] == 60
    assert call_kwargs["stale_ttl"] == 120
    # 0 = immediate Lock Screen removal; must pass through, not be treated as unset.
    assert call_kwargs["dismissal_ttl"] == 0


async def test_service_create_activity_accepts_ttl_bounds(hass: HomeAssistant) -> None:
    """The exact bounds are accepted, so an off-by-one in vol.Range can't hide.

    The rejection test below only proves out-of-range fails; without this an
    accidental max=14399 would pass the whole suite.
    """
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "create_activity",
        {
            "slug": "ha-bounds",
            "name": "Bounds",
            "dismissal_ttl": 14400,
            "ended_ttl": 1,
            "stale_ttl": 2592000,
        },
        blocking=True,
    )

    call_kwargs = api.create_activity.call_args[1]
    assert call_kwargs["dismissal_ttl"] == 14400
    assert call_kwargs["ended_ttl"] == 1
    assert call_kwargs["stale_ttl"] == 2592000


async def test_service_create_activity_rejects_out_of_range_dismissal_ttl(
    hass: HomeAssistant,
) -> None:
    """dismissal_ttl outside the server's 0-14400 bound is rejected by the schema.

    services.yaml's number selector only constrains the UI; automations, scripts and
    REST callers hit the schema directly.
    """
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad in (-1, 14401):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "create_activity",
                {"slug": "ha-washer", "name": "Washer", "dismissal_ttl": bad},
                blocking=True,
            )
        api.create_activity.assert_not_awaited()


async def test_service_end_activity(hass: HomeAssistant) -> None:
    """end_activity service calls api.update_activity with ENDED state."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "end_activity",
        {"slug": "ha-washer", "completion_message": "Wash Done"},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    call_args = api.update_activity.call_args[0]
    assert call_args[0] == "ha-washer"
    assert call_args[1] == "ended"
    assert call_args[2]["completion_message"] == "Wash Done"


async def test_service_delete_activity(hass: HomeAssistant) -> None:
    """delete_activity service calls api.delete_activity."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "delete_activity",
        {"slug": "ha-washer"},
        blocking=True,
    )

    api.delete_activity.assert_awaited_once_with("ha-washer")


# --- Setup health check tests ---


async def test_setup_auth_error_triggers_reauth(hass: HomeAssistant) -> None:
    """Auth error during setup puts entry in SETUP_ERROR and starts reauth.

    Setup validates the key via the usage coordinator's first refresh
    (GET /auth/me), so the failure is injected through get_me.
    """
    api = _mock_api()
    api.get_me = AsyncMock(side_effect=PushWardAuthError("bad key", status_code=401))

    entry = _mock_entry()
    entry.add_to_hass(hass)

    with patch("custom_components.pushward.PushWardApiClient", return_value=api):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(
        flow["context"]["source"] == "reauth" for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    )


async def test_setup_connection_error_retries(hass: HomeAssistant) -> None:
    """Connection error during setup puts entry in SETUP_RETRY."""
    api = _mock_api()
    api.get_me = AsyncMock(side_effect=PushWardApiError("timeout"))

    entry = _mock_entry()
    entry.add_to_hass(hass)

    with patch("custom_components.pushward.PushWardApiClient", return_value=api):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY


# --- send_notification service tests ---


async def test_service_send_notification(hass: HomeAssistant) -> None:
    """send_notification service calls api.create_notification with required fields."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Door Opened", "body": "The front door was opened."},
        blocking=True,
    )

    api.create_notification.assert_awaited_once()
    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["title"] == "Door Opened"
    assert call_kwargs["body"] == "The front door was opened."
    assert call_kwargs["push"] is True


async def test_service_send_notification_send_at_schedules(hass: HomeAssistant) -> None:
    """send_at routes to schedule_notification (UTC) and returns the schedule id."""
    api = _mock_api()
    api.create_notification = AsyncMock(return_value={"id": 42, "send_at": "2026-10-01T16:00:00Z"})
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Bins", "body": "Tonight", "send_at": "2026-10-01T18:00:00+02:00", "source": "home"},
        blocking=True,
        return_response=True,
    )

    api.create_notification.assert_awaited_once()
    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["send_at"] == datetime(2026, 10, 1, 16, 0, tzinfo=UTC)
    assert call_kwargs["title"] == "Bins"
    assert call_kwargs["source"] == "home"
    assert call_kwargs["push"] is True
    assert call_kwargs["recurrence"] is None
    assert response == {"scheduled_notification_id": 42, "send_at": "2026-10-01T16:00:00Z", "recurrence": None}


async def test_service_send_notification_naive_send_at_uses_ha_time_zone(hass: HomeAssistant) -> None:
    """A send_at without an offset (the UI datetime picker) is Home Assistant local time."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Bins", "body": "Tonight", "send_at": "2026-10-01 18:00:00"},
        blocking=True,
    )

    assert api.create_notification.call_args[1]["send_at"] == datetime(2026, 10, 1, 16, 0, tzinfo=UTC)


async def test_service_send_notification_response_for_immediate_send(hass: HomeAssistant) -> None:
    """Without send_at, the optional response carries the created notification id."""
    api = _mock_api()
    api.create_notification = AsyncMock(return_value={"id": 991, "title": "t"})
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "t", "body": "b"},
        blocking=True,
        return_response=True,
    )

    assert response == {"notification_id": 991, "answerable": False}


async def test_service_send_notification_response_says_answerable(hass: HomeAssistant) -> None:
    """A url-less action makes the server record the answer; the response passes that on."""
    api = _mock_api()
    api.create_notification = AsyncMock(return_value={"id": 991, "answerable": True})
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Garage open", "body": "Close it?", "actions": [{"id": "close", "title": "Close"}]},
        blocking=True,
        return_response=True,
    )

    assert api.create_notification.call_args[1]["actions"] == [{"id": "close", "title": "Close"}]
    assert response == {"notification_id": 991, "answerable": True}


async def test_service_send_notification_recurrence_defaults_to_ha_time_zone(hass: HomeAssistant) -> None:
    """recurrence without a timezone is evaluated in Home Assistant's; send_at stays optional."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    api = _mock_api()
    recurrence_echo = {"cron": "0 8 * * 1-5", "timezone": "Europe/Warsaw"}
    api.create_notification = AsyncMock(
        return_value={"id": 6, "send_at": "2026-09-29T06:00:00Z", "recurrence": recurrence_echo}
    )
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Standup", "body": "In 10 minutes", "recurrence": {"cron": "0 8 * * 1-5"}},
        blocking=True,
        return_response=True,
    )

    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["send_at"] is None
    assert call_kwargs["recurrence"] == {"cron": "0 8 * * 1-5", "timezone": "Europe/Warsaw"}
    assert response == {
        "scheduled_notification_id": 6,
        "send_at": "2026-09-29T06:00:00Z",
        "recurrence": recurrence_echo,
    }


async def test_service_send_notification_recurrence_keeps_explicit_zone_and_until(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("Europe/Warsaw")
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "t",
            "body": "b",
            "recurrence": {"cron": "@daily", "timezone": "America/New_York", "until": "2026-12-31 20:00:00"},
        },
        blocking=True,
    )

    recurrence = api.create_notification.call_args[1]["recurrence"]
    assert recurrence["timezone"] == "America/New_York"
    # A naive until is read in Home Assistant's time zone, like send_at.
    assert recurrence["until"] == datetime(2026, 12, 31, 19, 0, tzinfo=UTC)


async def test_service_send_notification_rejects_bad_recurrence(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad in (
        {"timezone": "UTC"},  # cron is required
        {"cron": "@daily", "until": "2026-12-31T00:00:00+00:00", "count": 3},  # until xor count
        {"cron": "@daily", "timezone": "Mars/Olympus"},
        {"cron": "@daily", "count": 0},
        {"cron": "@daily", "count": 1001},
    ):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(
                DOMAIN,
                "send_notification",
                {"title": "t", "body": "b", "recurrence": bad},
                blocking=True,
            )
    api.create_notification.assert_not_awaited()


async def test_service_send_notification_surfaces_an_encryption_failure(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.create_notification = AsyncMock(side_effect=E2EError("the notification is too long to encrypt"))
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(DOMAIN, "send_notification", {"title": "t", "body": "x" * 3000}, blocking=True)
    assert exc_info.value.translation_key == "e2e_seal_failed"
    assert exc_info.value.translation_placeholders == {"error": "the notification is too long to encrypt"}


_RECEIPT = {
    "notification_id": 991,
    "status": "active",
    "repeat_seconds": 60,
    "expires_at": "2026-10-07T13:00:00Z",
    "repeats_sent": 0,
    "tags": ["garage"],
    "created_at": "2026-10-07T12:00:00Z",
}


async def test_service_send_notification_acknowledge_true_asks_for_the_defaults(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.create_notification = AsyncMock(return_value={"id": 991, "answerable": True, "receipt": _RECEIPT})
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "Garage",
            "body": "Still open",
            "acknowledge": True,
            "tags": ["garage", "doors", "garage"],
            "callback_url": "https://hooks.nabu.casa/abc123",
        },
        blocking=True,
        return_response=True,
    )

    kwargs = api.create_notification.call_args.kwargs
    assert kwargs["acknowledge"] == {}
    assert kwargs["tags"] == ["garage", "doors"]
    assert kwargs["callback_url"] == "https://hooks.nabu.casa/abc123"
    assert response == {"notification_id": 991, "answerable": True, "receipt": _RECEIPT}
    assert_valid_notification_receipt(response["receipt"])


async def test_service_send_notification_reports_an_acknowledge_sent_without_repeats(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.create_notification = AsyncMock(
        return_value={"id": 992, "answerable": True, "acknowledge_refused": "receipt_limit"}
    )
    await _setup_entry(hass, api)

    data = {"title": "Water leak", "body": "Kitchen sink", "acknowledge": True}
    response = await hass.services.async_call(DOMAIN, "send_notification", data, blocking=True, return_response=True)
    await hass.services.async_call(DOMAIN, "send_notification", data, blocking=True)

    assert response == {"notification_id": 992, "answerable": True, "acknowledge_refused": "receipt_limit"}
    assert api.create_notification.await_count == 2


async def test_service_send_notification_acknowledge_options_and_a_single_tag(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "Leak",
            "body": "Kitchen",
            "acknowledge": {"repeat_seconds": "120", "expire_seconds": 10800, "action_title": "On it"},
            "tags": "leak",
        },
        blocking=True,
    )

    kwargs = api.create_notification.call_args.kwargs
    assert kwargs["acknowledge"] == {"repeat_seconds": 120, "expire_seconds": 10800, "action_title": "On it"}
    assert kwargs["tags"] == ["leak"]


async def test_service_send_notification_acknowledge_false_sends_none(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN, "send_notification", {"title": "t", "body": "b", "acknowledge": False, "tags": []}, blocking=True
    )

    kwargs = api.create_notification.call_args.kwargs
    assert "acknowledge" not in kwargs
    assert "tags" not in kwargs


_LINK = {"id": "open", "title": "Open", "url": "https://example.com"}


@pytest.mark.parametrize(
    "extra",
    [
        {"tags": ["garage"]},
        {"callback_url": "https://hooks.example.com/x"},
        {"acknowledge": {"repeat_seconds": 29}},
        {"acknowledge": {"repeat_seconds": 3601}},
        {"acknowledge": {"expire_seconds": 59}},
        {"acknowledge": {"expire_seconds": 10801}},
        {"acknowledge": {"action_title": ""}},
        {"acknowledge": {"action_title": "a" * 65}},
        {"acknowledge": {"repeat": 60}},
        {"acknowledge": "yes please"},
        {"acknowledge": True, "push": False},
        {"acknowledge": True, "level": "passive"},
        {"acknowledge": True, "actions": [{"id": "pw_ack", "title": "Mine"}]},
        {"acknowledge": True, "actions": [_LINK] * 10},
        {"acknowledge": True, "tags": [f"t{i}" for i in range(11)]},
        {"acknowledge": True, "tags": ["two words"]},
        {"acknowledge": True, "tags": ["x" * 65]},
        {"acknowledge": True, "callback_url": "http://hooks.example.com/x"},
        {"acknowledge": True, "callback_url": "https://192.168.1.10:8123/api/webhook/x"},
        {"acknowledge": True, "callback_url": "https://homeassistant.local:8123/api/webhook/x"},
        {"acknowledge": True, "callback_url": "https://homeassistant:8123/api/webhook/x"},
        {"acknowledge": True, "callback_url": "https://user:pass@hooks.example.com/x"},
    ],
)
async def test_service_send_notification_refuses_bad_acknowledge_fields(hass: HomeAssistant, extra: dict) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "send_notification", {"title": "t", "body": "b", **extra}, blocking=True)
    api.create_notification.assert_not_awaited()


async def test_service_send_notification_acknowledge_with_ten_actions_needs_an_answerable_one(
    hass: HomeAssistant,
) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "t", "body": "b", "acknowledge": True, "actions": [_LINK] * 9 + [{"id": "ok", "title": "OK"}]},
        blocking=True,
    )
    api.create_notification.assert_awaited_once()


async def test_service_cancel_notifications_by_tag(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.cancel_notification_receipts_by_tag = AsyncMock(return_value=2)
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN, "cancel_notifications", {"tag": "garage"}, blocking=True, return_response=True
    )

    api.cancel_notification_receipts_by_tag.assert_awaited_once_with("garage")
    assert response == {"canceled": 2}


async def test_service_cancel_notifications_by_id(hass: HomeAssistant) -> None:
    api = _mock_api()
    canceled = {**_RECEIPT, "status": "canceled", "canceled_at": "2026-10-07T12:02:00Z", "cancel_reason": "api"}
    api.cancel_notification_receipt = AsyncMock(return_value=canceled)
    await _setup_entry(hass, api)

    await hass.services.async_call(DOMAIN, "cancel_notifications", {"notification_id": "991"}, blocking=True)
    response = await hass.services.async_call(
        DOMAIN, "cancel_notifications", {"notification_id": 991}, blocking=True, return_response=True
    )

    assert api.cancel_notification_receipt.await_args_list[0].args == (991,)
    assert response == {"receipt": canceled}
    assert_valid_notification_receipt(response["receipt"])


async def test_service_cancel_notifications_without_a_receipt(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.cancel_notification_receipt = AsyncMock(side_effect=PushWardNotFoundError("404", status_code=404))
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(DOMAIN, "cancel_notifications", {"notification_id": 991}, blocking=True)
    assert exc_info.value.translation_key == "receipt_not_found"
    assert exc_info.value.translation_placeholders == {"notification_id": "991"}


@pytest.mark.parametrize(
    ("status", "code", "translation_key"),
    [
        (409, "notification_receipt.limit_exceeded", "receipt_limit_exceeded"),
        (422, "notification_receipt.disabled", "receipts_disabled"),
        (422, "notification.encryption_unavailable", "e2e_unavailable"),
        (422, "notification.encrypted_too_large", "e2e_too_large"),
    ],
)
async def test_service_send_notification_translates_refusals_the_user_can_act_on(
    hass: HomeAssistant, status: int, code: str, translation_key: str
) -> None:
    api = _mock_api()
    api.create_notification = AsyncMock(side_effect=PushWardApiError("refused", status_code=status, code=code))
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(
            DOMAIN, "send_notification", {"title": "t", "body": "b", "acknowledge": True}, blocking=True
        )
    assert exc_info.value.translation_key == translation_key
    en = json.loads((Path(__file__).parents[1] / "custom_components/pushward/translations/en.json").read_text())
    assert en["exceptions"][translation_key]["message"]


async def test_service_send_notification_other_refusals_keep_the_server_message(hass: HomeAssistant) -> None:
    api = _mock_api()
    refused = PushWardApiError("POST /notifications failed (400): bad", status_code=400, code="notification.invalid")
    api.create_notification = AsyncMock(side_effect=refused)
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="failed \\(400\\): bad") as exc_info:
        await hass.services.async_call(DOMAIN, "send_notification", {"title": "t", "body": "b"}, blocking=True)
    assert not isinstance(exc_info.value, ServiceValidationError)


# --- clear_notification and snooze ---


async def test_service_clear_notification_retracts_the_collapse_id(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.retract_notifications = AsyncMock(return_value=3)
    await _setup_entry(hass, api)

    await hass.services.async_call(DOMAIN, "clear_notification", {"collapse_id": "garage-door"}, blocking=True)
    response = await hass.services.async_call(
        DOMAIN, "clear_notification", {"collapse_id": "garage-door"}, blocking=True, return_response=True
    )

    assert api.retract_notifications.await_args_list[0].args == ("garage-door",)
    assert response == {"devices": 3}


@pytest.mark.parametrize("data", [{}, {"collapse_id": ""}, {"collapse_id": "x" * 65}])
async def test_service_clear_notification_needs_a_collapse_id(hass: HomeAssistant, data: dict) -> None:
    api = _mock_api()
    api.retract_notifications = AsyncMock()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "clear_notification", data, blocking=True)
    api.retract_notifications.assert_not_awaited()


async def test_service_clear_notification_surfaces_a_refusal(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.retract_notifications = AsyncMock(side_effect=PushWardForbiddenError("no send permission", status_code=403))
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError, match="no send permission"):
        await hass.services.async_call(DOMAIN, "clear_notification", {"collapse_id": "garage"}, blocking=True)


@pytest.mark.parametrize(
    ("snooze", "expected"),
    [
        ([15, 60], [15, 60]),
        (["5", "1440"], [5, 1440]),  # the UI field sends strings
        (30, [30]),
        ([1, 2, 3], [1, 2, 3]),
    ],
)
async def test_service_send_notification_passes_snooze(hass: HomeAssistant, snooze, expected) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN, "send_notification", {"title": "Washer", "body": "Done", "snooze": snooze}, blocking=True
    )

    assert api.create_notification.call_args[1]["snooze"] == expected


async def test_service_send_notification_an_empty_snooze_is_left_out(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN, "send_notification", {"title": "t", "body": "b", "snooze": []}, blocking=True
    )

    assert "snooze" not in api.create_notification.call_args[1]


@pytest.mark.parametrize(
    "extra",
    [
        {"snooze": [0]},
        {"snooze": [1441]},
        {"snooze": [15, 15]},
        {"snooze": [5, 10, 15, 30]},
        {"snooze": ["soon"]},
        {"snooze": [15], "acknowledge": True},
        {"snooze": [15], "acknowledge": {"repeat_seconds": 60}},
        {"snooze": [5, 10, 15], "actions": [_LINK] * 8},
    ],
)
async def test_service_send_notification_refuses_bad_snooze(hass: HomeAssistant, extra: dict) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "send_notification", {"title": "t", "body": "b", **extra}, blocking=True)
    api.create_notification.assert_not_awaited()


async def test_service_send_notification_snooze_with_acknowledge_false_is_fine(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "t", "body": "b", "snooze": [10], "acknowledge": False, "actions": [_LINK] * 9},
        blocking=True,
    )

    kwargs = api.create_notification.call_args[1]
    assert kwargs["snooze"] == [10]
    assert "acknowledge" not in kwargs


@pytest.mark.parametrize("extra", [{"send_at": "2026-10-01T18:00:00+02:00"}, {"recurrence": {"cron": "0 8 * * 1-5"}}])
async def test_service_send_notification_keeps_snooze_on_scheduled_sends(hass: HomeAssistant, extra: dict) -> None:
    api = _mock_api()
    api.create_notification = AsyncMock(return_value={"id": 42, "send_at": "2026-10-01T16:00:00Z"})
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN, "send_notification", {"title": "Bins", "body": "Tonight", "snooze": [60], **extra}, blocking=True
    )

    assert api.create_notification.call_args[1]["snooze"] == [60]


# --- open_url_on_tap ---


@pytest.mark.parametrize("value", [True, "on"])
async def test_service_send_notification_passes_open_url_on_tap(hass: HomeAssistant, value) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Door", "body": "Opened", "url": "https://example.com/door", "open_url_on_tap": value},
        blocking=True,
    )

    kwargs = api.create_notification.call_args[1]
    assert kwargs["open_url_on_tap"] is True
    assert kwargs["url"] == "https://example.com/door"


@pytest.mark.parametrize("extra", [{}, {"open_url_on_tap": False}])
async def test_service_send_notification_leaves_open_url_on_tap_out_unless_true(hass: HomeAssistant, extra) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Door", "body": "Opened", "url": "https://example.com/door", **extra},
        blocking=True,
    )

    assert "open_url_on_tap" not in api.create_notification.call_args[1]


async def test_service_send_notification_refuses_open_url_on_tap_without_url(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid, match="open_url_on_tap requires url"):
        await hass.services.async_call(
            DOMAIN, "send_notification", {"title": "t", "body": "b", "open_url_on_tap": True}, blocking=True
        )
    api.create_notification.assert_not_awaited()


# --- the answer stream's wiring ---


async def test_entry_setup_listens_for_answerable_sends_and_unload_stops(hass: HomeAssistant) -> None:
    api = _mock_api()
    entry = await _setup_entry(hass, api)

    stream = hass.data[DOMAIN][entry.entry_id]["answer_stream"]
    assert api.on_answerable_send == stream.async_track_send
    assert api.on_schedule_canceled == stream.async_schedule_canceled
    assert not stream.running

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert api.on_answerable_send is None
    assert api.on_schedule_canceled is None


async def test_entry_removal_deletes_the_answer_store(hass: HomeAssistant, hass_storage) -> None:
    api = _mock_api()
    entry = await _setup_entry(hass, api)
    store_key = f"{DOMAIN}.answers.{entry.entry_id}"
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert store_key in hass_storage

    with patch("custom_components.pushward.PushWardApiClient", return_value=api):
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()

    assert store_key not in hass_storage


@pytest.mark.parametrize("data", [{}, {"tag": "a", "notification_id": 1}, {"tag": "two words"}, {"notification_id": 0}])
async def test_service_cancel_notifications_needs_one_target(hass: HomeAssistant, data: dict) -> None:
    api = _mock_api()
    api.cancel_notification_receipt = AsyncMock()
    api.cancel_notification_receipts_by_tag = AsyncMock()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "cancel_notifications", data, blocking=True)
    api.cancel_notification_receipt.assert_not_awaited()
    api.cancel_notification_receipts_by_tag.assert_not_awaited()


async def test_service_get_notification_answer(hass: HomeAssistant) -> None:
    api = _mock_api()
    answer = {
        "answered": True,
        "notification_id": 991,
        "status": "answered",
        "action_id": "close",
        "text": None,
        "answered_at": "2026-09-28T12:00:00Z",
    }
    api.wait_for_notification_answer = AsyncMock(return_value=answer)
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN,
        "get_notification_answer",
        {"notification_id": "991"},
        blocking=True,
        return_response=True,
    )

    api.wait_for_notification_answer.assert_awaited_once_with(991, 300)
    assert response == answer


async def test_service_get_notification_answer_timeout_bounds(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.wait_for_notification_answer = AsyncMock(return_value={"answered": False})
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "get_notification_answer",
        {"notification_id": 991, "timeout": 0},
        blocking=True,
        return_response=True,
    )
    api.wait_for_notification_answer.assert_awaited_once_with(991, 0)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "get_notification_answer",
            {"notification_id": 991, "timeout": 86401},
            blocking=True,
            return_response=True,
        )


async def test_service_get_notification_answer_not_found_is_user_facing(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.wait_for_notification_answer = AsyncMock(side_effect=PushWardNotFoundError("404", status_code=404))
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError, match="no answer to read"):
        await hass.services.async_call(
            DOMAIN,
            "get_notification_answer",
            {"notification_id": 991},
            blocking=True,
            return_response=True,
        )


async def test_service_send_notification_rejects_bad_send_at(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {"title": "t", "body": "b", "send_at": "next tuesday"},
            blocking=True,
        )


async def test_service_cancel_scheduled_notification(hass: HomeAssistant) -> None:
    api = _mock_api()
    api.cancel_scheduled_notification = AsyncMock()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "cancel_scheduled_notification",
        {"scheduled_notification_id": "42"},
        blocking=True,
    )

    api.cancel_scheduled_notification.assert_awaited_once_with(42)


async def test_service_list_scheduled_notifications(hass: HomeAssistant) -> None:
    api = _mock_api()
    items = [{"id": 3, "status": "scheduled", "send_at": "2026-10-01T16:00:00Z", "title": "t", "body": "b"}]
    api.list_scheduled_notifications = AsyncMock(return_value=items)
    await _setup_entry(hass, api)

    response = await hass.services.async_call(
        DOMAIN,
        "list_scheduled_notifications",
        {},
        blocking=True,
        return_response=True,
    )

    api.list_scheduled_notifications.assert_awaited_once_with("scheduled")
    assert response == {"scheduled_notifications": items}


async def test_service_schedule_limit_surfaces_server_message(hass: HomeAssistant) -> None:
    """The server's 409 (25 pending) reaches the user as a HomeAssistantError."""
    api = _mock_api()
    api.create_notification = AsyncMock(
        side_effect=PushWardApiError(
            "POST /notifications/scheduled failed (409): scheduled notification limit reached (max 25 pending)",
            status_code=409,
        )
    )
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="limit reached"):
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {"title": "t", "body": "b", "send_at": "2099-01-01T00:00:00+00:00"},
            blocking=True,
        )


async def test_service_send_notification_all_fields(hass: HomeAssistant) -> None:
    """send_notification service passes all optional fields.

    The `volume` field is asserted here for backward compatibility — the
    Python service schema accepts it and forwards it to the server so existing
    automation YAMLs keep working. The UI selector may or may not surface
    `volume`; the schema is the authoritative contract.
    """
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "Alert",
            "body": "Motion detected",
            "subtitle": "Front Yard",
            "level": "time-sensitive",
            "volume": 0.8,
            "thread_id": "security",
            "collapse_id": "motion-front",
            "source": "home-assistant",
            "source_display_name": "Home Assistant",
            "activity_slug": "ha-motion",
            "push": False,
        },
        blocking=True,
    )

    api.create_notification.assert_awaited_once()
    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["title"] == "Alert"
    assert call_kwargs["body"] == "Motion detected"
    assert call_kwargs["subtitle"] == "Front Yard"
    assert call_kwargs["level"] == "time-sensitive"
    assert call_kwargs["volume"] == 0.8
    assert call_kwargs["thread_id"] == "security"
    assert call_kwargs["collapse_id"] == "motion-front"
    assert call_kwargs["source"] == "home-assistant"
    assert call_kwargs["source_display_name"] == "Home Assistant"
    assert call_kwargs["activity_slug"] == "ha-motion"
    assert call_kwargs["push"] is False


async def test_service_send_notification_push_defaults_true(hass: HomeAssistant) -> None:
    """send_notification defaults push to true when not specified."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Test", "body": "Hello"},
        blocking=True,
    )

    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["push"] is True


async def test_service_send_notification_level_critical_backward_compat(
    hass: HomeAssistant,
) -> None:
    """Automation YAMLs with level: critical must continue to validate and
    forward. `critical` is retained in NOTIFICATION_LEVELS for backward
    compatibility even though the UI selector no longer offers it; the server
    handles downgrade when required.
    """
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Alert", "body": "Motion", "level": "critical"},
        blocking=True,
    )

    api.create_notification.assert_awaited_once()
    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["level"] == "critical"


# --- send_email service tests ---


async def test_service_send_email(hass: HomeAssistant) -> None:
    """send_email maps `body` -> text_body and forwards to/subject."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_email",
        {"to": "alerts@example.com", "subject": "Deploy done", "body": "Deployment succeeded."},
        blocking=True,
    )

    api.send_email.assert_awaited_once()
    call_kwargs = api.send_email.call_args[1]
    assert call_kwargs["to"] == "alerts@example.com"
    assert call_kwargs["subject"] == "Deploy done"
    assert call_kwargs["text_body"] == "Deployment succeeded."
    assert call_kwargs["html_body"] is None


async def test_service_send_email_html_only(hass: HomeAssistant) -> None:
    """send_email accepts an html_body without a plain-text body."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_email",
        {"to": "alerts@example.com", "subject": "Report", "html_body": "<p>Hi</p>"},
        blocking=True,
    )

    call_kwargs = api.send_email.call_args[1]
    assert call_kwargs["html_body"] == "<p>Hi</p>"
    assert call_kwargs["text_body"] is None


async def test_service_send_email_both_bodies(hass: HomeAssistant) -> None:
    """send_email forwards both bodies when given, mapping `body` -> text_body."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_email",
        {"to": "alerts@example.com", "subject": "Report", "body": "plain", "html_body": "<p>Hi</p>"},
        blocking=True,
    )

    call_kwargs = api.send_email.call_args[1]
    assert call_kwargs["text_body"] == "plain"
    assert call_kwargs["html_body"] == "<p>Hi</p>"


async def test_service_send_email_requires_a_body(hass: HomeAssistant) -> None:
    """Omitting both body and html_body fails schema validation."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "send_email",
            {"to": "alerts@example.com", "subject": "Empty"},
            blocking=True,
        )
    api.send_email.assert_not_awaited()


async def test_service_send_email_rejects_empty_bodies(hass: HomeAssistant) -> None:
    """An empty-string body is treated as absent — sending only `body: ""` fails."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "send_email",
            {"to": "alerts@example.com", "subject": "Empty", "body": ""},
            blocking=True,
        )
    api.send_email.assert_not_awaited()


async def test_service_send_email_drops_empty_text_body(hass: HomeAssistant) -> None:
    """An empty `body` alongside a valid html_body is coerced to None, not "" ."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_email",
        {"to": "alerts@example.com", "subject": "Report", "body": "", "html_body": "<p>Hi</p>"},
        blocking=True,
    )

    call_kwargs = api.send_email.call_args[1]
    assert call_kwargs["text_body"] is None
    assert call_kwargs["html_body"] == "<p>Hi</p>"


async def test_service_send_email_rejects_invalid_to(hass: HomeAssistant) -> None:
    """A malformed recipient address is rejected client-side."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "send_email",
            {"to": "not-an-email", "subject": "Hi", "body": "x"},
            blocking=True,
        )
    api.send_email.assert_not_awaited()


async def test_service_send_email_rejects_subject_with_line_breaks(hass: HomeAssistant) -> None:
    """CR/LF in the subject is rejected (email header-injection guard)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "send_email",
            {"to": "alerts@example.com", "subject": "Hi\r\nBcc: evil@example.com", "body": "x"},
            blocking=True,
        )
    api.send_email.assert_not_awaited()


async def test_service_send_email_permission_error_becomes_validation_error(hass: HomeAssistant) -> None:
    """A 403 from the API surfaces as a clean ServiceValidationError, not a raw exception."""
    api = _mock_api()
    api.send_email = AsyncMock(
        side_effect=PushWardEmailPermissionError(
            "recipient is not a verified address for this account", status_code=403
        )
    )
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError, match="verified address"):
        await hass.services.async_call(
            DOMAIN,
            "send_email",
            {"to": "alerts@example.com", "subject": "Hi", "body": "x"},
            blocking=True,
        )


async def test_service_quota_exhausted_becomes_validation_error(hass: HomeAssistant) -> None:
    """A spent quota is user-actionable (wait or upgrade), so it is a ServiceValidationError."""
    api = _mock_api()
    api.create_notification = AsyncMock(side_effect=make_quota_error("notifications", used=500, limit=500))
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError, match="notifications quota exhausted"):
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {"title": "Hi", "body": "there"},
            blocking=True,
        )


# --- update_activity new field tests ---


async def test_update_activity_service_passes_sound_top_level(hass: HomeAssistant) -> None:
    """sound is passed as a kwarg to api.update_activity, not in content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "template": "generic", "sound": "chime"},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    call_kwargs = api.update_activity.call_args.kwargs
    assert call_kwargs.get("sound") == "chime"
    content = api.update_activity.call_args[0][2]
    assert "sound" not in content


async def test_update_activity_service_passes_priority_top_level(hass: HomeAssistant) -> None:
    """priority is passed as a kwarg, not embedded in content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "priority": 7},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    call_kwargs = api.update_activity.call_args.kwargs
    assert call_kwargs.get("priority") == 7
    content = api.update_activity.call_args[0][2]
    assert "priority" not in content


@pytest.mark.parametrize("service", ["update_activity_generic", "update_activity_board", "update_activity"])
@pytest.mark.parametrize(
    "label", [pytest.param("WASH", id="ascii_4"), pytest.param("\u6d17\u8863\u6a5f\u4e2d", id="cjk_4_codepoints")]
)
async def test_update_activity_compact_label_lands_in_content(hass: HomeAssistant, service: str, label: str) -> None:
    """compact_label rides the content dict on the universal, the lean board/log and the alias schemas."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        service,
        {"slug": "x", "state": "ongoing", "compact_label": label},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["compact_label"] == label


@pytest.mark.parametrize("raw, sent", [(" WA ", "WA"), ("ABCD ", "ABCD"), ("   ", "")])
async def test_update_activity_compact_label_trimmed_and_clearable(hass: HomeAssistant, raw: str, sent: str) -> None:
    """Whitespace is trimmed before the cap, and a blank value ships as "" to clear the label."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {"slug": "x", "state": "ongoing", "compact_label": raw},
        blocking=True,
    )

    assert api.update_activity.call_args[0][2]["compact_label"] == sent


@pytest.mark.parametrize("service", ["update_activity_generic", "update_activity_board", "update_activity"])
async def test_update_activity_compact_label_over_cap_rejected(hass: HomeAssistant, service: str) -> None:
    """A fifth character fails the schema inline, like severity_label, instead of a server 422."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            service,
            {"slug": "x", "state": "ongoing", "compact_label": "WASHX"},
            blocking=True,
        )
    api.update_activity.assert_not_called()


# What an action requires besides slug and state, so a call meant for the shared
# fields still passes the template's own schema.
_REQUIRED_FIELDS = {"code": {"code": "482913"}}


@pytest.mark.parametrize("service", [*(f"update_activity_{t}" for t in SERVICE_TEMPLATES), "update_activity"])
async def test_update_activity_compact_trailing_fields_land_in_content(hass: HomeAssistant, service: str) -> None:
    """Both trailing ear fields ride content on every template, the lean schema and the alias included."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        service,
        {
            **_REQUIRED_FIELDS.get(service.removeprefix("update_activity_"), {}),
            "slug": "x",
            "state": "ongoing",
            "compact_label": "A359",
            "compact_trailing_label": "TKOF",
            "compact_trailing_icon": "mdi:airplane-takeoff",
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["compact_trailing_label"] == "TKOF"
    assert content["compact_trailing_icon"] == "mdi:airplane-takeoff"


@pytest.mark.parametrize(
    "field, raw, sent",
    [
        ("compact_trailing_label", " GA ", "GA"),
        ("compact_trailing_label", "TKOF ", "TKOF"),
        ("compact_trailing_label", "   ", ""),
        ("compact_trailing_icon", " airplane.departure ", "airplane.departure"),
        ("compact_trailing_icon", "mdi:airplane-takeoff", "mdi:airplane-takeoff"),
        ("compact_trailing_icon", "arrow.up_right:2-x", "arrow.up_right:2-x"),
        ("compact_trailing_icon", "", ""),
    ],
)
async def test_update_activity_compact_trailing_fields_trimmed_and_clearable(
    hass: HomeAssistant, field: str, raw: str, sent: str
) -> None:
    """Trimmed before the cap; a blank value ships as "" so the ear goes back to the template default."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_steps",
        {"slug": "x", "state": "ongoing", field: raw},
        blocking=True,
    )

    assert api.update_activity.call_args[0][2][field] == sent


@pytest.mark.parametrize("service", ["update_activity_generic", "update_activity_board", "update_activity"])
@pytest.mark.parametrize(
    "field, value",
    [
        pytest.param("compact_trailing_label", "TKOFF", id="label_over_cap"),
        pytest.param("compact_trailing_icon", "i" * (MAX_COMPACT_TRAILING_ICON_LEN + 1), id="icon_over_cap"),
        pytest.param("compact_trailing_icon", "mdi:air plane", id="icon_space"),
        pytest.param("compact_trailing_icon", "&", id="icon_ampersand"),
        pytest.param("compact_trailing_icon", "\U0001f6eb", id="icon_emoji"),
    ],
)
async def test_update_activity_compact_trailing_over_cap_rejected(
    hass: HomeAssistant, service: str, field: str, value: str
) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            service,
            {"slug": "x", "state": "ongoing", field: value},
            blocking=True,
        )
    api.update_activity.assert_not_called()


async def test_update_activity_service_rejects_invalid_sound(hass: HomeAssistant) -> None:
    """Invalid sound value is rejected by the service schema."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity",
            {"slug": "x", "state": "ongoing", "sound": "badvalue"},
            blocking=True,
        )


async def test_update_activity_service_rejects_priority_out_of_range(hass: HomeAssistant) -> None:
    """Priority > 10 is rejected by the service schema."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity",
            {"slug": "x", "state": "ongoing", "priority": 11},
            blocking=True,
        )


async def test_update_activity_service_accepts_background_and_text_color(hass: HomeAssistant) -> None:
    """background_color and text_color appear in content dict passed to api."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "background_color": "#123456", "text_color": "red"},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    content = api.update_activity.call_args[0][2]
    assert content["background_color"] == "#123456"
    assert content["text_color"] == "red"


# --- per-template update_activity_<template> services ---


async def test_per_template_services_registered_and_persist(hass: HomeAssistant) -> None:
    """Every update_activity_<template> service registers on setup and persists after unload."""
    api = _mock_api()
    entry = await _setup_entry(hass, api)

    for template in SERVICE_TEMPLATES:
        assert hass.services.has_service(DOMAIN, f"update_activity_{template}")

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    for template in SERVICE_TEMPLATES:
        assert hass.services.has_service(DOMAIN, f"update_activity_{template}")


# checklist, code and queue take no state_text: the server writes that text itself.
_SERVER_STATE_TEMPLATES = ("checklist", "code", "queue")


@pytest.mark.parametrize("template", [t for t in SERVICE_TEMPLATES if t not in _SERVER_STATE_TEMPLATES])
async def test_update_activity_template_injects_template(hass: HomeAssistant, template: str) -> None:
    """The service name implies the template; the handler injects it and remaps state_text -> state."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        f"update_activity_{template}",
        {"slug": "x", "state": "ongoing", "state_text": "Running"},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    slug, state, content = api.update_activity.call_args[0]
    assert (slug, state) == ("x", "ongoing")
    assert content["template"] == template
    assert content["state"] == "Running"
    assert "state_text" not in content


@pytest.mark.parametrize("template", SERVICE_TEMPLATES)
async def test_per_template_keeps_sound_priority_top_level(hass: HomeAssistant, template: str) -> None:
    """Every template's schema accepts sound/priority and keeps them out of content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        f"update_activity_{template}",
        {**_REQUIRED_FIELDS.get(template, {}), "slug": "x", "state": "ongoing", "sound": "chime", "priority": 7},
        blocking=True,
    )

    call = api.update_activity.call_args
    content = call[0][2]
    assert "sound" not in content and "priority" not in content
    assert call.kwargs["sound"] == "chime"
    assert call.kwargs["priority"] == 7


@pytest.mark.parametrize("template", SERVICE_TEMPLATES)
async def test_per_template_keeps_ttls_top_level(hass: HomeAssistant, template: str) -> None:
    """Every template's schema accepts the TTLs and passes them as kwargs, out of content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        f"update_activity_{template}",
        {
            **_REQUIRED_FIELDS.get(template, {}),
            "slug": "x",
            "state": "ongoing",
            "ended_ttl": 300,
            "stale_ttl": 1800,
            "dismissal_ttl": 60,
        },
        blocking=True,
    )

    call = api.update_activity.call_args
    content = call[0][2]
    assert not any(k in content for k in ("ended_ttl", "stale_ttl", "dismissal_ttl"))
    assert call.kwargs["ended_ttl"] == 300
    assert call.kwargs["stale_ttl"] == 1800
    assert call.kwargs["dismissal_ttl"] == 60


async def test_update_activity_dismissal_ttl_zero_forwarded(hass: HomeAssistant) -> None:
    """dismissal_ttl=0 (remove immediately) survives the schema and reaches the kwarg."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {"slug": "x", "state": "ongoing", "dismissal_ttl": 0},
        blocking=True,
    )

    assert api.update_activity.call_args.kwargs["dismissal_ttl"] == 0


async def test_update_activity_rejects_out_of_range_ttls(hass: HomeAssistant) -> None:
    """ended/stale below 1 and dismissal above 14400 are rejected by the schema."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for field, bad in (("ended_ttl", 0), ("stale_ttl", 2592001), ("dismissal_ttl", 14401)):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "update_activity_generic",
                {"slug": "x", "state": "ongoing", field: bad},
                blocking=True,
            )
    api.update_activity.assert_not_awaited()


async def test_deprecated_update_activity_forwards_ttls(hass: HomeAssistant) -> None:
    """The deprecated alias also carries the TTLs as top-level kwargs."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "template": "generic", "ended_ttl": 120, "dismissal_ttl": 30},
        blocking=True,
    )

    call = api.update_activity.call_args
    assert call.kwargs["ended_ttl"] == 120
    assert call.kwargs["dismissal_ttl"] == 30
    assert "ended_ttl" not in call[0][2]


async def test_update_activity_steps_forwards_duration(hass: HomeAssistant) -> None:
    """The steps action carries duration into content (re-anchors the live-progress window)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_steps",
        {"slug": "s", "state": "ongoing", "total_steps": 3, "current_step": 2, "duration": "30m"},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "steps"
    assert content["duration"] == "30m"


async def test_update_activity_steps_rejects_invalid_duration(hass: HomeAssistant) -> None:
    """A non-positive / malformed steps duration is rejected the same way countdown's is."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad in ("0", "-5", "abc"):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "update_activity_steps",
                {"slug": "s", "state": "ongoing", "duration": bad},
                blocking=True,
            )
    api.update_activity.assert_not_awaited()


async def test_update_activity_countdown_forwards_fields(hass: HomeAssistant) -> None:
    """Countdown-specific fields go into content; sound/priority stay top-level kwargs."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {
            "slug": "c",
            "state": "ongoing",
            "end_date": 1700000000,
            "warning_threshold": 30,
            "alarm": True,
            "snooze_seconds": 600,
            "completion_message": "Done",
            "sound": "chime",
            "priority": 7,
        },
        blocking=True,
    )

    call = api.update_activity.call_args
    content = call[0][2]
    assert content["template"] == "countdown"
    assert content["end_date"] == 1700000000
    assert content["warning_threshold"] == 30
    assert content["alarm"] is True
    assert content["snooze_seconds"] == 600
    assert content["completion_message"] == "Done"
    assert "sound" not in content and "priority" not in content
    assert call.kwargs["sound"] == "chime"
    assert call.kwargs["priority"] == 7


async def test_update_activity_alert_forwards_fields(hass: HomeAssistant) -> None:
    """Alert-specific fields (severity, fired_at, url, secondary_url) are forwarded into content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_alert",
        {
            "slug": "a",
            "state": "ongoing",
            "severity": "critical",
            "fired_at": 1700000000,
            "url": "https://example.com",
            "secondary_url": "https://example.com/details",
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "alert"
    assert content["severity"] == "critical"
    assert content["fired_at"] == 1700000000
    assert content["url"] == "https://example.com"
    assert content["secondary_url"] == "https://example.com/details"


async def test_update_activity_gauge_forwards_fields(hass: HomeAssistant) -> None:
    """Gauge-specific fields (value, min/max, unit) are forwarded into content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_gauge",
        {"slug": "g", "state": "ongoing", "value": 22.5, "min_value": 0, "max_value": 100, "unit": "°C"},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "gauge"
    assert content["value"] == 22.5
    assert content["min_value"] == 0
    assert content["max_value"] == 100
    assert content["unit"] == "°C"


async def test_update_activity_gauge_rejects_dict_value(hass: HomeAssistant) -> None:
    """A gauge value must be a single number, not the timeline dict form."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_gauge",
            {"slug": "g", "state": "ongoing", "value": {"Temp": 22.5}},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_timeline_forwards_fields(hass: HomeAssistant) -> None:
    """Timeline-specific fields (units, primary_series, scale, decimals, smoothing, thresholds) are forwarded."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_timeline",
        {
            "slug": "t",
            "state": "ongoing",
            "value": {"Temp": 22.5, "Humidity": 40},
            "units": {"Temp": "°C"},
            "primary_series": "Humidity",
            "scale": "linear",
            "decimals": 2,
            "smoothing": True,
            "thresholds": [10, 20],
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "timeline"
    assert content["units"] == {"Temp": "°C"}
    assert content["primary_series"] == "Humidity"
    assert content["scale"] == "linear"
    assert content["decimals"] == 2
    assert content["smoothing"] is True
    assert content["thresholds"] == [10, 20]


async def test_update_activity_steps_accepts_list_step_labels(hass: HomeAssistant) -> None:
    """step_labels is an ordered list and is forwarded verbatim (matches the server contract)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_steps",
        {"slug": "s", "state": "ongoing", "total_steps": 3, "step_labels": ["A", "B", "C"]},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "steps"
    assert content["step_labels"] == ["A", "B", "C"]


async def test_update_activity_steps_accepts_weights_and_colors(hass: HomeAssistant) -> None:
    """step_weights/step_colors are ordered lists forwarded verbatim, empties included."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_steps",
        {
            "slug": "s",
            "state": "ongoing",
            "total_steps": 3,
            "step_weights": [1, 2.5, 1],
            "step_colors": ["green", "", "red"],
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["step_weights"] == [1, 2.5, 1]
    assert content["step_colors"] == ["green", "", "red"]


async def test_update_activity_steps_accepts_live_progress_window(hass: HomeAssistant) -> None:
    """live_progress plus its start/end anchors forward verbatim and satisfy the contract."""
    api = _mock_api()
    await _setup_entry(hass, api)

    now = int(time.time())
    await hass.services.async_call(
        DOMAIN,
        "update_activity_steps",
        {
            "slug": "s",
            "state": "ongoing",
            "total_steps": 3,
            "current_step": 2,
            "live_progress": True,
            "start_date": now,
            "end_date": now + 3600,
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "steps"
    assert content["live_progress"] is True
    assert content["start_date"] == now
    assert content["end_date"] == now + 3600
    assert_valid_activity_content(content, where="update_activity_steps live_progress")


async def test_update_activity_generic_accepts_live_progress_window(hass: HomeAssistant) -> None:
    """The generic action carries the same animation window as steps."""
    api = _mock_api()
    await _setup_entry(hass, api)

    now = int(time.time())
    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {
            "slug": "g",
            "state": "ongoing",
            "progress": 0.4,
            "live_progress": True,
            "start_date": now,
            "end_date": now + 600,
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "generic"
    assert content["live_progress"] is True
    assert content["start_date"] == now
    assert content["end_date"] == now + 600
    assert_valid_activity_content(content, where="update_activity_generic live_progress")


async def test_update_activity_gauge_rejects_live_progress(hass: HomeAssistant) -> None:
    """live_progress stays scoped to the templates that render it."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_gauge",
            {"slug": "g", "state": "ongoing", "live_progress": True},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_steps_rejects_dict_step_labels(hass: HomeAssistant) -> None:
    """A dict for step_labels is rejected — the schema requires a list (the old docs were wrong)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_steps",
            {"slug": "s", "state": "ongoing", "step_labels": {"1": "A", "2": "B"}},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_gauge_has_no_countdown_fields(hass: HomeAssistant) -> None:
    """Per-template schemas are scoped: a countdown field is rejected by the gauge service."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_gauge",
            {"slug": "g", "state": "ongoing", "end_date": 1700000000},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_deprecated_update_activity_raises_repair_issue(hass: HomeAssistant) -> None:
    """The legacy update_activity action still forwards, and surfaces a deprecation Repair issue."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "template": "generic"},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    slug, state, content = api.update_activity.call_args[0]
    assert (slug, state) == ("x", "ongoing")
    assert content["template"] == "generic"

    issue = ir.async_get(hass).async_get_issue(DOMAIN, "deprecated_update_activity")
    assert issue is not None
    assert issue.severity == ir.IssueSeverity.WARNING


async def test_deprecated_update_activity_maps_timer_to_countdown(hass: HomeAssistant) -> None:
    """The docs call countdown "timer"; the alias sends the name stored rows carry."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "nap", "state": "ongoing", "template": "timer", "direction": "up", "goal": "2h"},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "countdown"
    assert content["direction"] == "up"
    assert content["goal"] == "2h"


async def test_update_activity_service_accepts_warning_threshold(hass: HomeAssistant) -> None:
    """warning_threshold appears in content dict."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "warning_threshold": 60},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["warning_threshold"] == 60


async def test_update_activity_service_accepts_step_labels_list(hass: HomeAssistant) -> None:
    """step_labels list appears in content dict."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "step_labels": ["Init", "Build"]},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["step_labels"] == ["Init", "Build"]


async def test_update_activity_service_accepts_alarm_bool(hass: HomeAssistant) -> None:
    """alarm bool appears in content dict."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "alarm": True},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["alarm"] is True


async def test_update_activity_service_accepts_snooze_seconds(hass: HomeAssistant) -> None:
    """snooze_seconds int appears in content dict."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "alarm": True, "snooze_seconds": 600},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["snooze_seconds"] == 600


async def test_update_activity_service_rejects_out_of_range_snooze_seconds(
    hass: HomeAssistant,
) -> None:
    """snooze_seconds outside 60-3600 is rejected by the service schema."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad in (59, 3601):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "update_activity",
                {"slug": "x", "state": "ongoing", "alarm": True, "snooze_seconds": bad},
                blocking=True,
            )


async def test_update_activity_service_accepts_fired_at(hass: HomeAssistant) -> None:
    """fired_at int appears in content dict."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "fired_at": 1700000000},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["fired_at"] == 1700000000


async def test_update_activity_service_accepts_units_dict(hass: HomeAssistant) -> None:
    """units dict appears in content dict."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "units": {"Temp": "°C"}},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["units"] == {"Temp": "°C"}


async def test_update_activity_service_accepts_live_progress(hass: HomeAssistant) -> None:
    """live_progress passes the deprecated union schema and lands in content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "template": "generic", "live_progress": True},
        blocking=True,
    )

    assert api.update_activity.call_args[0][2]["live_progress"] is True


async def test_send_notification_service_accepts_url_media_icon_metadata(hass: HomeAssistant) -> None:
    """send_notification forwards url, media, icon_url, and metadata."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "Test",
            "body": "Hello",
            "url": "https://example.com",
            "media": {"url": "https://example.com/image.png", "type": "image"},
            "icon_url": "https://example.com/icon.png",
            "metadata": {"key": "value"},
        },
        blocking=True,
    )

    api.create_notification.assert_awaited_once()
    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["url"] == "https://example.com"
    assert call_kwargs["media"] == {"url": "https://example.com/image.png", "type": "image"}
    assert call_kwargs["icon_url"] == "https://example.com/icon.png"
    assert call_kwargs["metadata"] == {"key": "value"}


async def test_send_notification_service_accepts_actions(hass: HomeAssistant) -> None:
    """send_notification forwards an `actions` list to the API client."""
    api = _mock_api()
    await _setup_entry(hass, api)

    actions = [
        {
            "id": "open",
            "title": "Open",
            "url": "https://example.com",
            "foreground": True,
        },
        {
            "id": "dismiss",
            "title": "Dismiss",
            "destructive": True,
        },
    ]

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "Test", "body": "Hello", "actions": actions},
        blocking=True,
    )

    api.create_notification.assert_awaited_once()
    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["actions"] == actions


async def test_send_notification_service_rejects_invalid_media_type(hass: HomeAssistant) -> None:
    """media.type must be one of image/video/audio."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {
                "title": "Test",
                "body": "Hello",
                "media": {"url": "https://example.com/x.png", "type": "gif"},
            },
            blocking=True,
        )


# --- countdown duration / start_date ---


async def test_update_activity_countdown_forwards_duration_string(hass: HomeAssistant) -> None:
    """A duration string (e.g. "30m") is forwarded verbatim — the server expands it."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "c", "state": "ongoing", "duration": "1h30m"},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["duration"] == "1h30m"


async def test_update_activity_countdown_forwards_duration_int_and_start_date(hass: HomeAssistant) -> None:
    """An integer duration and an explicit start_date are forwarded into content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "c", "state": "ongoing", "duration": 1800, "start_date": 1700000000},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["duration"] == 1800
    assert content["start_date"] == 1700000000


async def test_update_activity_countdown_rejects_zero_duration(hass: HomeAssistant) -> None:
    """An integer duration must be >= 1 second."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_countdown",
            {"slug": "c", "state": "ongoing", "duration": 0},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


# --- countdown clock: direction / goal / show_ruler / paused ---


async def test_update_activity_countdown_forwards_clock_fields(hass: HomeAssistant) -> None:
    """An up timer: direction, goal, show_ruler and paused go into content as sent."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {
            "slug": "nap",
            "state": "ongoing",
            "direction": "up",
            "start_date": 1700000000,
            "goal": "2h",
            "show_ruler": False,
            "paused": True,
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "countdown"
    assert content["direction"] == "up"
    assert content["start_date"] == 1700000000
    assert content["goal"] == "2h"
    assert content["show_ruler"] is False
    assert content["paused"] is True


async def test_update_activity_countdown_goal_in_seconds(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "nap", "state": "ongoing", "direction": "up", "goal": 5400},
        blocking=True,
    )

    assert api.update_activity.call_args[0][2]["goal"] == 5400


async def test_update_activity_countdown_down_can_pause(hass: HomeAssistant) -> None:
    """paused works counting down too; the server moves the window on the resume."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "oven", "state": "ongoing", "direction": "down", "end_date": 1700000600, "paused": False},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["direction"] == "down"
    assert content["paused"] is False


@pytest.mark.parametrize(
    "extra",
    [
        {"end_date": 1700000600},
        {"duration": "30m"},
        {"warning_threshold": 60},
        {"alarm": False},
        {"snooze_seconds": 300},
        {"completion_message": "Awake"},
    ],
)
async def test_update_activity_countdown_up_refuses_down_only_fields(hass: HomeAssistant, extra: dict) -> None:
    """An up clock has no end; the server 422s every field measured against one."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid, match="direction is up"):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_countdown",
            {"slug": "nap", "state": "ongoing", "direction": "up", **extra},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_countdown_up_allows_empty_completion_message(hass: HomeAssistant) -> None:
    """An empty message is no message: the server does not count it as set, so neither does the action."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "nap", "state": "ongoing", "direction": "up", "completion_message": ""},
        blocking=True,
    )

    assert api.update_activity.call_args[0][2]["completion_message"] == ""


async def test_update_activity_countdown_refuses_goal_counting_down(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid, match="goal is only used"):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_countdown",
            {"slug": "oven", "state": "ongoing", "direction": "down", "goal": "1h"},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_countdown_goal_without_direction_is_the_servers_call(hass: HomeAssistant) -> None:
    """Without direction the call inherits the stored one, so a bare goal is forwarded."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "nap", "state": "ongoing", "goal": "45m"},
        blocking=True,
    )

    assert api.update_activity.call_args[0][2]["goal"] == "45m"


@pytest.mark.parametrize("extra", [{"direction": "up"}, {"direction": "down", "end_date": 1700000600}, {}])
async def test_update_activity_countdown_goal_none_clears_it(hass: HomeAssistant, extra: dict) -> None:
    """goal: null is the only way to drop a stored goal; a restarted up timer keeps it otherwise."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "nap", "state": "ongoing", "goal": None, **extra},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert "goal" in content
    assert content["goal"] is None
    if extra:
        assert_valid_activity_content(content)


@pytest.mark.parametrize(
    "extra",
    [{"direction": "sideways"}, {"goal": 0}, {"goal": "soon"}, {"goal": True}, {"goal": ""}],
)
async def test_update_activity_countdown_refuses_bad_clock_values(hass: HomeAssistant, extra: dict) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_countdown",
            {"slug": "nap", "state": "ongoing", **extra},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_gauge_refuses_clock_fields(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_gauge",
            {"slug": "g", "state": "ongoing", "paused": True},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_count_up_update_satisfies_server_contract(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "nap", "state": "ongoing", "direction": "up", "goal": "2h", "show_ruler": True},
        blocking=True,
    )

    assert_valid_activity_content(api.update_activity.call_args[0][2])


async def test_pause_timer_sends_only_the_switch(hass: HomeAssistant) -> None:
    """No state (ongoing would restart an ended timer) and no template (it would switch another card)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(DOMAIN, "pause_timer", {"slug": "nap"}, blocking=True)

    api.update_activity.assert_awaited_once_with("nap", None, {"paused": True})


async def test_pause_timer_resumes_with_paused_off(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(DOMAIN, "pause_timer", {"slug": "nap", "paused": False}, blocking=True)

    api.update_activity.assert_awaited_once_with("nap", None, {"paused": False})


async def test_pause_timer_surfaces_the_server_refusal(hass: HomeAssistant) -> None:
    """Off the countdown template the server 422s the switch; the message reaches the user."""
    api = _mock_api()
    api.update_activity = AsyncMock(
        side_effect=PushWardApiError('paused is only supported by the "timer" template (also accepted as "countdown")')
    )
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="paused is only supported"):
        await hass.services.async_call(DOMAIN, "pause_timer", {"slug": "washer"}, blocking=True)


async def test_pause_timer_rejects_a_bad_slug(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "pause_timer", {"slug": "-bad slug"}, blocking=True)
    api.update_activity.assert_not_awaited()


# --- universal action fields (all templates that render button slots) ---

# board/log/media/approval/checklist/code/queue use a lean schema: only the whole-activity
# tap_action, no url / secondary_url / url_action / secondary_url_action slots (board
# uses per-tile url_action; log has no buttons; media has its transport row; approval
# has its answer buttons; checklist rows are the tap targets; a code card has no
# buttons). queue adds back url_action and secondary_url_action, not the url strings.
_LEAN_TEMPLATES = ("board", "log", "media", "approval", "checklist", "code", "queue")
_UNIVERSAL_ACTION_TEMPLATES = [t for t in SERVICE_TEMPLATES if t not in _LEAN_TEMPLATES]


@pytest.mark.parametrize("template", _UNIVERSAL_ACTION_TEMPLATES)
async def test_action_fields_forwarded_on_every_template(hass: HomeAssistant, template: str) -> None:
    """url / secondary_url / tap_action / url_action / secondary_url_action reach content on all templates."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        f"update_activity_{template}",
        {
            "slug": "x",
            "state": "ongoing",
            "url": "https://example.com",
            "secondary_url": "https://example.com/more",
            "tap_action": {"url": "homeassistant://navigate/lovelace/0"},
            "url_action": {"url": "https://example.com", "title": "Open", "method": "POST", "body": "go"},
            "secondary_url_action": {"url": "https://example.com/more", "title": "More"},
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["url"] == "https://example.com"
    assert content["secondary_url"] == "https://example.com/more"
    assert content["tap_action"] == {"url": "homeassistant://navigate/lovelace/0"}
    assert content["url_action"]["method"] == "POST"
    assert content["url_action"]["title"] == "Open"
    assert content["secondary_url_action"]["title"] == "More"


@pytest.mark.parametrize("template", ["board", "log"])
async def test_board_log_accept_only_tap_action(hass: HomeAssistant, template: str) -> None:
    """board/log forward the whole-activity tap_action but reject the button-slot fields."""
    api = _mock_api()
    await _setup_entry(hass, api)

    # tap_action (whole-activity) is accepted and forwarded.
    await hass.services.async_call(
        DOMAIN,
        f"update_activity_{template}",
        {
            "slug": "x",
            "state": "ongoing",
            "tap_action": {"url": "homeassistant://navigate/lovelace/0"},
        },
        blocking=True,
    )
    content = api.update_activity.call_args[0][2]
    assert content["tap_action"] == {"url": "homeassistant://navigate/lovelace/0"}

    # The button-slot fields are not part of the lean schema → rejected.
    for field in ("url", "secondary_url", "url_action", "secondary_url_action", "progress", "remaining_time"):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(
                DOMAIN,
                f"update_activity_{template}",
                {"slug": "x", "state": "ongoing", field: "https://example.com"},
                blocking=True,
            )


async def test_log_line_at_rejects_non_positive(hass: HomeAssistant) -> None:
    """update_activity_log rejects a non-positive `at` locally (server requires a positive timestamp)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad_at in (0, -5):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(
                DOMAIN,
                "update_activity_log",
                {"slug": "x", "state": "ongoing", "lines": [{"text": "boom", "at": bad_at}]},
                blocking=True,
            )

    # A positive `at` passes and is forwarded unchanged.
    await hass.services.async_call(
        DOMAIN,
        "update_activity_log",
        {"slug": "x", "state": "ongoing", "lines": [{"text": "ok", "at": 1735689600}]},
        blocking=True,
    )
    content = api.update_activity.call_args[0][2]
    assert content["lines"][0]["at"] == 1735689600


async def test_tap_action_accepts_custom_scheme_url(hass: HomeAssistant) -> None:
    """A custom-scheme tap_action url (homeassistant://) is accepted — unlike the http-only url field of old."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {"slug": "x", "state": "ongoing", "tap_action": {"url": "homeassistant://navigate/lovelace/0"}},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["tap_action"]["url"] == "homeassistant://navigate/lovelace/0"


async def test_tap_action_rejects_http_fields_on_custom_scheme(hass: HomeAssistant) -> None:
    """method/headers/body require an http(s) url — they're rejected on a custom scheme."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "x", "state": "ongoing", "tap_action": {"url": "homeassistant://x", "method": "POST"}},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_tap_action_rejects_dangerous_scheme(hass: HomeAssistant) -> None:
    """A javascript: url is rejected outright (mirrors the server)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "x", "state": "ongoing", "tap_action": {"url": "javascript:alert(1)"}},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_url_action_rejects_bad_method(hass: HomeAssistant) -> None:
    """An unknown HTTP method is rejected by the schema enum."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "x", "state": "ongoing", "url_action": {"url": "https://example.com", "method": "FETCH"}},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_url_action_lowercase_method_is_upper_cased(hass: HomeAssistant) -> None:
    """A lowercase method is normalized to upper-case (vol.Upper) before forwarding."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {"slug": "x", "state": "ongoing", "url_action": {"url": "https://example.com", "method": "post"}},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["url_action"]["method"] == "POST"


# --- timeline history seed ---


async def test_update_activity_timeline_forwards_history(hass: HomeAssistant) -> None:
    """The optional timeline history seed is forwarded into content."""
    api = _mock_api()
    await _setup_entry(hass, api)

    history = {"Temp": [{"timestamp": 1700000000, "value": 21.0}]}
    await hass.services.async_call(
        DOMAIN,
        "update_activity_timeline",
        {"slug": "t", "state": "ongoing", "value": {"Temp": 22.5}, "history": history},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["history"] == history


# --- notification action HTTP webhook fields ---


async def test_send_notification_action_http_fields_forwarded(hass: HomeAssistant) -> None:
    """A notification action button can carry method/headers/body for a silent webhook."""
    api = _mock_api()
    await _setup_entry(hass, api)

    actions = [
        {
            "id": "ack",
            "title": "Acknowledge",
            "url": "https://example.com/ack",
            "method": "POST",
            "headers": {"X-Token": "abc"},
            "body": "ok",
        }
    ]
    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "t", "body": "b", "actions": actions},
        blocking=True,
    )

    call_kwargs = api.create_notification.call_args[1]
    assert call_kwargs["actions"][0]["method"] == "POST"
    assert call_kwargs["actions"][0]["headers"] == {"X-Token": "abc"}
    assert call_kwargs["actions"][0]["body"] == "ok"


async def test_send_notification_action_rejects_method_without_http_url(hass: HomeAssistant) -> None:
    """method on an action with no http(s) url is rejected (the server requires an http shape)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {"title": "t", "body": "b", "actions": [{"id": "a", "title": "A", "method": "POST"}]},
            blocking=True,
        )
    api.create_notification.assert_not_awaited()


async def test_send_notification_action_reply_with_text(hass: HomeAssistant) -> None:
    """text_input on a silent http(s) action passes through to the API."""
    api = _mock_api()
    await _setup_entry(hass, api)

    actions = [
        {
            "id": "reply",
            "title": "Reply",
            "url": "https://example.com/reply",
            "method": "POST",
            "text_input": True,
            "text_input_placeholder": "Type a reply",
            "text_input_button_title": "Send",
        }
    ]
    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "t", "body": "b", "actions": actions},
        blocking=True,
    )

    action = api.create_notification.call_args[1]["actions"][0]
    assert action["text_input"] is True
    assert action["text_input_placeholder"] == "Type a reply"
    assert action["text_input_button_title"] == "Send"


async def test_send_notification_text_input_labels_reject_oversize(hass: HomeAssistant) -> None:
    """text_input_placeholder / text_input_button_title over 64 chars are rejected by the caps."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad in (
        {"id": "r", "title": "R", "url": "https://x", "text_input": True, "text_input_placeholder": "p" * 65},
        {"id": "r", "title": "R", "url": "https://x", "text_input": True, "text_input_button_title": "b" * 65},
    ):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "send_notification",
                {"title": "t", "body": "b", "actions": [bad]},
                blocking=True,
            )
    api.create_notification.assert_not_awaited()


async def test_send_notification_url_less_text_input_is_recorded_reply(hass: HomeAssistant) -> None:
    """A url-less, silent text_input action is valid: the server records the reply."""
    api = _mock_api()
    await _setup_entry(hass, api)

    action = {"id": "reply", "title": "Reply", "text_input": True, "text_input_placeholder": "Type a reply"}
    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "t", "body": "b", "actions": [action]},
        blocking=True,
    )

    assert api.create_notification.call_args[1]["actions"] == [action]


async def test_send_notification_action_text_input_requires_silent_http(hass: HomeAssistant) -> None:
    """text_input on a foreground or custom-scheme action is rejected (mirrors the server)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad in (
        # foreground action cannot carry a reply field
        {"id": "a", "title": "A", "url": "https://example.com", "foreground": True, "text_input": True},
        # custom-scheme action has no http shape for the reply webhook
        {"id": "a", "title": "A", "url": "homeassistant://navigate/0", "text_input": True},
        # placeholder without text_input
        {"id": "a", "title": "A", "url": "https://example.com", "text_input_placeholder": "x"},
    ):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "send_notification",
                {"title": "t", "body": "b", "actions": [bad]},
                blocking=True,
            )
    api.create_notification.assert_not_awaited()


# --- delete_widget service ---


async def test_delete_widget_service_registered(hass: HomeAssistant) -> None:
    """delete_widget registers at setup and persists after the entry unloads."""
    api = _mock_api()
    entry = await _setup_entry(hass, api)
    assert hass.services.has_service(DOMAIN, "delete_widget")

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.services.has_service(DOMAIN, "delete_widget")


async def test_delete_widget_by_slug(hass: HomeAssistant) -> None:
    """delete_widget with a slug calls api.delete_widget directly."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "delete_widget",
        {"slug": "ha-temp"},
        blocking=True,
    )

    api.delete_widget.assert_awaited_once_with("ha-temp")


async def test_delete_widget_unknown_entity_raises(hass: HomeAssistant) -> None:
    """delete_widget with an entity_id that no tracked widget owns raises a validation error."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "delete_widget",
            {"entity_id": "sensor.nope"},
            blocking=True,
        )
    api.delete_widget.assert_not_awaited()


async def test_delete_widget_by_entity_id_resolves_and_deletes(hass: HomeAssistant) -> None:
    """delete_widget with an entity_id resolves the bound widget's slug and deletes it."""
    api = _mock_api()
    api.create_widget = AsyncMock()
    api.patch_widget = AsyncMock()
    entry = await _setup_entry(hass, api)

    # Seed a tracked widget bound to an entity and expose it via hass.data so the service's
    # slugs_for_entity lookup has something to resolve.
    hass.states.async_set("sensor.users", "42")
    manager = WidgetManager(hass, api, [make_widget_config(slug="ha-users", entity_id="sensor.users")], entry)
    await manager.async_start()
    hass.data[DOMAIN][entry.entry_id]["widget_manager"] = manager

    await hass.services.async_call(DOMAIN, "delete_widget", {"entity_id": "sensor.users"}, blocking=True)

    api.delete_widget.assert_awaited_once_with("ha-users")
    await manager.async_stop()


async def _widget_manager_with(hass: HomeAssistant, api: AsyncMock, configs: list[dict]) -> WidgetManager:
    api.create_widget = AsyncMock()
    api.patch_widget = AsyncMock()
    entry = await _setup_entry(hass, api)
    manager = WidgetManager(hass, api, configs, entry)
    await manager.async_start()
    hass.data[DOMAIN][entry.entry_id]["widget_manager"] = manager
    return manager


async def test_delete_widget_by_entity_id_skips_a_stat_list_row_on_it(hass: HomeAssistant) -> None:
    """The gauge on sensor.temp goes; the 'Home' stat list with a row on it stays."""
    api = _mock_api()
    hass.states.async_set("sensor.temp", "21")
    stat_list = make_widget_config(
        slug="ha-home",
        entity_id="",
        **{
            CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_STAT_LIST,
            CONF_STAT_ROWS: [{"label": "T", "entity_id": "sensor.temp"}],
        },
    )
    gauge = make_widget_config(slug="ha-temp", entity_id="sensor.temp", **{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_GAUGE})
    manager = await _widget_manager_with(hass, api, [stat_list, gauge])

    await hass.services.async_call(DOMAIN, "delete_widget", {"entity_id": "sensor.temp"}, blocking=True)

    api.delete_widget.assert_awaited_once_with("ha-temp")
    await manager.async_stop()


async def test_delete_widget_by_entity_id_refuses_two_widgets_on_it(hass: HomeAssistant) -> None:
    """Two widgets of their own on one entity need the slug: nothing is deleted."""
    api = _mock_api()
    hass.states.async_set("sensor.temp", "21")
    configs = [
        make_widget_config(slug="ha-temp", entity_id="sensor.temp"),
        make_widget_config(
            slug="ha-temp-gauge", entity_id="sensor.temp", **{CONF_WIDGET_TEMPLATE: WIDGET_TEMPLATE_GAUGE}
        ),
    ]
    manager = await _widget_manager_with(hass, api, configs)

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "delete_widget", {"entity_id": "sensor.temp"}, blocking=True)

    assert err.value.translation_key == "widget_entity_ambiguous"
    assert err.value.translation_placeholders == {"entity_id": "sensor.temp", "slugs": "ha-temp, ha-temp-gauge"}
    api.delete_widget.assert_not_awaited()
    await manager.async_stop()


async def test_async_remove_entry_deletes_server_widgets(hass: HomeAssistant, hass_storage: dict) -> None:
    """Removing the whole integration deletes every tracked widget server-side (no orphan leak).

    That includes a removed subentry's widget still cached because its delete has not landed.
    """
    api = _mock_api()
    subentries = [
        ConfigSubentryData(
            data=make_widget_config(slug=slug, entity_id=f"sensor.{slug}"),
            subentry_type=SUBENTRY_TYPE_WIDGET,
            title=slug,
            unique_id=slug,
        )
        for slug in ("ha-one", "ha-two")
    ]
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="PushWard",
        data={CONF_SERVER_URL: DEFAULT_SERVER_URL, CONF_INTEGRATION_KEY: MOCK_INTEGRATION_KEY},
        version=2,
        unique_id=DOMAIN,
        subentries_data=subentries,
    )
    entry.add_to_hass(hass)
    store_key = f"pushward.widgets.{entry.entry_id}"
    hass_storage[store_key] = {
        "version": 1,
        "key": store_key,
        "data": {"widgets": {slug: {"content": {"value": 1.0}, "created": True} for slug in ("ha-one", "ha-gone")}},
    }

    with patch("custom_components.pushward.PushWardApiClient", return_value=api):
        await async_remove_entry(hass, entry)

    assert sorted(c.args[0] for c in api.delete_widget.await_args_list) == [
        "ha-gone",
        "ha-one",
        "ha-preview-widget",
        "ha-two",
    ]
    assert store_key not in hass_storage
    # The panel's test activity goes too, through the un-metered DELETE.
    api.delete_activity.assert_awaited_once_with("ha-preview")
    api.update_activity.assert_not_awaited()


async def test_async_remove_entry_caps_the_panel_cleanup_on_an_unreachable_server(hass: HomeAssistant) -> None:
    """The panel's test items cannot hold up removing an entry past their short cap."""
    api = _mock_api()
    never = asyncio.Event()

    async def unreachable(*_args, **_kwargs) -> None:
        await never.wait()

    api.delete_widget.side_effect = unreachable
    api.delete_activity.side_effect = unreachable
    entry = _mock_entry()
    entry.add_to_hass(hass)

    with (
        patch("custom_components.pushward.PushWardApiClient", return_value=api),
        patch("custom_components.pushward.PANEL_CLEANUP_TIMEOUT", 0.05),
    ):
        async with asyncio.timeout(5):
            await async_remove_entry(hass, entry)

    api.delete_widget.assert_awaited_once_with("ha-preview-widget")
    api.delete_activity.assert_awaited_once_with("ha-preview")


async def test_action_objects_satisfy_server_contract(hass: HomeAssistant) -> None:
    """The action objects the service forwards are accepted by the public server contract."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {
            "slug": "x",
            "state": "ongoing",
            "url": "https://example.com",
            "secondary_url": "homeassistant://navigate/lovelace/0",
            "tap_action": {"url": "homeassistant://navigate/lovelace/0"},
            "url_action": {"url": "https://example.com", "title": "Open", "method": "POST", "body": "go"},
            "secondary_url_action": {"url": "https://example.com/more", "title": "More"},
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    # Would raise PushWardContractError if the server would reject the emitted action shapes.
    assert_valid_activity_content({**content, "template": "generic"})


async def test_timeline_history_seed_satisfies_server_contract(hass: HomeAssistant) -> None:
    """The timeline history seed the service forwards is contract-valid."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_timeline",
        {
            "slug": "t",
            "state": "ongoing",
            "value": {"Temp": 22.5},
            "history": {"Temp": [{"timestamp": 1700000000, "value": 21.0}]},
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert_valid_activity_content({**content, "template": "timeline"})


def test_validate_tap_action_url_rejection_branches() -> None:
    """validate_tap_action_url rejects schemeless, hostless http(s), dangerous, and over-long URLs."""
    for bad in ("example.com", "http://", "https://", "javascript:alert(1)", "https://x/" + "a" * MAX_URL_LEN):
        with pytest.raises(vol.Invalid):
            validate_tap_action_url(bad)
    # Accepts http(s) with a host and any non-blocked custom scheme.
    assert validate_tap_action_url("https://example.com") == "https://example.com"
    assert validate_tap_action_url("homeassistant://x") == "homeassistant://x"


async def test_url_action_rejects_oversized_fields(hass: HomeAssistant) -> None:
    """body > 1024, title > 64, and icon > 64 are rejected by the schema caps."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for action in (
        {"url": "https://example.com", "body": "x" * 1025},
        {"url": "https://example.com", "title": "t" * 65},
        {"url": "https://example.com", "icon": "i" * 65},
    ):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "update_activity_generic",
                {"slug": "x", "state": "ongoing", "url_action": action},
                blocking=True,
            )
    api.update_activity.assert_not_awaited()


async def test_url_action_rejects_http_fields_on_custom_scheme(hass: HomeAssistant) -> None:
    """method/headers/body on a url_action require an http(s) url (covers the url_action gate)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "x", "state": "ongoing", "url_action": {"url": "homeassistant://x", "method": "POST"}},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_action_headers_forwarded_and_validated(hass: HomeAssistant) -> None:
    """Valid headers on a tap_action forward; bad name, control chars, and oversize reject."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {
            "slug": "x",
            "state": "ongoing",
            "tap_action": {"url": "https://example.com", "headers": {"X-Token": "abc"}},
        },
        blocking=True,
    )
    assert api.update_activity.call_args[0][2]["tap_action"]["headers"] == {"X-Token": "abc"}

    for headers in (
        {"Bad Name": "v"},  # space is not an RFC 7230 token char
        {"X-Evil": "line1\r\nline2"},  # CR/LF forbidden
        {"X-Big": "v" * 1100},  # > 1024 bytes total
    ):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "update_activity_generic",
                {"slug": "x", "state": "ongoing", "tap_action": {"url": "https://example.com", "headers": headers}},
                blocking=True,
            )


async def test_update_activity_countdown_rejects_invalid_duration_string(hass: HomeAssistant) -> None:
    """A non-positive or malformed duration string is rejected (mirrors server ParseDuration)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for bad in ("0", "0s", "abc", "1x", "-5"):
        with pytest.raises(vol.MultipleInvalid):
            await hass.services.async_call(
                DOMAIN,
                "update_activity_countdown",
                {"slug": "c", "state": "ongoing", "duration": bad},
                blocking=True,
            )
    api.update_activity.assert_not_awaited()


async def test_update_activity_countdown_accepts_plain_seconds_string(hass: HomeAssistant) -> None:
    """A plain-integer duration string is forwarded verbatim (server treats it as seconds)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_countdown",
        {"slug": "c", "state": "ongoing", "duration": "90"},
        blocking=True,
    )

    assert api.update_activity.call_args[0][2]["duration"] == "90"


async def test_send_notification_action_accepts_custom_scheme_url(hass: HomeAssistant) -> None:
    """A notification action button can deep-link via a custom scheme (server parity)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    actions = [{"id": "open", "title": "Open", "url": "homeassistant://navigate/lovelace/0"}]
    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {"title": "t", "body": "b", "actions": actions},
        blocking=True,
    )

    assert api.create_notification.call_args[1]["actions"][0]["url"] == "homeassistant://navigate/lovelace/0"


async def test_deprecated_update_activity_accepts_action_and_template_fields(hass: HomeAssistant) -> None:
    """The deprecated update_activity union still accepts the new action + countdown fields."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {
            "slug": "x",
            "state": "ongoing",
            "template": "countdown",
            "duration": "30m",
            "tap_action": {"url": "homeassistant://x"},
            "url_action": {"url": "https://example.com", "method": "POST"},
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["duration"] == "30m"
    assert content["tap_action"] == {"url": "homeassistant://x"}
    assert content["url_action"]["method"] == "POST"


# --- service error surfacing tests ---


async def test_update_activity_api_error_becomes_home_assistant_error(hass: HomeAssistant) -> None:
    """A generic API failure surfaces the server message, not a bare exception.

    Previously the handler had no try/except, so the failure reached the UI as
    "Unknown error". It now raises HomeAssistantError carrying the real reason.
    """
    api = _mock_api()
    api.update_activity = AsyncMock(side_effect=PushWardApiError("activity not found"))
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="activity not found") as exc:
        await hass.services.async_call(
            DOMAIN,
            "update_activity",
            {"slug": "missing", "state": "ongoing"},
            blocking=True,
        )
    # A generic failure must NOT be downgraded to the user-fixable tier
    # (ServiceValidationError subclasses HomeAssistantError, so the match above alone
    # would still pass if the mapping regressed).
    assert not isinstance(exc.value, ServiceValidationError)


async def test_update_activity_forbidden_becomes_validation_error(hass: HomeAssistant) -> None:
    """A 403 is user-fixable, so it surfaces as a clean ServiceValidationError."""
    api = _mock_api()
    api.update_activity = AsyncMock(
        side_effect=PushWardForbiddenError("integration key lacks the required capability", status_code=403)
    )
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError, match="capability"):
        await hass.services.async_call(
            DOMAIN,
            "update_activity",
            {"slug": "x", "state": "ongoing"},
            blocking=True,
        )


async def test_create_activity_api_error_becomes_home_assistant_error(hass: HomeAssistant) -> None:
    """create_activity also surfaces the server message instead of a bare exception."""
    api = _mock_api()
    api.create_activity = AsyncMock(side_effect=PushWardApiError("slug already exists"))
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="slug already exists") as exc:
        await hass.services.async_call(
            DOMAIN,
            "create_activity",
            {"slug": "dup", "name": "Dup", "priority": 1},
            blocking=True,
        )
    assert not isinstance(exc.value, ServiceValidationError)


async def test_create_activity_forbidden_becomes_validation_error(hass: HomeAssistant) -> None:
    """create_activity's 403 tier surfaces as a clean ServiceValidationError."""
    api = _mock_api()
    api.create_activity = AsyncMock(
        side_effect=PushWardForbiddenError("integration key lacks the required capability", status_code=403)
    )
    await _setup_entry(hass, api)

    with pytest.raises(ServiceValidationError, match="capability"):
        await hass.services.async_call(
            DOMAIN,
            "create_activity",
            {"slug": "x", "name": "X", "priority": 1},
            blocking=True,
        )


async def test_end_activity_api_error_becomes_home_assistant_error(hass: HomeAssistant) -> None:
    """end_activity routes through the shared error guard (it calls update_activity)."""
    api = _mock_api()
    api.update_activity = AsyncMock(side_effect=PushWardApiError("activity not found"))
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="activity not found") as exc:
        await hass.services.async_call(DOMAIN, "end_activity", {"slug": "missing"}, blocking=True)
    assert not isinstance(exc.value, ServiceValidationError)


async def test_delete_activity_api_error_becomes_home_assistant_error(hass: HomeAssistant) -> None:
    """delete_activity surfaces the server message instead of a bare exception."""
    api = _mock_api()
    api.delete_activity = AsyncMock(side_effect=PushWardApiError("activity not found"))
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="activity not found") as exc:
        await hass.services.async_call(DOMAIN, "delete_activity", {"slug": "missing"}, blocking=True)
    assert not isinstance(exc.value, ServiceValidationError)


async def test_send_notification_api_error_becomes_home_assistant_error(hass: HomeAssistant) -> None:
    """send_notification surfaces the server message instead of a bare exception."""
    api = _mock_api()
    api.create_notification = AsyncMock(side_effect=PushWardApiError("notification rejected"))
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="notification rejected") as exc:
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {"title": "t", "body": "b"},
            blocking=True,
        )
    assert not isinstance(exc.value, ServiceValidationError)


async def test_send_email_api_error_becomes_home_assistant_error(hass: HomeAssistant) -> None:
    """send_email's non-403 tier surfaces as HomeAssistantError (403 is covered separately)."""
    api = _mock_api()
    api.send_email = AsyncMock(side_effect=PushWardApiError("smtp temporarily unavailable"))
    await _setup_entry(hass, api)

    with pytest.raises(HomeAssistantError, match="smtp temporarily unavailable") as exc:
        await hass.services.async_call(
            DOMAIN,
            "send_email",
            {"to": "a@b.com", "subject": "s", "body": "x"},
            blocking=True,
        )
    assert not isinstance(exc.value, ServiceValidationError)


# --- media (service-only pass-through) --------------------------------------

_MEDIA_CONTROLS = {
    "previous": {"url": "https://ha.example.com/api/webhook/pw-prev"},
    "play_pause": {
        "url": "https://ha.example.com/api/webhook/pw-toggle",
        "method": "post",
        "headers": {"Authorization": "Bearer secret"},
        "body": '{"entity_id": "media_player.living_room"}',
    },
    "next": {"url": "https://ha.example.com/api/webhook/pw-next", "icon": "forward.fill"},
    "favorite": {"url": "spotify://track/1"},
    "volume_down": {"url": "https://ha.example.com/api/webhook/pw-vol-down"},
    "volume_up": {"url": "https://ha.example.com/api/webhook/pw-vol-up"},
    "extra": [
        {"url": "https://ha.example.com/api/webhook/pw-shuffle", "icon": "shuffle", "title": "Shuffle"},
        {"url": "https://ha.example.com/api/webhook/pw-repeat", "icon": "repeat"},
    ],
}


async def test_update_activity_media_forwards_fields_and_nested_controls(hass: HomeAssistant) -> None:
    """update_activity_media is a pass-through: every media field, the image trio and the
    nested controls object reach the PATCH content unchanged, and the result is something the
    server would accept."""
    api = _mock_api()
    await _setup_entry(hass, api)

    position_at = int(time.time()) - 5
    await hass.services.async_call(
        DOMAIN,
        "update_activity_media",
        {
            "slug": "living-room-player",
            "state": "ongoing",
            "media_title": "Snooze",
            "subtitle": "SZA",
            "playback_state": "playing",
            "position_seconds": 47.5,
            "duration_seconds": 214,
            "position_at": position_at,
            "volume": 0.35,
            "favorite": True,
            "image_url": IMAGE_URL,
            "image_shape": "square",
            "image_thumbhash": IMAGE_THUMBHASH,
            "controls": _MEDIA_CONTROLS,
        },
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    slug, state, content = api.update_activity.call_args[0]
    assert (slug, state) == ("living-room-player", "ongoing")
    assert content["template"] == "media"
    assert content["media_title"] == "Snooze"
    assert content["subtitle"] == "SZA"
    assert content["playback_state"] == "playing"
    assert content["position_seconds"] == 47.5
    assert content["duration_seconds"] == 214
    assert content["position_at"] == position_at
    assert content["volume"] == 0.35
    assert content["favorite"] is True
    assert content["image_url"] == IMAGE_URL
    assert content["image_shape"] == "square"
    assert content["image_thumbhash"] == IMAGE_THUMBHASH
    # The controls object arrives nested and intact: slot keys, headers/body on the
    # webhook slots, the custom-scheme favorite, and the extra list in order. The only
    # normalization is the method being upper-cased by the shared http-action schema.
    controls = content["controls"]
    assert set(controls) == set(_MEDIA_CONTROLS)
    assert controls["previous"] == _MEDIA_CONTROLS["previous"]
    assert controls["play_pause"] == {**_MEDIA_CONTROLS["play_pause"], "method": "POST"}
    assert controls["next"] == _MEDIA_CONTROLS["next"]
    assert controls["favorite"] == {"url": "spotify://track/1"}
    assert controls["extra"] == _MEDIA_CONTROLS["extra"]
    assert_valid_activity_content(content, where="update_activity_media")


async def test_update_activity_media_forwards_null_controls_for_removal(hass: HomeAssistant) -> None:
    """A null slot, a null extra list and a null controls object all reach the PATCH body as
    JSON null: the server deep-merges controls, so null is the only way to remove a button
    (or all of them) from Home Assistant again."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_media",
        {"slug": "x", "state": "ongoing", "controls": {"stop": None, "extra": None, "next": _MEDIA_CONTROLS["next"]}},
        blocking=True,
    )
    content = api.update_activity.call_args[0][2]
    assert content["controls"] == {"stop": None, "extra": None, "next": _MEDIA_CONTROLS["next"]}
    assert_valid_activity_content(content, where="update_activity_media null slot")

    api.update_activity.reset_mock()
    await hass.services.async_call(
        DOMAIN, "update_activity_media", {"slug": "x", "state": "ongoing", "controls": None}, blocking=True
    )
    content = api.update_activity.call_args[0][2]
    assert "controls" in content and content["controls"] is None
    assert_valid_activity_content(content, where="update_activity_media null controls")


@pytest.mark.parametrize(
    "field", ["progress", "remaining_time", "url", "secondary_url", "url_action", "secondary_url_action"]
)
async def test_update_activity_media_uses_the_lean_schema(hass: HomeAssistant, field: str) -> None:
    """Media renders none of the generic bar/button fields, so the action does not offer them."""
    api = _mock_api()
    await _setup_entry(hass, api)

    value = {"url": "https://example.com"} if field.endswith("_action") else "https://example.com"
    if field in ("progress", "remaining_time"):
        value = 1
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_media", {"slug": "x", "state": "ongoing", field: value}, blocking=True
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_media_rejects_foreground_control(hass: HomeAssistant) -> None:
    """A media control is always a silent webhook: foreground is not a key the schema knows,
    so the call fails at validation instead of the server 422-ing every update."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid, match="foreground"):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_media",
            {
                "slug": "x",
                "state": "ongoing",
                "controls": {"next": {"url": "https://ha.example.com/api/webhook/pw-next", "foreground": True}},
            },
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


@pytest.mark.parametrize(
    "data",
    [
        {"media_title": "x" * 129},
        {"playback_state": "rewinding"},
        {"position_seconds": -1},
        {"duration_seconds": 0},
        {"duration_seconds": 604801},
        {"position_at": 0},
        {"volume": 1.5},
        {"controls": {"shuffle": {"url": "https://ha.example.com/x"}}},
        {"controls": {"extra": [{"url": "https://ha.example.com/x"}]}},
        {"controls": {"extra": [{"url": "https://ha.example.com/x", "icon": "shuffle"}] * 4}},
        {"controls": {"next": {"url": "homeassistant://navigate/x", "method": "POST"}}},
    ],
)
async def test_update_activity_media_rejects_out_of_contract_values(hass: HomeAssistant, data: dict) -> None:
    """The service schema mirrors the server's media bounds, so a bad value fails locally."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_media", {"slug": "x", "state": "ongoing", **data}, blocking=True
        )
    api.update_activity.assert_not_awaited()


@pytest.mark.parametrize("template", [t for t in SERVICE_TEMPLATES if t != "media"])
async def test_media_fields_are_not_accepted_on_other_templates(hass: HomeAssistant, template: str) -> None:
    """The server 422s media fields off the media template; the per-template schemas never offer them."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            f"update_activity_{template}",
            {**_REQUIRED_FIELDS.get(template, {}), "slug": "x", "state": "ongoing", "media_title": "Snooze"},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


# --- approval ----------------------------------------------------------------

_APPROVAL_OPTIONS = [
    {
        "id": "approve",
        "title": "Approve",
        "style": "primary",
        "url": "https://ha.example.com/api/webhook/approve-gate",
        "headers": {"Authorization": "Bearer secret"},
        "body": '{"gate": "front"}',
    },
    # url-less: the server signs an answer URL into it and records the first tap
    # in the server-owned `answer` field.
    {"id": "deny", "title": "Deny", "style": "destructive"},
]


async def test_update_activity_approval_forwards_fields(hass: HomeAssistant) -> None:
    """update_activity_approval is a pass-through: options, details, source and the
    expiry pair reach the PATCH content unchanged, and the result is something the
    server would accept. The question itself rides state_text -> state."""
    api = _mock_api()
    await _setup_entry(hass, api)

    end_date = int(time.time()) + 600
    await hass.services.async_call(
        DOMAIN,
        "update_activity_approval",
        {
            "slug": "gate-request",
            "state": "ongoing",
            "state_text": "Open the gate?",
            "source": "Home Assistant",
            "details": [
                {"label": "Requested by", "value": "Front gate keypad"},
                {"label": "Zone", "value": "Driveway"},
            ],
            "on_expire": "deny",
            "end_date": end_date,
            "options": _APPROVAL_OPTIONS,
            "tap_action": {"url": "homeassistant://navigate/lovelace/0"},
        },
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    slug, state, content = api.update_activity.call_args[0]
    assert (slug, state) == ("gate-request", "ongoing")
    assert content["template"] == "approval"
    assert content["state"] == "Open the gate?"
    assert content["source"] == "Home Assistant"
    assert content["details"] == [
        {"label": "Requested by", "value": "Front gate keypad"},
        {"label": "Zone", "value": "Driveway"},
    ]
    assert content["on_expire"] == "deny"
    assert content["end_date"] == end_date
    # The options arrive nested and intact: the webhook option keeps its headers and
    # body, and the url-less deny option stays bare for the server to sign.
    assert content["options"] == _APPROVAL_OPTIONS
    assert content["tap_action"] == {"url": "homeassistant://navigate/lovelace/0"}
    assert_valid_activity_content(content, where="update_activity_approval")


async def test_update_activity_approval_defers_merged_content_rules_to_server(hass: HomeAssistant) -> None:
    """on_expire without options may pair with the already-stored end_date (the
    server validates the pairing on the merged content), and details [] is the
    wholesale clearing form: both pass local validation and go out unchanged."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_approval",
        {"slug": "x", "state": "ongoing", "on_expire": "none", "details": []},
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    _, _, content = api.update_activity.call_args[0]
    assert content["on_expire"] == "none"
    assert content["details"] == []
    assert_valid_activity_content(content, where="update_activity_approval")


@pytest.mark.parametrize(
    "field", ["progress", "remaining_time", "url", "secondary_url", "url_action", "secondary_url_action"]
)
async def test_update_activity_approval_uses_the_lean_schema(hass: HomeAssistant, field: str) -> None:
    """Approval renders its own answer buttons and no bar, so the action offers neither."""
    api = _mock_api()
    await _setup_entry(hass, api)

    value = {"url": "https://example.com"} if field.endswith("_action") else "https://example.com"
    if field in ("progress", "remaining_time"):
        value = 1
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_approval", {"slug": "x", "state": "ongoing", field: value}, blocking=True
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_approval_rejects_foreground_option(hass: HomeAssistant) -> None:
    """An approval option is answered silently (or via deep link): foreground is not a
    key the schema knows, so the call fails at validation instead of the server 422-ing."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid, match="foreground"):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_approval",
            {
                "slug": "x",
                "state": "ongoing",
                "options": [
                    {"id": "a", "title": "A", "url": "https://ha.example.com/x", "foreground": True},
                    {"id": "b", "title": "B"},
                ],
            },
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


@pytest.mark.parametrize(
    "data",
    [
        {"options": _APPROVAL_OPTIONS[:1]},
        {"options": [{"id": f"o{i}", "title": "T", "icon": "checkmark"} for i in range(5)]},
        {"options": [{"id": "same", "title": "A"}, {"id": "same", "title": "B"}]},
        {"options": [{"id": "-bad", "title": "A"}, {"id": "ok", "title": "B"}]},
        # \Z, not $: Python's $ would wave "approve\n" through and the server 422s it
        {"options": [{"id": "approve\n", "title": "A"}, {"id": "ok", "title": "B"}]},
        {"options": [{"id": "a" * 65, "title": "A"}, {"id": "ok", "title": "B"}]},
        {"options": [{"id": "a", "title": ""}, {"id": "b", "title": "B"}]},
        {"options": [{"id": "a", "title": "x" * 25}, {"id": "b", "title": "B"}]},
        {"options": [{"id": "a", "title": "A", "style": "danger"}, {"id": "b", "title": "B"}]},
        # three or more buttons render icon-only, so each needs an icon then
        {"options": [{"id": f"o{i}", "title": "T"} for i in range(3)]},
        # HTTP routing keys need an http(s) url to route
        {"options": [{"id": "a", "title": "A", "method": "POST"}, {"id": "b", "title": "B"}]},
        {"options": [{"id": "a", "title": "A", "url": "homeassistant://x", "body": "x"}, {"id": "b", "title": "B"}]},
        {"source": "x" * 25},
        {"details": [{"label": "L", "value": "V"}] * 3},
        {"details": [{"label": "L"}]},
        # on_expire must name one of the options riding the same call; the
        # end_date pairing is the server's (merged content may hold the deadline)
        {
            "on_expire": "missing",
            "end_date": 1755500000,
            "options": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}],
        },
        # answer is server-owned and not a key the schema knows
        {"answer": {"option": "a", "at": 1755500000, "by": "user"}},
    ],
)
async def test_update_activity_approval_rejects_out_of_contract_values(hass: HomeAssistant, data: dict) -> None:
    """The service schema mirrors the server's approval bounds, so a bad value fails locally."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_approval", {"slug": "x", "state": "ongoing", **data}, blocking=True
        )
    api.update_activity.assert_not_awaited()


@pytest.mark.parametrize("template", [t for t in SERVICE_TEMPLATES if t != "approval"])
async def test_approval_fields_are_not_accepted_on_other_templates(hass: HomeAssistant, template: str) -> None:
    """The server 422s approval fields off the approval template; the per-template schemas never offer them."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            f"update_activity_{template}",
            {
                **_REQUIRED_FIELDS.get(template, {}),
                "slug": "x",
                "state": "ongoing",
                "options": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}],
            },
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


# --- checklist ---------------------------------------------------------------

_CHECKLIST_ITEMS = [
    {"id": "meds", "label": "Take vitamins", "checked": True},
    {"id": "plants", "label": "Water the plants", "checked": False},
    # No checked: the server keeps whatever tick it stored for this id.
    {"id": "bins_out-2", "label": "Bins out"},
]


async def test_update_activity_checklist_sends_items(hass: HomeAssistant) -> None:
    """The items reach the PATCH content as sent, an item without checked stays without it,
    and nothing fills progress or the state text (the server does both from the ticks)."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_checklist",
        {
            "slug": "morning",
            "state": "ongoing",
            "items": _CHECKLIST_ITEMS,
            "subtitle": "Before 9:00",
            "icon": "checklist",
            "tap_action": {"url": "homeassistant://navigate/lovelace/0"},
        },
        blocking=True,
    )

    api.update_activity.assert_awaited_once()
    slug, state, content = api.update_activity.call_args[0]
    assert (slug, state) == ("morning", "ongoing")
    assert content == {
        "template": "checklist",
        "items": _CHECKLIST_ITEMS,
        "subtitle": "Before 9:00",
        "icon": "checklist",
        "tap_action": {"url": "homeassistant://navigate/lovelace/0"},
    }
    assert "checked" not in content["items"][2]
    assert_valid_activity_content(content, where="update_activity_checklist")


async def test_update_activity_checklist_sends_auto_end_only_when_given(hass: HomeAssistant) -> None:
    """auto_end false reaches the PATCH; left out, the key stays off so the server keeps its value."""
    api = _mock_api()
    await _setup_entry(hass, api)
    items = [{"id": "a", "label": "A"}]

    for data in ({"auto_end": False}, {}):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_checklist",
            {"slug": "x", "state": "ongoing", "items": items, **data},
            blocking=True,
        )
    sent_off, left_out = (call.args[2] for call in api.update_activity.call_args_list)
    assert sent_off == {"template": "checklist", "items": items, "auto_end": False}
    assert left_out == {"template": "checklist", "items": items}
    assert_valid_activity_content(sent_off, where="update_activity_checklist")


async def test_update_activity_checklist_coerces_yaml_scalars(hass: HomeAssistant) -> None:
    """YAML hands a numeric id over as an int and a tick as yes/no; both reach the wire typed."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_checklist",
        {"slug": "x", "state": "ongoing", "items": [{"id": 1, "label": 2024, "checked": "yes"}]},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["items"] == [{"id": "1", "label": "2024", "checked": True}]
    assert_valid_activity_content(content, where="update_activity_checklist")


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({"items": []}, id="no_items"),
        pytest.param({"items": [{"id": f"i{n}", "label": "L"} for n in range(9)]}, id="nine_items"),
        pytest.param({"items": [{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]}, id="duplicate_id"),
        pytest.param({"items": [{"id": "", "label": "A"}]}, id="empty_id"),
        pytest.param({"items": [{"id": "a" * 17, "label": "A"}]}, id="id_too_long"),
        pytest.param({"items": [{"id": "a b", "label": "A"}]}, id="id_with_space"),
        pytest.param({"items": [{"id": "a.b", "label": "A"}]}, id="id_with_dot"),
        # \Z, not $: Python's $ would let a trailing newline through.
        pytest.param({"items": [{"id": "a\n", "label": "A"}]}, id="id_trailing_newline"),
        pytest.param({"items": [{"label": "A"}]}, id="id_missing"),
        pytest.param({"items": [{"id": None, "label": "A"}]}, id="id_null"),
        pytest.param({"items": [{"id": "a"}]}, id="label_missing"),
        pytest.param({"items": [{"id": "a", "label": ""}]}, id="label_empty"),
        pytest.param({"items": [{"id": "a", "label": None}]}, id="label_null"),
        pytest.param({"items": [{"id": "a", "label": "x" * 41}]}, id="label_too_long"),
        pytest.param({"items": [{"id": "a", "label": "A", "checked": "maybe"}]}, id="checked_not_bool"),
        pytest.param({"items": [{"id": "a", "label": "A", "url": "https://example.com"}]}, id="unknown_item_key"),
        pytest.param({"items": {"id": "a", "label": "A"}}, id="items_not_a_list"),
        pytest.param({"auto_end": "maybe"}, id="auto_end_not_bool"),
        # Server-owned or server-filled, or not drawn on a checklist.
        pytest.param({"tick_url": "https://api.example.com/tick?token=x"}, id="tick_url"),
        pytest.param({"state_text": "1 of 3"}, id="state_text"),
        pytest.param({"progress": 0.5}, id="progress"),
        pytest.param({"url_action": {"url": "https://example.com"}}, id="url_action"),
        pytest.param({"tiles": [{"label": "L", "value": "V"}]}, id="board_tiles"),
    ],
)
async def test_update_activity_checklist_rejects_out_of_contract_values(hass: HomeAssistant, data: dict) -> None:
    """The service schema mirrors the server's checklist bounds, so a bad value fails locally."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_checklist", {"slug": "x", "state": "ongoing", **data}, blocking=True
        )
    api.update_activity.assert_not_awaited()


@pytest.mark.parametrize(
    "template, field",
    [
        *(
            pytest.param(t, {"items": [{"id": "a", "label": "A"}]}, id=f"{t}-items")
            for t in SERVICE_TEMPLATES
            if t != "checklist"
        ),
        # queue shares auto_end with checklist.
        *(
            pytest.param(t, {"auto_end": False}, id=f"{t}-auto_end")
            for t in SERVICE_TEMPLATES
            if t not in ("checklist", "queue")
        ),
    ],
)
async def test_checklist_items_are_not_accepted_on_other_templates(
    hass: HomeAssistant, template: str, field: dict
) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            f"update_activity_{template}",
            {**_REQUIRED_FIELDS.get(template, {}), "slug": "x", "state": "ongoing", **field},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_deprecated_update_activity_takes_checklist_items(hass: HomeAssistant) -> None:
    """The deprecated alias accepts every template's fields, the checklist rows included."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity",
        {"slug": "x", "state": "ongoing", "template": "checklist", "items": [{"id": "a", "label": "A"}]},
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["template"] == "checklist"
    assert content["items"] == [{"id": "a", "label": "A"}]


# --- code --------------------------------------------------------------------


def _assert_patch(api: MagicMock, slug: str, content: dict) -> None:
    """The one PATCH the action made: this slug, ongoing, this content, and no sound, priority or TTLs."""
    api.update_activity.assert_awaited_once()
    assert api.update_activity.call_args.args == (slug, "ongoing", content)
    assert api.update_activity.call_args.kwargs == dict.fromkeys(
        ("sound", "priority", "ended_ttl", "stale_ttl", "dismissal_ttl")
    )


async def test_update_activity_code_sends_exact_patch(hass: HomeAssistant) -> None:
    """The code, QR and deadline reach the PATCH as sent, and nothing the server fills
    (state, progress, start_date, live_progress) is written by the action."""
    api = _mock_api()
    await _setup_entry(hass, api)
    end_date = int(time.time()) + 48 * 3600

    await hass.services.async_call(
        DOMAIN,
        "update_activity_code",
        {
            "slug": "inpost-pickup",
            "state": "ongoing",
            "code": "482 913",
            "qr": "P|48600100200|482913",
            "end_date": end_date,
            "subtitle": "Parcel locker WAW123M",
            "icon": "shippingbox.fill",
            "accent_color": "yellow",
            "tap_action": {"url": "inpost://"},
        },
        blocking=True,
    )

    content = {
        "template": "code",
        "code": "482 913",
        "qr": "P|48600100200|482913",
        "end_date": end_date,
        "subtitle": "Parcel locker WAW123M",
        "icon": "shippingbox.fill",
        "accent_color": "yellow",
        "tap_action": {"url": "inpost://"},
    }
    _assert_patch(api, "inpost-pickup", content)
    assert_valid_activity_content(content, where="update_activity_code")


async def test_update_activity_code_sends_sensitive_only_when_given(hass: HomeAssistant) -> None:
    """Left out, sensitive stays off the PATCH so the server keeps a hidden code hidden;
    true and false go out as sent."""
    api = _mock_api()
    await _setup_entry(hass, api)

    for data in ({}, {"sensitive": True}, {"sensitive": False}):
        await hass.services.async_call(
            DOMAIN, "update_activity_code", {"slug": "x", "state": "ongoing", "code": "735190", **data}, blocking=True
        )
    left_out, hidden, shown = (c.args[2] for c in api.update_activity.call_args_list)
    assert left_out == {"template": "code", "code": "735190"}
    assert hidden == {"template": "code", "code": "735190", "sensitive": True}
    assert shown == {"template": "code", "code": "735190", "sensitive": False}
    for content in (left_out, hidden, shown):
        assert_valid_activity_content(content, where="update_activity_code")


@pytest.mark.parametrize("field", ["end_date", "qr"])
async def test_update_activity_code_sends_a_null_to_drop_a_stored_value(hass: HomeAssistant, field: str) -> None:
    """The merge keeps a stored end_date or qr when a call leaves it out, so the next
    code would inherit the last deadline or QR; None (also what a template renders for
    a missing attribute) goes out as null to drop it."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_code",
        {"slug": "gate-code", "state": "ongoing", "code": "4711", field: None},
        blocking=True,
    )

    content = {"template": "code", "code": "4711", field: None}
    _assert_patch(api, "gate-code", content)
    assert_valid_activity_content(content, where="update_activity_code")


async def test_update_activity_code_names_the_type_of_a_bad_end_date(hass: HomeAssistant) -> None:
    """A deadline that is no number reports the int it expects, not the null it also takes."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid, match="expected int"):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_code",
            {"slug": "x", "state": "ongoing", "code": "1", "end_date": "soon"},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_code_takes_a_numeric_code_as_text(hass: HomeAssistant) -> None:
    """YAML (or a template) hands a numeric code over as an int; it goes out as the string."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN, "update_activity_code", {"slug": "x", "state": "ongoing", "code": 482913}, blocking=True
    )

    assert api.update_activity.call_args.args[2] == {"template": "code", "code": "482913"}


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({}, id="code_missing"),
        pytest.param({"code": ""}, id="code_empty"),
        pytest.param({"code": None}, id="code_null"),
        pytest.param({"code": "x" * 17}, id="code_too_long"),
        pytest.param({"code": "482\n913"}, id="code_newline"),
        pytest.param({"code": "482913\r"}, id="code_carriage_return"),
        pytest.param({"code": "482\u2028913"}, id="code_line_separator"),
        # 43 characters, 86 bytes: the cap counts bytes.
        pytest.param({"code": "1", "qr": "\u00e9" * 43}, id="qr_over_84_bytes"),
        pytest.param({"code": "1", "sensitive": "maybe"}, id="sensitive_not_bool"),
        # Server-filled on this template.
        pytest.param({"code": "1", "state_text": "482 913"}, id="state_text"),
        pytest.param({"code": "1", "progress": 0}, id="progress"),
        pytest.param({"code": "1", "start_date": 1795698000}, id="start_date"),
        pytest.param({"code": "1", "live_progress": True}, id="live_progress"),
        # The card has no buttons and no alarm.
        pytest.param({"code": "1", "url": "https://example.com"}, id="url"),
        pytest.param({"code": "1", "url_action": {"url": "https://example.com"}}, id="url_action"),
        pytest.param({"code": "1", "secondary_url_action": {"url": "https://example.com"}}, id="secondary_url_action"),
        pytest.param({"code": "1", "alarm": True}, id="alarm"),
        pytest.param({"code": "1", "image_url": IMAGE_URL}, id="image_url"),
        pytest.param({"code": "1", "rows": [{"label": "A"}]}, id="queue_rows"),
    ],
)
async def test_update_activity_code_rejects_out_of_contract_values(hass: HomeAssistant, data: dict) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_code", {"slug": "x", "state": "ongoing", **data}, blocking=True
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_code_accepts_the_caps(hass: HomeAssistant) -> None:
    """16 characters of code (spaces count) and 84 bytes of QR are still in."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_code",
        {"slug": "x", "state": "ongoing", "code": "WDJB MJHT-1234 5", "qr": "\u00e9" * 42},
        blocking=True,
    )

    content = api.update_activity.call_args.args[2]
    assert content["code"] == "WDJB MJHT-1234 5"
    assert_valid_activity_content(content, where="update_activity_code")


# --- queue -------------------------------------------------------------------

_QUEUE_ROWS = [
    {"label": "Washer", "status": "active", "progress": 0.6, "value": "24 min"},
    {"label": "Dryer", "status": "pending"},
    # No status: the server reads it as active.
    {"label": "Dishwasher", "progress": 0.1},
    {"label": "Oven", "status": "done"},
    {"label": "Robot vacuum", "status": "failed", "value": "stuck"},
]


async def test_update_activity_queue_sends_exact_patch(hass: HomeAssistant) -> None:
    """Rows, their look and order and both buttons reach the PATCH as sent; progress and
    the state text are the server's to fill."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_queue",
        {
            "slug": "laundry",
            "state": "ongoing",
            "rows": _QUEUE_ROWS,
            "row_progress": "ring",
            "order": "status",
            "auto_end": False,
            "subtitle": "Laundry day",
            "icon": "washer",
            "url_action": {
                "url": "https://ha.example.com/api/webhook/pause-washer",
                "title": "Pause",
                "method": "POST",
            },
            "secondary_url_action": {"url": "homeassistant://navigate/lovelace/laundry", "title": "Open"},
        },
        blocking=True,
    )

    content = {
        "template": "queue",
        "rows": _QUEUE_ROWS,
        "row_progress": "ring",
        "order": "status",
        "auto_end": False,
        "subtitle": "Laundry day",
        "icon": "washer",
        "url_action": {"url": "https://ha.example.com/api/webhook/pause-washer", "title": "Pause", "method": "POST"},
        "secondary_url_action": {"url": "homeassistant://navigate/lovelace/laundry", "title": "Open"},
    }
    _assert_patch(api, "laundry", content)
    assert_valid_activity_content(content, where="update_activity_queue")


async def test_update_activity_queue_sends_auto_end_only_when_given(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)
    rows = [{"label": "Washer"}]

    for data in ({"auto_end": True}, {}):
        await hass.services.async_call(
            DOMAIN, "update_activity_queue", {"slug": "x", "state": "ongoing", "rows": rows, **data}, blocking=True
        )
    sent, left_out = (c.args[2] for c in api.update_activity.call_args_list)
    assert sent == {"template": "queue", "rows": rows, "auto_end": True}
    assert left_out == {"template": "queue", "rows": rows}


async def test_update_activity_queue_coerces_yaml_scalars(hass: HomeAssistant) -> None:
    """A numeric label or value and a progress written as text reach the wire typed."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_queue",
        {"slug": "x", "state": "ongoing", "rows": [{"label": 2024, "progress": "0.5", "value": 12}]},
        blocking=True,
    )

    content = api.update_activity.call_args.args[2]
    assert content["rows"] == [{"label": "2024", "progress": 0.5, "value": "12"}]
    assert_valid_activity_content(content, where="update_activity_queue")


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({"rows": []}, id="no_rows"),
        pytest.param({"rows": [{"label": f"r{n}"} for n in range(9)]}, id="nine_rows"),
        pytest.param({"rows": {"label": "A"}}, id="rows_not_a_list"),
        pytest.param({"rows": [{"status": "done"}]}, id="label_missing"),
        pytest.param({"rows": [{"label": ""}]}, id="label_empty"),
        pytest.param({"rows": [{"label": None}]}, id="label_null"),
        pytest.param({"rows": [{"label": "x" * 41}]}, id="label_too_long"),
        pytest.param({"rows": [{"label": "A", "status": "running"}]}, id="status_unknown"),
        pytest.param({"rows": [{"label": "A", "progress": 1.5}]}, id="progress_above_1"),
        pytest.param({"rows": [{"label": "A", "progress": -0.1}]}, id="progress_below_0"),
        pytest.param({"rows": [{"label": "A", "progress": "nan"}]}, id="progress_nan"),
        pytest.param({"rows": [{"label": "A", "value": "x" * 17}]}, id="value_too_long"),
        pytest.param({"rows": [{"label": "A", "url_action": {"url": "https://example.com"}}]}, id="row_button"),
        pytest.param({"row_progress": "dots"}, id="row_progress_unknown"),
        pytest.param({"order": "name"}, id="order_unknown"),
        pytest.param({"auto_end": "maybe"}, id="auto_end_not_bool"),
        # Server-filled on this template, or not drawn on a queue.
        pytest.param({"state_text": "3 of 7"}, id="state_text"),
        pytest.param({"progress": 0.5}, id="progress"),
        pytest.param({"live_progress": True}, id="live_progress"),
        pytest.param({"url": "https://example.com"}, id="url"),
        pytest.param({"secondary_url": "https://example.com"}, id="secondary_url"),
        pytest.param({"tiles": [{"label": "L", "value": "V"}]}, id="board_tiles"),
        pytest.param({"items": [{"id": "a", "label": "A"}]}, id="checklist_items"),
        pytest.param({"image_url": IMAGE_URL}, id="image_url"),
        pytest.param({"code": "1"}, id="code"),
    ],
)
async def test_update_activity_queue_rejects_out_of_contract_values(hass: HomeAssistant, data: dict) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_queue", {"slug": "x", "state": "ongoing", **data}, blocking=True
        )
    api.update_activity.assert_not_awaited()


@pytest.mark.parametrize(
    "template, field",
    [
        *(
            pytest.param(t, field, id=f"{t}-{next(iter(field))}")
            for t in SERVICE_TEMPLATES
            if t != "code"
            for field in ({"code": "1"}, {"qr": "x"}, {"sensitive": False})
        ),
        *(
            pytest.param(t, field, id=f"{t}-{next(iter(field))}")
            for t in SERVICE_TEMPLATES
            if t != "queue"
            for field in ({"rows": [{"label": "A"}]}, {"row_progress": "bar"}, {"order": "sender"})
        ),
    ],
)
async def test_code_and_queue_fields_are_not_accepted_on_other_templates(
    hass: HomeAssistant, template: str, field: dict
) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            f"update_activity_{template}",
            {**_REQUIRED_FIELDS.get(template, {}), "slug": "x", "state": "ongoing", **field},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


# --- gauge thresholds --------------------------------------------------------


async def test_update_activity_gauge_sends_thresholds(hass: HomeAssistant) -> None:
    """One threshold is the target; the list goes out as sent, a numeric label as text."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN,
        "update_activity_gauge",
        {
            "slug": "living-room",
            "state": "ongoing",
            "value": 19.5,
            "min_value": 10,
            "max_value": 30,
            "unit": "C",
            "thresholds": [{"value": "21", "label": 21, "color": "orange"}],
        },
        blocking=True,
    )

    content = api.update_activity.call_args.args[2]
    assert content["thresholds"] == [{"value": 21.0, "label": "21", "color": "orange"}]
    assert_valid_activity_content(content, where="update_activity_gauge")


@pytest.mark.parametrize(
    "thresholds",
    [
        pytest.param([{"value": float(i)} for i in range(5)], id="five"),
        pytest.param([{"label": "Target"}], id="value_missing"),
        pytest.param([{"value": "warm"}], id="value_not_a_number"),
        pytest.param([{"value": "nan"}], id="value_nan_string"),
        pytest.param([{"value": float("nan")}], id="value_nan"),
        pytest.param([{"value": "inf"}], id="value_inf"),
        pytest.param([{"value": float("-inf")}], id="value_negative_inf"),
        pytest.param([{"value": 21, "label": "x" * 13}], id="label_too_long"),
        pytest.param([{"value": 21, "style": "dashed"}], id="unknown_key"),
        pytest.param({"value": 21}, id="not_a_list"),
    ],
)
async def test_update_activity_gauge_rejects_out_of_contract_thresholds(hass: HomeAssistant, thresholds) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_gauge",
            {"slug": "x", "state": "ongoing", "thresholds": thresholds},
            blocking=True,
        )
    api.update_activity.assert_not_awaited()


async def test_update_activity_gauge_takes_four_zone_marks(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)
    marks = [{"value": v} for v in (20.0, 40.0, 60.0, 80.0)]

    await hass.services.async_call(
        DOMAIN,
        "update_activity_gauge",
        {"slug": "x", "state": "ongoing", "value": 50, "min_value": 0, "max_value": 100, "thresholds": marks},
        blocking=True,
    )

    content = api.update_activity.call_args.args[2]
    assert content["thresholds"] == marks
    assert_valid_activity_content(content, where="update_activity_gauge")


# --- image trio + generate_thumbhash ----------------------------------------


@pytest.mark.parametrize("template", ["generic", "steps"])
async def test_update_activity_accepts_the_image_trio(hass: HomeAssistant, template: str) -> None:
    """Both image-slot templates pass the trio through to the PATCH content untouched."""
    api = _mock_api()
    await _setup_entry(hass, api)

    data = {
        "slug": "g",
        "state": "ongoing",
        "image_url": IMAGE_URL,
        "image_shape": "poster",
        "image_thumbhash": IMAGE_THUMBHASH,
    }
    if template == "steps":
        data |= {"total_steps": 3, "current_step": 1}

    await hass.services.async_call(DOMAIN, f"update_activity_{template}", data, blocking=True)

    content = api.update_activity.call_args[0][2]
    assert content["image_url"] == IMAGE_URL
    assert content["image_shape"] == "poster"
    assert content["image_thumbhash"] == IMAGE_THUMBHASH
    assert_valid_activity_content(content, where=f"update_activity_{template} image")


@pytest.mark.parametrize("template", ["generic", "steps"])
@pytest.mark.parametrize("field", ["image_url", "image_shape", "image_thumbhash"])
async def test_update_activity_passes_an_empty_image_field_through_as_a_clear(
    hass: HomeAssistant, template: str, field: str
) -> None:
    """The server reads "" as "remove this".

    Every image validator refuses "" on its own, so without an explicit carve-out an
    automation could put artwork on an activity and never take it off again.
    """
    api = _mock_api()
    await _setup_entry(hass, api)

    data = {"slug": "g", "state": "ongoing", field: ""}
    if template == "steps":
        data |= {"total_steps": 3, "current_step": 1}

    await hass.services.async_call(DOMAIN, f"update_activity_{template}", data, blocking=True)

    content = api.update_activity.call_args[0][2]
    assert content[field] == ""
    assert_valid_activity_content(content, where=f"update_activity_{template} cleared {field}")


async def test_update_activity_treats_a_whitespace_only_image_url_as_a_clear(hass: HomeAssistant) -> None:
    """A value trimmed to nothing is the same request as an empty one, as in the config flow."""
    api = _mock_api()
    await _setup_entry(hass, api)

    await hass.services.async_call(
        DOMAIN, "update_activity_generic", {"slug": "g", "state": "ongoing", "image_url": "   "}, blocking=True
    )

    content = api.update_activity.call_args[0][2]
    assert content["image_url"] == ""
    # An empty URL is not something to go and hash.
    assert "image_thumbhash" not in content


async def test_update_activity_trims_a_padded_image_url(hass: HomeAssistant) -> None:
    """Stray whitespace around a pasted URL is trimmed, not rejected as a control char."""
    api = _mock_api()
    await _setup_entry(hass, api)

    body = png_bytes()
    with patch_image_download(body):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "g", "state": "ongoing", "image_url": f"  {IMAGE_URL}  "},
            blocking=True,
        )

    content = api.update_activity.call_args[0][2]
    assert content["image_url"] == IMAGE_URL
    assert content["image_thumbhash"] == expected_thumbhash(body)


@pytest.mark.parametrize("template", ["countdown", "alert", "gauge", "timeline", "board", "log"])
async def test_update_activity_rejects_image_fields_off_their_templates(hass: HomeAssistant, template: str) -> None:
    """The server 422s the trio elsewhere; the schema has to say so before the request."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            f"update_activity_{template}",
            {"slug": "g", "state": "ongoing", "image_url": IMAGE_URL},
            blocking=True,
        )
    api.update_activity.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        pytest.param("image_url", "http://example.com/a.jpg", id="url_not_https"),
        pytest.param("image_url", "https:///a.jpg", id="url_no_host"),
        pytest.param("image_url", "https://u:p@example.com/a.jpg", id="url_userinfo"),
        pytest.param("image_shape", "oval", id="shape_not_in_enum"),
        pytest.param("image_thumbhash", "3gYKnZp4iHiAeHiHiHiId4B1CPe", id="hash_unpadded"),
        pytest.param("image_thumbhash", "A" * (IMAGE_THUMBHASH_MAX + 4), id="hash_too_long"),
    ],
)
async def test_update_activity_rejects_invalid_image_values(hass: HomeAssistant, field: str, value: str) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "update_activity_generic", {"slug": "g", "state": "ongoing", field: value}, blocking=True
        )
    api.update_activity.assert_not_called()


async def test_update_activity_derives_a_missing_thumbhash(hass: HomeAssistant) -> None:
    """An automation naming a picture should not also have to hash it."""
    api = _mock_api()
    await _setup_entry(hass, api)

    body = png_bytes()
    with patch_image_download(body):
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "g", "state": "ongoing", "image_url": IMAGE_URL},
            blocking=True,
        )

    content = api.update_activity.call_args[0][2]
    assert content["image_thumbhash"] == expected_thumbhash(body)
    assert_valid_activity_content(content, where="update_activity_generic derived thumbhash")


async def test_update_activity_still_pushes_when_hashing_fails(hass: HomeAssistant) -> None:
    """A picture that cannot be fetched costs the artwork fallback, not the update."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with patch_image_fetch_failure():
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "g", "state": "ongoing", "image_url": IMAGE_URL},
            blocking=True,
        )

    content = api.update_activity.call_args[0][2]
    assert content["image_url"] == IMAGE_URL
    assert "image_thumbhash" not in content
    assert_valid_activity_content(content, where="update_activity_generic failed thumbhash")


async def test_generate_thumbhash_returns_a_hash_for_a_url(hass: HomeAssistant) -> None:
    """Response-only action: it touches no activity and hands back a pasteable value."""
    api = _mock_api()
    await _setup_entry(hass, api)

    body = png_bytes(30, 20)
    with patch_image_download(body):
        result = await hass.services.async_call(
            DOMAIN,
            "generate_thumbhash",
            {"image_url": "http://192.168.1.50/snapshot.jpg"},
            blocking=True,
            return_response=True,
        )

    assert result == {"thumbhash": expected_thumbhash(body)}
    api.update_activity.assert_not_called()


async def test_generate_thumbhash_returns_a_hash_for_a_path(hass: HomeAssistant, tmp_path) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    body = png_bytes()
    target = tmp_path / "cover.png"
    target.write_bytes(body)
    with patch.object(hass.config, "is_allowed_path", return_value=True):
        result = await hass.services.async_call(
            DOMAIN, "generate_thumbhash", {"image_path": str(target)}, blocking=True, return_response=True
        )

    assert result == {"thumbhash": expected_thumbhash(body)}


async def test_generate_thumbhash_reports_failures(hass: HomeAssistant) -> None:
    """Unlike the automatic path, an explicit request has to say why it did not work."""
    api = _mock_api()
    await _setup_entry(hass, api)

    with patch_image_fetch_failure(), pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "generate_thumbhash", {"image_url": IMAGE_URL}, blocking=True, return_response=True
        )


async def test_generate_thumbhash_shows_why_to_admins_only(
    hass: HomeAssistant, hass_admin_user, hass_read_only_user, caplog: pytest.LogCaptureFixture
) -> None:
    """A non-admin still gets hashes (dashboard scripts), but not the fetch error detail."""
    api = _mock_api()
    await _setup_entry(hass, api)

    async def _error_for(context: Context) -> str:
        with patch_image_fetch_failure(), pytest.raises(ServiceValidationError) as excinfo:
            await hass.services.async_call(
                DOMAIN,
                "generate_thumbhash",
                {"image_url": "http://192.168.1.50/snapshot.jpg"},
                blocking=True,
                return_response=True,
                context=context,
            )
        return excinfo.value.translation_placeholders["error"]

    assert "192.168.1.50" in await _error_for(Context(user_id=hass_admin_user.id))
    assert "192.168.1.50" in await _error_for(Context())
    caplog.clear()
    assert await _error_for(Context(user_id=hass_read_only_user.id)) == "could not fetch or decode the image"
    assert "192.168.1.50" in caplog.text


async def test_generate_thumbhash_requires_exactly_one_source(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "generate_thumbhash", {}, blocking=True, return_response=True)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "generate_thumbhash",
            {"image_url": IMAGE_URL, "image_path": "/config/www/a.jpg"},
            blocking=True,
            return_response=True,
        )


# --- Home Assistant paths in urls ---

_EXTERNAL_URL = "https://ha.example.com"


async def test_send_notification_resolves_paths_against_the_external_url(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = _EXTERNAL_URL

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "Kitchen",
            "body": "Leak detected",
            "url": "/lovelace/kitchen",
            "actions": [
                {"id": "open", "title": "Open", "url": "/lovelace/kitchen?tab=water", "foreground": True},
                # A path is http(s) once resolved, so it can be a silent webhook.
                {"id": "valve", "title": "Close valve", "url": "/api/webhook/close-valve", "method": "post"},
                {"id": "ack", "title": "OK"},
            ],
        },
        blocking=True,
    )

    kwargs = api.create_notification.call_args.kwargs
    assert kwargs["url"] == "https://ha.example.com/lovelace/kitchen"
    assert [action.get("url") for action in kwargs["actions"]] == [
        "https://ha.example.com/lovelace/kitchen?tab=water",
        "https://ha.example.com/api/webhook/close-valve",
        None,
    ]
    assert kwargs["actions"][1]["method"] == "POST"


async def test_send_notification_keeps_absolute_urls_without_an_external_url(hass: HomeAssistant) -> None:
    """Full URLs never need the external URL, so a setup without one sends them as before."""
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = None

    with patch("custom_components.pushward.get_url") as get_url:
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {
                "title": "t",
                "body": "b",
                "url": "https://example.com/a",
                "actions": [{"id": "app", "title": "App", "url": "homeassistant://navigate/lovelace/0"}],
            },
            blocking=True,
        )

    get_url.assert_not_called()
    kwargs = api.create_notification.call_args.kwargs
    assert kwargs["url"] == "https://example.com/a"
    assert kwargs["actions"][0]["url"] == "homeassistant://navigate/lovelace/0"


@pytest.mark.parametrize(
    "data",
    [
        {"url": "/lovelace/kitchen"},
        {"actions": [{"id": "open", "title": "Open", "url": "/lovelace/kitchen"}]},
    ],
)
async def test_a_path_without_an_external_url_is_refused(hass: HomeAssistant, data: dict) -> None:
    """The internal URL does not count: the phone may be away from home when it is tapped."""
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = None
    hass.config.internal_url = "http://192.168.1.10:8123"

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(DOMAIN, "send_notification", {"title": "t", "body": "b", **data}, blocking=True)

    assert exc_info.value.translation_key == "external_url_required"
    assert exc_info.value.translation_placeholders == {"path": "/lovelace/kitchen"}
    api.create_notification.assert_not_awaited()


async def test_a_path_resolves_against_the_cloud_url(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    with patch("custom_components.pushward.get_url", return_value="https://abc.ui.nabu.casa") as get_url:
        await hass.services.async_call(
            DOMAIN, "send_notification", {"title": "t", "body": "b", "url": "/lovelace/0"}, blocking=True
        )

    get_url.assert_called_once_with(hass, allow_internal=False, allow_ip=True)
    assert api.create_notification.call_args.kwargs["url"] == "https://abc.ui.nabu.casa/lovelace/0"


@pytest.mark.parametrize("url", ["//evil.example.com/x", "lovelace/kitchen"])
async def test_only_a_single_leading_slash_makes_a_path(hass: HomeAssistant, url: str) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = _EXTERNAL_URL

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {"title": "t", "body": "b", "url": url},
            blocking=True,
        )


async def test_a_path_too_long_once_resolved_is_refused(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = _EXTERNAL_URL
    path = "/" + "a" * (MAX_URL_LEN - 1)

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(
            DOMAIN,
            "update_activity_generic",
            {"slug": "ha-washer", "state": "ongoing", "url": path},
            blocking=True,
        )

    assert exc_info.value.translation_key == "ha_path_invalid"
    api.update_activity.assert_not_awaited()


async def test_update_activity_resolves_every_action_path(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = _EXTERNAL_URL

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {
            "slug": "ha-washer",
            "state": "ongoing",
            "state_text": "Running",
            "progress": 0.5,
            "url": "/lovelace/laundry",
            "secondary_url": "https://example.com/manual",
            "tap_action": {"url": "/api/webhook/pause-washer", "foreground": False},
            "url_action": {"url": "/lovelace/laundry", "title": "Open"},
            "secondary_url_action": {"url": "homeassistant://navigate/energy", "title": "Energy"},
        },
        blocking=True,
    )

    content = api.update_activity.call_args[0][2]
    assert content["url"] == "https://ha.example.com/lovelace/laundry"
    assert content["secondary_url"] == "https://example.com/manual"
    assert content["tap_action"] == {"url": "https://ha.example.com/api/webhook/pause-washer", "foreground": False}
    assert content["url_action"]["url"] == "https://ha.example.com/lovelace/laundry"
    assert content["secondary_url_action"]["url"] == "homeassistant://navigate/energy"
    assert_valid_activity_content(content, where="update_activity_generic")


async def test_update_activity_resolves_tile_control_and_option_paths(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = _EXTERNAL_URL

    await hass.services.async_call(
        DOMAIN,
        "update_activity_board",
        {
            "slug": "home-board",
            "state": "ongoing",
            "tiles": [
                {"label": "Garage", "value": "Open", "url_action": {"url": "/lovelace/garage"}},
                {"label": "Temp", "value": "21"},
            ],
        },
        blocking=True,
    )
    tiles = api.update_activity.call_args[0][2]["tiles"]
    assert tiles[0]["url_action"]["url"] == "https://ha.example.com/lovelace/garage"
    assert "url_action" not in tiles[1]

    await hass.services.async_call(
        DOMAIN,
        "update_activity_media",
        {
            "slug": "living-room-player",
            "state": "ongoing",
            "controls": {
                "play_pause": {"url": "/api/webhook/pw-toggle"},
                "stop": None,
                "extra": [{"url": "/api/webhook/pw-shuffle", "icon": "shuffle"}],
            },
        },
        blocking=True,
    )
    controls = api.update_activity.call_args[0][2]["controls"]
    assert controls["play_pause"]["url"] == "https://ha.example.com/api/webhook/pw-toggle"
    assert controls["stop"] is None
    assert controls["extra"][0]["url"] == "https://ha.example.com/api/webhook/pw-shuffle"

    await hass.services.async_call(
        DOMAIN,
        "update_activity_approval",
        {
            "slug": "gate-request",
            "state": "ongoing",
            "state_text": "Open the gate?",
            "options": [
                {"id": "approve", "title": "Approve", "url": "/api/webhook/approve-gate"},
                {"id": "deny", "title": "Deny"},
            ],
        },
        blocking=True,
    )
    content = api.update_activity.call_args[0][2]
    assert content["options"][0]["url"] == "https://ha.example.com/api/webhook/approve-gate"
    assert "url" not in content["options"][1]
    assert_valid_activity_content(content, where="update_activity_approval")


_HTTP_EXTERNAL_URL = "http://ha.example.com:8123"


@pytest.mark.parametrize(
    ("service", "data"),
    [
        (
            "send_notification",
            {"actions": [{"id": "valve", "title": "Close", "url": "/api/webhook/close-valve", "method": "post"}]},
        ),
        # No method: still a silent GET, since only foreground opens the url.
        ("send_notification", {"actions": [{"id": "ping", "title": "Ping", "url": "/api/webhook/ping"}]}),
        ("update_activity_generic", {"tap_action": {"url": "/api/webhook/pause-washer"}}),
        ("update_activity_generic", {"url_action": {"url": "/api/webhook/pause-washer", "title": "Pause"}}),
        (
            "update_activity_board",
            {"tiles": [{"label": "Garage", "value": "Open", "url_action": {"url": "/api/webhook/garage"}}]},
        ),
        ("update_activity_media", {"controls": {"play_pause": {"url": "/api/webhook/pw-toggle"}}}),
        ("update_activity_media", {"controls": {"extra": [{"url": "/api/webhook/pw-shuffle", "icon": "shuffle"}]}}),
        (
            "update_activity_approval",
            {
                "state_text": "Open the gate?",
                "options": [
                    {"id": "approve", "title": "Approve", "url": "/api/webhook/approve-gate"},
                    {"id": "deny", "title": "Deny"},
                ],
            },
        ),
    ],
)
async def test_a_silent_path_needs_an_https_url(hass: HomeAssistant, service: str, data: dict) -> None:
    """The phone sends a background request only over https, so an http external URL cannot carry one."""
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = _HTTP_EXTERNAL_URL
    if service == "send_notification":
        data = {"title": "t", "body": "b", **data}
    else:
        data = {"slug": "pw-test", "state": "ongoing", **data}

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(DOMAIN, service, data, blocking=True)

    assert exc_info.value.translation_key == "https_external_url_required"
    assert exc_info.value.translation_placeholders["path"].startswith("/api/webhook/")
    api.create_notification.assert_not_awaited()
    api.update_activity.assert_not_awaited()


async def test_an_opened_path_keeps_an_http_external_url(hass: HomeAssistant) -> None:
    """A url the phone opens in the browser may be http; only background requests need https."""
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = _HTTP_EXTERNAL_URL

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "t",
            "body": "b",
            "url": "/lovelace/kitchen",
            "actions": [{"id": "open", "title": "Open", "url": "/lovelace/kitchen", "foreground": True}],
        },
        blocking=True,
    )
    kwargs = api.create_notification.call_args.kwargs
    assert kwargs["url"] == "http://ha.example.com:8123/lovelace/kitchen"
    assert kwargs["actions"][0]["url"] == "http://ha.example.com:8123/lovelace/kitchen"

    await hass.services.async_call(
        DOMAIN,
        "update_activity_generic",
        {
            "slug": "ha-washer",
            "state": "ongoing",
            "url": "/lovelace/laundry",
            "secondary_url": "/lovelace/energy",
            "tap_action": {"url": "/lovelace/laundry", "foreground": True},
        },
        blocking=True,
    )
    content = api.update_activity.call_args[0][2]
    assert content["url"] == "http://ha.example.com:8123/lovelace/laundry"
    assert content["secondary_url"] == "http://ha.example.com:8123/lovelace/energy"
    assert content["tap_action"]["url"] == "http://ha.example.com:8123/lovelace/laundry"


async def test_a_silent_path_moves_to_the_cloud_url_when_the_external_url_is_http(hass: HomeAssistant) -> None:
    api = _mock_api()
    await _setup_entry(hass, api)

    def fake_get_url(_hass, *, allow_internal, allow_ip=None, require_ssl=False):
        # get_url(require_ssl=True) skips an http external URL and falls back to the Cloud URL.
        return "https://abc.ui.nabu.casa" if require_ssl else _HTTP_EXTERNAL_URL

    with patch("custom_components.pushward.get_url", side_effect=fake_get_url):
        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {
                "title": "t",
                "body": "b",
                "url": "/lovelace/kitchen",
                "actions": [
                    {"id": "valve", "title": "Close", "url": "/api/webhook/close-valve", "method": "post"},
                    {"id": "ping", "title": "Ping", "url": "/api/webhook/ping"},
                ],
            },
            blocking=True,
        )

    kwargs = api.create_notification.call_args.kwargs
    assert kwargs["url"] == "http://ha.example.com:8123/lovelace/kitchen"
    assert [action["url"] for action in kwargs["actions"]] == [
        "https://abc.ui.nabu.casa/api/webhook/close-valve",
        "https://abc.ui.nabu.casa/api/webhook/ping",
    ]


async def test_an_https_external_url_on_an_ip_is_used(hass: HomeAssistant) -> None:
    """get_url skips an IP external URL by default once Home Assistant serves TLS itself,
    and its require_ssl skips one always, so neither path may lean on those defaults."""
    api = _mock_api()
    await _setup_entry(hass, api)
    hass.config.external_url = "https://203.0.113.7:8123"
    hass.config.api = MagicMock(use_ssl=True)

    await hass.services.async_call(
        DOMAIN,
        "send_notification",
        {
            "title": "t",
            "body": "b",
            "url": "/lovelace/kitchen",
            "actions": [{"id": "valve", "title": "Close", "url": "/api/webhook/close-valve", "method": "post"}],
        },
        blocking=True,
    )

    kwargs = api.create_notification.call_args.kwargs
    assert kwargs["url"] == "https://203.0.113.7:8123/lovelace/kitchen"
    assert kwargs["actions"][0]["url"] == "https://203.0.113.7:8123/api/webhook/close-valve"


async def test_a_path_url_is_resolved_before_it_is_sealed(hass: HomeAssistant) -> None:
    """With an e2e key the url travels only inside the envelope, so it has to be a full URL by then."""
    e2e_key = bytes(range(32))
    session = make_mock_session(make_mock_response(201, json_body={"id": 7}))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="PushWard",
        data={CONF_SERVER_URL: DEFAULT_SERVER_URL, CONF_INTEGRATION_KEY: MOCK_INTEGRATION_KEY},
        options={CONF_E2E_KEY: e2e_key.hex()},
        version=2,
        unique_id=DOMAIN,
    )
    entry.add_to_hass(hass)
    hass.config.external_url = _EXTERNAL_URL
    with (
        patch("custom_components.pushward.async_get_clientsession", return_value=session),
        patch.object(PushWardApiClient, "get_me", AsyncMock(return_value=make_usage_payload())),
        patch.object(PushWardApiClient, "list_mutes", AsyncMock(return_value=[])),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        await hass.services.async_call(
            DOMAIN,
            "send_notification",
            {
                "title": "Kitchen",
                "body": "Leak detected",
                "url": "/lovelace/kitchen",
                "actions": [{"id": "open", "title": "Open", "url": "/lovelace/kitchen", "foreground": True}],
            },
            blocking=True,
        )

    body = session.request.call_args.kwargs["json"]
    assert_valid_notification_request(body)
    assert "url" not in body
    assert open_envelope(e2e_key, body["encrypted"])["url"] == "https://ha.example.com/lovelace/kitchen"
    assert body["actions"][0]["url"] == "https://ha.example.com/lovelace/kitchen"
