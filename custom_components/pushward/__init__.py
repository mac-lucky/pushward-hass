"""PushWard integration for Home Assistant."""

from __future__ import annotations

import asyncio
import copy
import logging
import math
from collections.abc import Callable, Coroutine
from contextlib import contextmanager
from datetime import timedelta
from functools import partial
from typing import Any
from urllib.parse import urlparse

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_CONFIG_ENTRY_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .activity_manager import ActivityManager, build_history_store
from .answer_stream import AnswerStream, build_answer_store
from .api import (
    PushWardAccountPermissionError,
    PushWardApiClient,
    PushWardApiError,
    PushWardForbiddenError,
    PushWardNotFoundError,
    PushWardQuotaExceededError,
)
from .const import (
    ACK_ACTION_ID,
    ACK_ACTION_TITLE_MAX,
    ACK_EXPIRE_SECONDS_MAX,
    ACK_EXPIRE_SECONDS_MIN,
    ACK_REPEAT_SECONDS_MAX,
    ACK_REPEAT_SECONDS_MIN,
    ACTIVITY_STATE_ENDED,
    ACTIVITY_STATES,
    ACTIVITY_TTL_MAX,
    ACTIVITY_TTL_MIN,
    ANSWER_DEFAULT_TIMEOUT,
    ANSWER_MAX_TIMEOUT,
    APPROVAL_DETAIL_LABEL_MAX,
    APPROVAL_DETAIL_VALUE_MAX,
    APPROVAL_DETAILS_MAX,
    APPROVAL_OPTION_ID_PATTERN,
    APPROVAL_OPTION_STYLES,
    APPROVAL_OPTION_TITLE_MAX,
    APPROVAL_OPTIONS_MAX,
    APPROVAL_OPTIONS_MIN,
    APPROVAL_SOURCE_MAX,
    BOARD_MAX_TILES,
    BOARD_TILE_ICON_MAX,
    BOARD_TILE_LABEL_MAX,
    BOARD_TILE_UNIT_MAX,
    BOARD_TILE_VALUE_MAX,
    BOARD_TRENDS,
    CHECKLIST_ITEM_ID_PATTERN,
    CHECKLIST_ITEM_LABEL_MAX,
    CHECKLIST_ITEMS_MAX,
    CHECKLIST_ITEMS_MIN,
    CODE_LINE_BREAKS,
    CODE_MAX,
    CODE_QR_MAX_BYTES,
    COMPACT_TRAILING_ICON_PATTERN,
    CONF_E2E_KEY,
    CONF_ENTITY_ID,
    CONF_INTEGRATION_KEY,
    CONF_SERVER_URL,
    CONF_SLUG,
    CONF_SUBENTRY_ID,
    COUNTDOWN_DIRECTION_DOWN,
    COUNTDOWN_DIRECTION_UP,
    COUNTDOWN_DIRECTIONS,
    COUNTDOWN_DOWN_ONLY_FIELDS,
    DEFAULT_PRIORITY,
    DISMISSAL_TTL_MAX,
    DISMISSAL_TTL_MIN,
    DOMAIN,
    GAUGE_THRESHOLDS_MAX,
    IMAGE_SHAPES,
    LOG_LEVELS,
    LOG_LINE_TEXT_MAX,
    LOG_MAX_LINES,
    MAX_COMPACT_LABEL_LEN,
    MAX_COMPACT_TRAILING_ICON_LEN,
    MAX_COMPACT_TRAILING_LABEL_LEN,
    MAX_SEVERITY_LABEL_LEN,
    MAX_TAP_ACTION_BODY_LEN,
    MAX_TAP_ACTION_ICON_LEN,
    MAX_TAP_ACTION_TITLE_LEN,
    MAX_TEXT_INPUT_LABEL_LEN,
    MAX_URL_LEN,
    MEDIA_CONTROL_SLOTS,
    MEDIA_DURATION_MAX,
    MEDIA_EXTRA_CONTROLS_MAX,
    MEDIA_TITLE_MAX,
    MUTE_APPLIES_TO,
    MUTE_LABEL_MAX,
    MUTE_MODES,
    MUTE_TARGET_ALL,
    MUTE_TARGET_MAX,
    NOTIFICATION_ACTIONS_MAX,
    NOTIFICATION_LEVELS,
    NOTIFICATION_TAGS_MAX,
    PLAYBACK_STATES,
    PRIORITY_MAX,
    PRIORITY_MIN,
    QUEUE_ORDERS,
    QUEUE_ROW_LABEL_MAX,
    QUEUE_ROW_PROGRESS_STYLES,
    QUEUE_ROW_STATUSES,
    QUEUE_ROW_VALUE_MAX,
    QUEUE_ROWS_MAX,
    QUEUE_ROWS_MIN,
    RECURRENCE_CRON_MAX_LEN,
    RECURRENCE_MAX_COUNT,
    RETRACT_COLLAPSE_ID_MAX,
    SCALES,
    SCHEDULED_NOTIFICATION_STATUSES,
    SERVICE_TEMPLATES,
    SEVERITIES,
    SNOOZE_MAX,
    SNOOZE_MINUTES_MAX,
    SNOOZE_MINUTES_MIN,
    SOUNDS,
    SUBENTRY_TYPE_ENTITY,
    SUBENTRY_TYPE_WIDGET,
    TAP_ACTION_METHODS,
    TEMPLATE_ALIASES,
    THRESHOLD_LABEL_MAX,
    TIMELINE_SERIES_LABEL_MAX,
    USAGE_LIMIT_RESOURCES,
    usage_limit_issue_id,
    validate_action_headers,
    validate_callback_url,
    validate_duration,
    validate_goal,
    validate_image_url,
    validate_notification_tag,
    validate_slug,
    validate_tap_action_url,
    validate_thumbhash,
    validate_url,
)
from .coordinator import PushWardMuteCoordinator, PushWardUsageCoordinator
from .e2e import E2EError, parse_key
from .image_hash import (
    ThumbhashError,
    async_ensure_thumbhash,
    async_thumbhash_for_path,
    async_thumbhash_for_url,
    clear_thumbhash_cache,
)
from .media_control import async_register_media_control_view
from .panel import async_register_panel, async_register_static_path, async_remove_panel
from .quota import QuotaGate
from .todo_reminders import TodoReminderManager, async_cancel_stored_schedules, todo_configs
from .websocket import PREVIEW_ACTIVITY_SLUG, PREVIEW_WIDGET_SLUG, async_register_commands
from .widget_manager import WidgetManager, async_load_widget_cache, build_widget_store

_LOGGER = logging.getLogger(__name__)

# Seconds async_remove_entry gives each of the panel's test-item cleanups.
PANEL_CLEANUP_TIMEOUT = 10

PLATFORMS = [Platform.NOTIFY, Platform.SENSOR, Platform.SWITCH]


SERVICE_UPDATE_ACTIVITY = "update_activity"
# Per-template update services (one per const.SERVICE_TEMPLATES) - the template is implied
# by the service name, so the UI shows only that template's fields (HA can't hide fields by
# value).
SERVICE_UPDATE_TEMPLATE_PREFIX = "update_activity_"
SERVICE_CREATE_ACTIVITY = "create_activity"
SERVICE_END_ACTIVITY = "end_activity"
SERVICE_DELETE_ACTIVITY = "delete_activity"
SERVICE_PAUSE_TIMER = "pause_timer"
SERVICE_GENERATE_THUMBHASH = "generate_thumbhash"
SERVICE_SEND_NOTIFICATION = "send_notification"
SERVICE_SEND_EMAIL = "send_email"
SERVICE_WIDGET_REFRESH = "widget_refresh"
SERVICE_DELETE_WIDGET = "delete_widget"
SERVICE_CANCEL_SCHEDULED_NOTIFICATION = "cancel_scheduled_notification"
SERVICE_LIST_SCHEDULED_NOTIFICATIONS = "list_scheduled_notifications"
SERVICE_GET_NOTIFICATION_ANSWER = "get_notification_answer"
SERVICE_CANCEL_NOTIFICATIONS = "cancel_notifications"
SERVICE_CLEAR_NOTIFICATION = "clear_notification"
SERVICE_MUTE = "mute"
SERVICE_UNMUTE = "unmute"


def _entry_ids(value: object) -> list[str] | None:
    """One config entry id or a list of them; empty (a blueprint's unset input) is None."""
    ids = [cv.string(item) for item in cv.ensure_list(value) if item not in (None, "")]
    return list(dict.fromkeys(ids)) or None


# Every action that calls the API takes the PushWard account(s) to call: one config entry
# id or a list. Without it the call goes to every loaded account (see _target_entries).
_ENTRY_TARGET_FIELD = {vol.Optional(ATTR_CONFIG_ENTRY_ID): _entry_ids}

# Keys that turn an action into a silent HTTP webhook — gated by _validate_http_action_fields.
_HTTP_ACTION_KEYS = ("method", "headers", "body")

# Shared HTTP-routing fields for tap actions / action buttons. method/headers/body only
# apply to http(s) URLs — the server (and _validate_http_action_fields below) reject them on
# a custom-scheme URL. Spread into both the activity tap-action schemas and the notification
# action schema.
_HTTP_ACTION_FIELDS = {
    vol.Optional("method"): vol.All(str, vol.Upper, vol.In(TAP_ACTION_METHODS)),
    vol.Optional("headers"): vol.All(vol.Schema({str: str}), validate_action_headers),
    vol.Optional("body"): vol.All(str, vol.Length(max=MAX_TAP_ACTION_BODY_LEN)),
}


def _is_ha_path(value: object) -> bool:
    """A path on Home Assistant itself, like /lovelace/kitchen: one leading slash, no host.

    "//host/path" is a scheme-relative URL, not a path, and stays refused.
    """
    return isinstance(value, str) and value.startswith("/") and not value.startswith("//")


def _ha_path_or(validator):
    """Accept a Home Assistant path as is, and hand anything else to validator.

    A schema has no hass to read the external URL from, so the handler resolves
    the path (_resolve_ha_paths) and runs validator on the full URL then.
    """

    def _validate(value):
        if _is_ha_path(value):
            if len(value) > MAX_URL_LEN:
                raise vol.Invalid(f"URL must be at most {MAX_URL_LEN} characters")
            return value
        return validator(value)

    return _validate


# Tap targets and action buttons. A path resolves to an http(s) URL on Home Assistant.
_SERVICE_ACTION_URL = _ha_path_or(validate_tap_action_url)


def _action_url_is_http(data: dict) -> bool:
    """True when the action's url is http(s) (the silent-webhook shape), a Home Assistant path included."""
    url = str(data.get("url", ""))
    return _is_ha_path(url) or urlparse(url).scheme.lower() in ("http", "https")


def _validate_http_action_fields(data: dict) -> dict:
    """Reject method/headers/body on a non-http(s) action URL.

    Mirrors pushward-server ValidateAction (hasHTTPShape && !isHTTP): only a *non-empty*
    method/headers/body needs an http(s) url, so an empty body/headers on a custom-scheme
    tap target is fine. The caller gets a clear HA error instead of a server 400; a
    missing/empty url has no scheme and fails here too.
    """
    if any(data.get(key) for key in _HTTP_ACTION_KEYS) and not _action_url_is_http(data):
        raise vol.Invalid("method, headers, and body require an http or https url")
    return data


def _validate_text_input_fields(data: dict) -> dict:
    """Reject a reply-with-text action that the server would 400.

    Mirrors pushward-server ValidateTextInput: the placeholder / button label
    require text_input, and text_input itself needs a silent (non-foreground)
    action with an http(s) url, or with no url at all, in which case the server
    records the reply (read it back with get_notification_answer). Surfacing it
    here gives a clear HA error instead of a server 400.
    """
    if not data.get("text_input"):
        if data.get("text_input_placeholder") or data.get("text_input_button_title"):
            raise vol.Invalid("text_input_placeholder and text_input_button_title require text_input")
        return data
    if data.get("foreground"):
        raise vol.Invalid("text_input is only valid on silent (non-foreground) actions")
    if data.get("url") and not _action_url_is_http(data):
        raise vol.Invalid("text_input requires an http or https url, or no url")
    return data


# Base tap target / silent webhook (title/icon not rendered for this slot). _URL_ACTION_SCHEMA
# extends this with the button-facing label/icon, so the shared slot is defined once.
_TAP_ACTION_BASE = vol.Schema(
    {
        vol.Required("url"): _SERVICE_ACTION_URL,
        vol.Optional("foreground"): cv.boolean,
        **_HTTP_ACTION_FIELDS,
    }
)
_TAP_ACTION_SCHEMA = vol.All(_TAP_ACTION_BASE, _validate_http_action_fields)

# Button-facing label + SF Symbol, shared by the url_action slots and the media controls.
_ACTION_LABEL_FIELDS = {
    vol.Optional("title"): vol.All(str, vol.Length(max=MAX_TAP_ACTION_TITLE_LEN)),
    vol.Optional("icon"): vol.All(str, vol.Length(max=MAX_TAP_ACTION_ICON_LEN)),
}

# Tappable button (primary / secondary): tap-action routing plus a button label + SF Symbol.
_URL_ACTION_SCHEMA = vol.All(_TAP_ACTION_BASE.extend(_ACTION_LABEL_FIELDS), _validate_http_action_fields)


def _silent_action_schema(extra_fields: dict) -> vol.All:
    """The tap-action shape with no `foreground` key, plus the given fields.

    Built from _TAP_ACTION_BASE so a field added to the shared action shape reaches
    these schemas too. Used for the media controls: an http(s) control is always a
    silent webhook (the server rejects foreground and defaults the method to POST),
    and a custom-scheme control opens that app, where foreground means nothing. A
    caller sending it gets an unknown-key error at validation instead of a server 422.
    """
    fields = {key: validator for key, validator in _TAP_ACTION_BASE.schema.items() if str(key) != "foreground"}
    fields.update(extra_fields)
    return vol.All(vol.Schema(fields), _validate_http_action_fields)


# Action fields the server accepts on EVERY activity template (content_schema.go
# tapActionProperties). Legacy url/secondary_url strings sit alongside the richer
# *_action objects; the server allows custom-scheme URLs here, hence validate_tap_action_url.
_UNIVERSAL_ACTION_FIELDS = {
    vol.Optional("url"): _SERVICE_ACTION_URL,
    vol.Optional("secondary_url"): _SERVICE_ACTION_URL,
    vol.Optional("tap_action"): _TAP_ACTION_SCHEMA,
    vol.Optional("url_action"): _URL_ACTION_SCHEMA,
    vol.Optional("secondary_url_action"): _URL_ACTION_SCHEMA,
}

# Composable field-groups for the update services. The shared groups (top-level +
# universal labels/appearance/actions) merge with one template-specific group per service, so
# each per-template schema accepts that template's fields plus the universal ones; the
# deprecated update_activity schema is rebuilt below as the union of all of them.
_UPDATE_TOPLEVEL_FIELDS = {
    **_ENTRY_TARGET_FIELD,
    vol.Required("slug"): validate_slug,
    vol.Required("state"): vol.In(ACTIVITY_STATES),
    # Patchable persistence windows, top-level on the PATCH body, not content.
    vol.Optional("ended_ttl"): vol.All(vol.Coerce(int), vol.Range(min=ACTIVITY_TTL_MIN, max=ACTIVITY_TTL_MAX)),
    vol.Optional("stale_ttl"): vol.All(vol.Coerce(int), vol.Range(min=ACTIVITY_TTL_MIN, max=ACTIVITY_TTL_MAX)),
    vol.Optional("dismissal_ttl"): vol.All(vol.Coerce(int), vol.Range(min=DISMISSAL_TTL_MIN, max=DISMISSAL_TTL_MAX)),
}


def _clearable(validator):
    """Trim the value, and let an empty string through as an explicit clear.

    The server reads "" on an image field as "remove this", which is the only way an
    automation can take artwork off an activity again - and every image validator
    refuses "" on its own, so without this the field could be set but never unset.
    Trimming matches what the config flow does with the same three values.
    The island ear fields (compact_label and the trailing pair) go through it only
    for the trim: an empty value is valid there on its own, the server reads it as
    "show the template's default".
    """

    def _validate(value):
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return ""
        return validator(value)

    return _validate


_COMPACT_TRAILING_ICON = vol.All(
    vol.Length(max=MAX_COMPACT_TRAILING_ICON_LEN),
    vol.Match(
        COMPACT_TRAILING_ICON_PATTERN,
        msg="compact_trailing_icon may contain only letters, digits, '.', '-', '_' and ':'",
    ),
)

_UNIVERSAL_LABEL_FIELDS = {
    vol.Optional("state_text"): str,
    vol.Optional("subtitle"): str,
    vol.Optional("compact_label"): vol.All(str, _clearable(vol.Length(max=MAX_COMPACT_LABEL_LEN))),
    vol.Optional("compact_trailing_label"): vol.All(str, _clearable(vol.Length(max=MAX_COMPACT_TRAILING_LABEL_LEN))),
    vol.Optional("compact_trailing_icon"): vol.All(str, _clearable(_COMPACT_TRAILING_ICON)),
    vol.Optional("icon"): str,
    vol.Optional("progress"): vol.Coerce(float),
}
_UNIVERSAL_APPEARANCE_FIELDS = {
    vol.Optional("completion_message"): str,
    vol.Optional("accent_color"): str,
    vol.Optional("background_color"): str,
    vol.Optional("text_color"): str,
    vol.Optional("remaining_time"): vol.Coerce(int),
    vol.Optional("sound"): vol.In(SOUNDS),
    vol.Optional("priority"): vol.All(vol.Coerce(int), vol.Range(min=0, max=10)),
}
# Animation window for the live-progress templates (generic, steps). The service
# path is a stateless pass-through with no anchor carry-forward, so the caller
# owns the window; steps needs both dates when live_progress is true.
_LIVE_PROGRESS_FIELDS = {
    vol.Optional("live_progress"): cv.boolean,
    vol.Optional("start_date"): vol.Coerce(int),
    vol.Optional("end_date"): vol.Coerce(int),
}


# Optional artwork, accepted only by the templates in IMAGE_TEMPLATES (generic,
# steps and media). The server rejects the trio on the others rather than ignoring it.
# image_thumbhash is derived from image_url when the caller omits it, so an
# automation only has to name the picture.
_IMAGE_FIELDS = {
    vol.Optional("image_url"): _clearable(validate_image_url),
    vol.Optional("image_shape"): _clearable(vol.In(IMAGE_SHAPES)),
    vol.Optional("image_thumbhash"): _clearable(validate_thumbhash),
}
_COUNTDOWN_TEMPLATE_FIELDS = {
    vol.Optional("end_date"): vol.Coerce(int),
    # Set-and-forget alternative to end_date: int seconds (>=1) or a Go-style duration
    # string ("60s", "1h30m"). The server re-anchors start_date=now / end_date=now+duration
    # whenever duration is present, so duration takes precedence if end_date is also sent.
    vol.Optional("duration"): validate_duration,
    vol.Optional("start_date"): vol.Coerce(int),
    vol.Optional("warning_threshold"): vol.All(vol.Coerce(int), vol.Range(min=0)),
    vol.Optional("alarm"): cv.boolean,
    vol.Optional("snooze_seconds"): vol.All(vol.Coerce(int), vol.Range(min=60, max=3600)),
    # The clock: "up" counts up from start_date (the server starts it now when the
    # call leaves start_date out) toward an optional goal; show_ruler hides the bar.
    # paused is the server's write-only switch: true freezes the clock, false
    # resumes it, and sending the state it is already in changes nothing.
    # goal: None goes out as JSON null, which the merge reads as "delete": the only
    # way to drop a stored goal, since a restarted up timer keeps it and the
    # server refuses "" as an empty duration.
    vol.Optional("direction"): vol.In(COUNTDOWN_DIRECTIONS),
    vol.Optional("show_ruler"): cv.boolean,
    vol.Optional("goal"): vol.Any(validate_goal, None),
    vol.Optional("paused"): cv.boolean,
}


def _validate_countdown_update(data: dict) -> dict:
    """Refuse the direction pairings the server would 422, as far as this payload shows them.

    An up clock has no end, so the fields measured against one go when the call
    itself says up, and goal goes when it says down. A call without direction
    inherits the stored one, which only the server knows; it gets the server's
    message instead. An empty completion_message is no message, so it passes,
    and so does goal: None, the clear, in either direction.
    """
    direction = data.get("direction")
    if direction == COUNTDOWN_DIRECTION_UP:
        sent = [key for key in COUNTDOWN_DOWN_ONLY_FIELDS if key in data and data[key] != ""]
        if sent:
            raise vol.Invalid(f"{', '.join(sent)} cannot be used when direction is up (use goal for a target)")
    elif direction == COUNTDOWN_DIRECTION_DOWN and data.get("goal") is not None:
        raise vol.Invalid("goal is only used when direction is up")
    return data


_STEPS_TEMPLATE_FIELDS = {
    vol.Optional("total_steps"): vol.Coerce(int),
    vol.Optional("current_step"): vol.Coerce(int),
    vol.Optional("step_labels"): list,
    vol.Optional("step_rows"): list,
    vol.Optional("step_weights"): list,
    vol.Optional("step_colors"): list,
    # Re-anchors the live-progress window server-side (start_date=now / end_date=now+duration),
    # same validator as the countdown field: int seconds (>=1) or a Go-style duration string.
    vol.Optional("duration"): validate_duration,
}
_ALERT_TEMPLATE_FIELDS = {
    vol.Optional("severity"): vol.In(SEVERITIES),
    # Optional override for the Info/Warning/Critical badge text.
    vol.Optional("severity_label"): vol.All(str, vol.Length(max=MAX_SEVERITY_LABEL_LEN)),
    vol.Optional("fired_at"): vol.Coerce(int),
}


def _finite(value: float) -> float:
    # json.dumps writes NaN/Infinity as bare tokens, which the server refuses.
    if not math.isfinite(value):
        raise vol.Invalid("must be a finite number")
    return value


_THRESHOLD_SCHEMA = vol.Schema(
    {
        vol.Required("value"): vol.All(vol.Coerce(float), _finite),
        vol.Optional("color"): str,  # named/hex; server ValidateColor is authoritative
        vol.Optional("label"): vol.All(cv.string, vol.Length(max=THRESHOLD_LABEL_MAX)),
    }
)
_GAUGE_TEMPLATE_FIELDS = {
    # A gauge value is a single number (timeline's `value` is the dict form).
    vol.Optional("value"): vol.Coerce(float),
    vol.Optional("min_value"): vol.Coerce(float),
    vol.Optional("max_value"): vol.Coerce(float),
    vol.Optional("unit"): str,
    # One in-range threshold is the target, two or more are zone marks. The
    # deprecated union keeps timeline's plain list for this key, which takes both.
    vol.Optional("thresholds"): vol.All([_THRESHOLD_SCHEMA], vol.Length(max=GAUGE_THRESHOLDS_MAX)),
}
_TIMELINE_TEMPLATE_FIELDS = {
    vol.Optional("value"): vol.Any(vol.Coerce(float), dict),
    vol.Optional("unit"): str,
    vol.Optional("units"): dict,
    # Override the headline series (else the mapper auto-picks it). Server caps it at 32.
    vol.Optional("primary_series"): vol.All(str, vol.Length(max=TIMELINE_SERIES_LABEL_MAX)),
    vol.Optional("scale"): vol.In(SCALES),
    vol.Optional("decimals"): vol.All(vol.Coerce(int), vol.Range(min=0, max=10)),
    vol.Optional("smoothing"): bool,
    vol.Optional("thresholds"): list,
    # Initial history seed only (series-name -> [{timestamp, value}]). The server takes over
    # as source of truth after the first update — see PrepareTimelineUpdate.
    vol.Optional("history"): dict,
}
# board: 1-BOARD_MAX_TILES tiles (RFC-7396 atomic replace). value is a STRING so
# "Open"/"On"/numbers all render. url_action is per-tile (reuses the rich tap-action schema).
_BOARD_TILE_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Required("label"): vol.All(vol.Coerce(str), vol.Length(min=1, max=BOARD_TILE_LABEL_MAX)),
            vol.Required("value"): vol.All(vol.Coerce(str), vol.Length(min=1, max=BOARD_TILE_VALUE_MAX)),
            vol.Optional("unit"): vol.All(vol.Coerce(str), vol.Length(max=BOARD_TILE_UNIT_MAX)),
            vol.Optional("icon"): vol.All(str, vol.Length(max=BOARD_TILE_ICON_MAX)),
            vol.Optional("color"): str,  # named/hex; server ValidateColor is authoritative
            vol.Optional("trend"): vol.In(BOARD_TRENDS),
            vol.Optional("url_action"): _URL_ACTION_SCHEMA,
        }
    ),
)
_BOARD_TEMPLATE_FIELDS = {
    vol.Optional("tiles"): vol.All([_BOARD_TILE_SCHEMA], vol.Length(min=1, max=BOARD_MAX_TILES)),
}
# log: 1-LOG_MAX_LINES lines (newest-first, atomic replace). level is info/warn/error
# (a different set from alert's severity); log_backlog is server-owned and never sent.
_LOG_LINE_SCHEMA = vol.Schema(
    {
        vol.Required("text"): vol.All(vol.Coerce(str), vol.Length(min=1, max=LOG_LINE_TEXT_MAX)),
        # `at` is a positive unix timestamp server-side; reject 0/negative locally.
        vol.Optional("at"): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Optional("level"): vol.In(LOG_LEVELS),
    }
)
_LOG_TEMPLATE_FIELDS = {
    vol.Optional("lines"): vol.All([_LOG_LINE_SCHEMA], vol.Length(min=1, max=LOG_MAX_LINES)),
}
# media: a remote player card. Every control slot is a silent tap action (see
# _silent_action_schema); the custom `extra` buttons have no default glyph, so each needs
# an icon. Slots, `extra` and `controls` itself accept null: on PATCH the server
# deep-merges the object, so {"controls": {"stop": null}} is how an automation removes a
# button again, {"controls": null} how it removes them all.
_MEDIA_CONTROL_SCHEMA = _silent_action_schema(_ACTION_LABEL_FIELDS)
_MEDIA_EXTRA_CONTROL_SCHEMA = _silent_action_schema(
    {
        **{key: validator for key, validator in _ACTION_LABEL_FIELDS.items() if str(key) != "icon"},
        vol.Required("icon"): vol.All(str, vol.Length(min=1, max=MAX_TAP_ACTION_ICON_LEN)),
    }
)
_MEDIA_CONTROLS_SCHEMA = vol.Schema(
    {
        **{vol.Optional(slot): vol.Any(None, _MEDIA_CONTROL_SCHEMA) for slot in MEDIA_CONTROL_SLOTS},
        vol.Optional("extra"): vol.Any(
            None, vol.All([_MEDIA_EXTRA_CONTROL_SCHEMA], vol.Length(max=MEDIA_EXTRA_CONTROLS_MAX))
        ),
    }
)
_MEDIA_TEMPLATE_FIELDS = {
    vol.Optional("media_title"): vol.All(str, vol.Length(max=MEDIA_TITLE_MAX)),
    vol.Optional("playback_state"): vol.In(PLAYBACK_STATES),
    vol.Optional("position_seconds"): vol.All(vol.Coerce(float), vol.Range(min=0)),
    vol.Optional("duration_seconds"): vol.All(
        vol.Coerce(float), vol.Range(min=0, min_included=False, max=MEDIA_DURATION_MAX)
    ),
    # Unix seconds the position was sampled at; the server stamps now when omitted and
    # rejects a value more than a few minutes in the future.
    vol.Optional("position_at"): vol.All(vol.Coerce(int), vol.Range(min=1)),
    vol.Optional("volume"): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=1.0)),
    vol.Optional("favorite"): cv.boolean,
    vol.Optional("controls"): vol.Any(None, _MEDIA_CONTROLS_SCHEMA),
}

# approval: a question card with 2-4 answer buttons. An option is id+title plus an
# optional style/icon and, like a media control, an optional silent tap action with
# no foreground key at all: an http(s) url is always a silent webhook (POST when no
# method is given) and a custom-scheme url opens that app. An option WITHOUT a url
# gets a server-signed answer URL instead: the first tap is recorded in the
# server-owned read-only `answer` field and pushed to every device. The activity
# then ends shortly after, unless the card carries step/step_count (server
# v1.64.0, not offered by this action) and sits on a step before its last: that
# one stays up for the next step, at most 10 minutes. The server replaces
# options/details wholesale on update; a changed option set (or a changed step)
# starts a new round and clears the stored answer, while an identical re-send on
# the same step keeps it, so an automation sends `options` only to start a new
# round.
_APPROVAL_OPTION_ID_MSG = (
    "option ids must start with a letter or digit and contain only letters, digits, "
    "hyphens, or underscores (max 64 characters)"
)
_APPROVAL_OPTION_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Required("id"): vol.Match(APPROVAL_OPTION_ID_PATTERN, msg=_APPROVAL_OPTION_ID_MSG),
            vol.Required("title"): vol.All(str, vol.Length(min=1, max=APPROVAL_OPTION_TITLE_MAX)),
            vol.Optional("style"): vol.In(APPROVAL_OPTION_STYLES),
            vol.Optional("icon"): vol.All(str, vol.Length(min=1, max=MAX_TAP_ACTION_ICON_LEN)),
            vol.Optional("url"): _SERVICE_ACTION_URL,
            **_HTTP_ACTION_FIELDS,
        }
    ),
    _validate_http_action_fields,
)


def _validate_approval_options(options: list) -> list:
    """Unique ids, and an icon on every option once there are three or more.

    Three-plus buttons render icon-only on the card, which is why the server
    requires the icon exactly then; two buttons render their titles.
    """
    ids = [option["id"] for option in options]
    if len(set(ids)) != len(ids):
        raise vol.Invalid("option ids must be unique")
    if len(options) >= 3 and not all(option.get("icon") for option in options):
        raise vol.Invalid("every option needs an icon when there are three or more options")
    return options


_APPROVAL_DETAIL_SCHEMA = vol.Schema(
    {
        vol.Required("label"): vol.All(vol.Coerce(str), vol.Length(min=1, max=APPROVAL_DETAIL_LABEL_MAX)),
        vol.Required("value"): vol.All(vol.Coerce(str), vol.Length(min=1, max=APPROVAL_DETAIL_VALUE_MAX)),
    }
)

_APPROVAL_TEMPLATE_FIELDS = {
    vol.Optional("options"): vol.All(
        [_APPROVAL_OPTION_SCHEMA],
        vol.Length(min=APPROVAL_OPTIONS_MIN, max=APPROVAL_OPTIONS_MAX),
        _validate_approval_options,
    ),
    vol.Optional("source"): vol.All(str, vol.Length(max=APPROVAL_SOURCE_MAX)),
    # No minimum: details replace wholesale on update, so [] is the clearing form.
    vol.Optional("details"): vol.All([_APPROVAL_DETAIL_SCHEMA], vol.Length(max=APPROVAL_DETAILS_MAX)),
    # An option id, or "none" to record no option (same as leaving it out). Neither
    # disarms anything: at end_date an unanswered card gets answer {by: "expired"}
    # and ends regardless (a multi-step card answered on an earlier step and still
    # waiting for the next one ends there too, keeping that answer). Only removing
    # end_date cancels that, and end_date here takes no null. Option membership is
    # checked in _validate_approval_update; the end_date pairing is the server's call.
    vol.Optional("on_expire"): vol.Any(
        "none",
        vol.Match(APPROVAL_OPTION_ID_PATTERN, msg='on_expire must be an option id or "none"'),
    ),
    vol.Optional("end_date"): vol.Coerce(int),
}


def _validate_approval_update(data: dict) -> dict:
    """Cross-field approval rules checkable on this payload alone.

    The server validates on_expire/end_date against the MERGED content, so a
    payload may always pair on_expire with an already-stored end_date - even a
    new round can inherit the deadline. That pairing is the server's call, not
    ours. Options replace wholesale, so sent equals merged and the membership
    rule (which skips "none") is the one rule checkable locally.
    """
    on_expire = data.get("on_expire")
    options = data.get("options")
    if not on_expire or not options:
        return data
    if on_expire != "none" and on_expire not in {o["id"] for o in options}:
        raise vol.Invalid("on_expire must name one of the sent options")
    return data


# checklist: 1-8 rows replaced wholesale per update, like board tiles. `checked`
# left out is passed on left out, so the server keeps the tick it already has for
# that id - but only while the activity is ongoing: an update that brings an ended
# checklist back to ongoing is a new run, and every row without `checked` starts
# unticked. tick_url is server-owned and not a key the schema knows. Home Assistant
# does not learn about ticks made on a phone: nothing here reads the activity back.
_CHECKLIST_ITEM_SCHEMA = vol.Schema(
    {
        # YAML reads `id: 1` as an int; take it as the string it is meant to be.
        vol.Required("id"): vol.All(
            vol.Any(str, int),
            vol.Coerce(str),
            vol.Match(
                CHECKLIST_ITEM_ID_PATTERN,
                msg="item ids must be 1-16 letters, digits, hyphens, or underscores",
            ),
        ),
        # cv.string, not Coerce(str): an empty YAML `label:` is None and must fail, not become "None".
        vol.Required("label"): vol.All(cv.string, vol.Length(min=1, max=CHECKLIST_ITEM_LABEL_MAX)),
        vol.Optional("checked"): cv.boolean,
    }
)


def _validate_checklist_items(items: list) -> list:
    ids = [item["id"] for item in items]
    if len(set(ids)) != len(ids):
        raise vol.Invalid("item ids must be unique")
    return items


_CHECKLIST_TEMPLATE_FIELDS = {
    vol.Optional("items"): vol.All(
        [_CHECKLIST_ITEM_SCHEMA],
        vol.Length(min=CHECKLIST_ITEMS_MIN, max=CHECKLIST_ITEMS_MAX),
        _validate_checklist_items,
    ),
    # Left out means the server keeps what it stored (true by default); false
    # keeps a fully ticked list ongoing until an end_activity call.
    vol.Optional("auto_end"): cv.boolean,
}


def _one_line_code(value: str) -> str:
    if any(char in CODE_LINE_BREAKS for char in value):
        raise vol.Invalid("code must be one line")
    return value


def _qr_payload(value: str) -> str:
    if len(value.encode()) > CODE_QR_MAX_BYTES:
        raise vol.Invalid(f"qr must be at most {CODE_QR_MAX_BYTES} bytes")
    return value


# code: a one-line code with an optional QR payload and deadline; the server
# ends the card at end_date and fills state, progress, start_date and
# live_progress itself. sensitive goes out only when the caller sets it: the
# server keeps the stored value when the key is absent, so leaving it out of a
# later call never un-hides a code.
_CODE_TEMPLATE_FIELDS = {
    # cv.string: YAML hands a numeric code over as an int.
    vol.Required("code"): vol.All(cv.string, vol.Length(min=1, max=CODE_MAX), _one_line_code),
    # qr and end_date stay stored when a later call leaves them out (the next code
    # would show the last QR, or end within seconds on a passed deadline); None goes
    # out as JSON null and drops them. The string branch first keeps its error message.
    vol.Optional("qr"): vol.Any(vol.All(cv.string, _qr_payload), None),
    vol.Optional("end_date"): vol.Any(None, vol.Coerce(int)),
    vol.Optional("sensitive"): cv.boolean,
}

# queue: 1-8 rows replaced wholesale per update, like board tiles. The server
# fills progress (the mean over the rows) and the state text ("3 of 7").
_QUEUE_ROW_SCHEMA = vol.Schema(
    {
        vol.Required("label"): vol.All(cv.string, vol.Length(min=1, max=QUEUE_ROW_LABEL_MAX)),
        vol.Optional("status"): vol.In(QUEUE_ROW_STATUSES),
        vol.Optional("progress"): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=1.0)),
        vol.Optional("value"): vol.All(cv.string, vol.Length(max=QUEUE_ROW_VALUE_MAX)),
    }
)
_QUEUE_TEMPLATE_FIELDS = {
    vol.Optional("rows"): vol.All([_QUEUE_ROW_SCHEMA], vol.Length(min=QUEUE_ROWS_MIN, max=QUEUE_ROWS_MAX)),
    vol.Optional("row_progress"): vol.In(QUEUE_ROW_PROGRESS_STYLES),
    vol.Optional("order"): vol.In(QUEUE_ORDERS),
    # Same switch as checklist's: left out keeps the stored value (true by default).
    vol.Optional("auto_end"): cv.boolean,
    # The button row under the rows; the other lean templates have none.
    vol.Optional("url_action"): _URL_ACTION_SCHEMA,
    vol.Optional("secondary_url_action"): _URL_ACTION_SCHEMA,
}


# Lean field groups for board/log/media: only the fields those templates actually render.
# Board/log have no progress bar, no remaining_time, and no whole-activity button slots
# (board uses per-tile url_action; log has no buttons; media has its own transport row and
# draws neither url_action nor a progress value) - so those are deliberately absent.
_BOARD_LOG_LABEL_FIELDS = {
    vol.Optional("state_text"): str,
    vol.Optional("subtitle"): str,
    vol.Optional("compact_label"): vol.All(str, _clearable(vol.Length(max=MAX_COMPACT_LABEL_LEN))),
    vol.Optional("compact_trailing_label"): vol.All(str, _clearable(vol.Length(max=MAX_COMPACT_TRAILING_LABEL_LEN))),
    vol.Optional("compact_trailing_icon"): vol.All(str, _clearable(_COMPACT_TRAILING_ICON)),
    vol.Optional("icon"): str,
}
_BOARD_LOG_APPEARANCE_FIELDS = {
    vol.Optional("completion_message"): str,
    vol.Optional("accent_color"): str,
    vol.Optional("background_color"): str,
    vol.Optional("text_color"): str,
    vol.Optional("sound"): vol.In(SOUNDS),
    vol.Optional("priority"): vol.All(vol.Coerce(int), vol.Range(min=0, max=10)),
}
_BOARD_LOG_ACTION_FIELDS = {vol.Optional("tap_action"): _TAP_ACTION_SCHEMA}  # whole-activity tap only


def _lean_update_schema(*template_fields: dict, server_state: bool = False) -> vol.Schema:
    """Build a lean board/log/media update schema: only the fields those templates render.

    server_state leaves out state_text, for the templates whose state text the server writes.
    """
    merged = {
        **_UPDATE_TOPLEVEL_FIELDS,
        **_BOARD_LOG_LABEL_FIELDS,
        **_BOARD_LOG_APPEARANCE_FIELDS,
        **_BOARD_LOG_ACTION_FIELDS,
    }
    if server_state:
        del merged["state_text"]
    for group in template_fields:
        merged.update(group)
    return vol.Schema(merged)


def _update_template_schema(*template_fields: dict) -> vol.Schema:
    """Build an update_activity schema from the shared groups plus the given template groups.

    Groups may repeat a key (live-progress and countdown both carry start_date/
    end_date): voluptuous markers compare by key name, so the merge keeps the
    first group's marker and the last group's validator. Keep overlapping keys'
    validators identical or the union schema silently takes the last one.
    """
    merged = {
        **_UPDATE_TOPLEVEL_FIELDS,
        **_UNIVERSAL_LABEL_FIELDS,
        **_UNIVERSAL_APPEARANCE_FIELDS,
        **_UNIVERSAL_ACTION_FIELDS,
    }
    for group in template_fields:
        merged.update(group)
    return vol.Schema(merged)


_UPDATE_TEMPLATE_SCHEMAS = {
    "generic": _update_template_schema(_LIVE_PROGRESS_FIELDS, _IMAGE_FIELDS),
    "countdown": vol.All(_update_template_schema(_COUNTDOWN_TEMPLATE_FIELDS), _validate_countdown_update),
    "steps": _update_template_schema(_LIVE_PROGRESS_FIELDS, _STEPS_TEMPLATE_FIELDS, _IMAGE_FIELDS),
    "alert": _update_template_schema(_ALERT_TEMPLATE_FIELDS),
    "gauge": _update_template_schema(_GAUGE_TEMPLATE_FIELDS),
    "timeline": _update_template_schema(_TIMELINE_TEMPLATE_FIELDS),
    # board/log/media use the lean schema (no progress / remaining_time / button slots).
    # The server accepts url_action on media but the player card never draws it, so the
    # action does not offer it; media does have the image slot (cover art).
    "board": _lean_update_schema(_BOARD_TEMPLATE_FIELDS),
    "log": _lean_update_schema(_LOG_TEMPLATE_FIELDS),
    "media": _lean_update_schema(_MEDIA_TEMPLATE_FIELDS, _IMAGE_FIELDS),
    # approval renders its own answer buttons and no bar, so it is lean too; the
    # server rejects url_action/secondary_url_action and alarm/snooze on it, and
    # it has no image slot.
    "approval": vol.All(_lean_update_schema(_APPROVAL_TEMPLATE_FIELDS), _validate_approval_update),
    # checklist, code and queue are lean as well, minus state_text: the server
    # writes the state text itself ("3 of 8", the code, "3 of 7").
    "checklist": _lean_update_schema(_CHECKLIST_TEMPLATE_FIELDS, server_state=True),
    "code": _lean_update_schema(_CODE_TEMPLATE_FIELDS, server_state=True),
    "queue": _lean_update_schema(_QUEUE_TEMPLATE_FIELDS, server_state=True),
}

# The deprecated update_activity accepts every template's fields (plus an explicit
# `template` selector) - i.e. the union of all per-template schemas, except code and
# queue: they only have their own actions (code's required field would bind the union).
# The approval cross-field validator deliberately rides only _UPDATE_TEMPLATE_SCHEMAS["approval"]:
# end_date means something else on most of the templates merged into this union.
SCHEMA_UPDATE_ACTIVITY = _update_template_schema(
    {vol.Optional("template"): str},
    _LIVE_PROGRESS_FIELDS,
    _IMAGE_FIELDS,
    _COUNTDOWN_TEMPLATE_FIELDS,
    _STEPS_TEMPLATE_FIELDS,
    _ALERT_TEMPLATE_FIELDS,
    _GAUGE_TEMPLATE_FIELDS,
    _TIMELINE_TEMPLATE_FIELDS,
    _BOARD_TEMPLATE_FIELDS,
    _LOG_TEMPLATE_FIELDS,
    _MEDIA_TEMPLATE_FIELDS,
    _APPROVAL_TEMPLATE_FIELDS,
    _CHECKLIST_TEMPLATE_FIELDS,
)

SCHEMA_CREATE_ACTIVITY = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("slug"): validate_slug,
        vol.Required("name"): str,
        # services.yaml's number selectors are only a UI hint; automations, scripts and
        # REST callers reach the schema directly, so enforce the server's bounds here.
        vol.Optional("priority", default=DEFAULT_PRIORITY): vol.All(
            vol.Coerce(int), vol.Range(min=PRIORITY_MIN, max=PRIORITY_MAX)
        ),
        vol.Optional("ended_ttl"): vol.All(vol.Coerce(int), vol.Range(min=ACTIVITY_TTL_MIN, max=ACTIVITY_TTL_MAX)),
        vol.Optional("stale_ttl"): vol.All(vol.Coerce(int), vol.Range(min=ACTIVITY_TTL_MIN, max=ACTIVITY_TTL_MAX)),
        vol.Optional("dismissal_ttl"): vol.All(
            vol.Coerce(int), vol.Range(min=DISMISSAL_TTL_MIN, max=DISMISSAL_TTL_MAX)
        ),
    }
)

SCHEMA_END_ACTIVITY = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("slug"): validate_slug,
        vol.Optional("completion_message"): str,
    }
)

SCHEMA_DELETE_ACTIVITY = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("slug"): validate_slug,
    }
)

SCHEMA_PAUSE_TIMER = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("slug"): validate_slug,
        vol.Optional("paused", default=True): cv.boolean,
    }
)

# Source for a one-off hash: an http(s) URL or a local file, exactly one of them.
# Deliberately looser than the activity's own image_url, which the server pins to
# https. The reason to hash here at all is that Home Assistant can read images the
# phone cannot, and on a LAN those are usually plain http.
SCHEMA_GENERATE_THUMBHASH = vol.All(
    vol.Schema(
        {
            # Capped like every other URL the integration accepts: this one is
            # fetched, and validate_url on its own has no length limit.
            vol.Exclusive("image_url", "thumbhash_source"): vol.All(str, vol.Length(max=MAX_URL_LEN), validate_url),
            vol.Exclusive("image_path", "thumbhash_source"): vol.All(str, vol.Length(min=1)),
        }
    ),
    cv.has_at_least_one_key("image_url", "image_path"),
)

_MEDIA_TYPES = ("image", "video", "audio")

SCHEMA_MEDIA = vol.Schema(
    {
        vol.Required("url"): validate_url,
        vol.Required("type"): vol.In(_MEDIA_TYPES),
    }
)

SCHEMA_ACTION = vol.All(
    vol.Schema(
        {
            vol.Required("id"): vol.All(str, vol.Length(min=1)),
            vol.Required("title"): vol.All(str, vol.Length(min=1)),
            # The server accepts any non-blocked scheme on a notification action (deep links
            # like homeassistant:// / tel: / mailto:), matching the activity tap-action fields.
            vol.Optional("url"): _SERVICE_ACTION_URL,
            vol.Optional("foreground"): cv.boolean,
            vol.Optional("destructive"): cv.boolean,
            vol.Optional("authentication_required"): cv.boolean,
            vol.Optional("icon"): str,
            vol.Optional("text_input"): cv.boolean,
            vol.Optional("text_input_placeholder"): vol.All(str, vol.Length(max=MAX_TEXT_INPUT_LABEL_LEN)),
            vol.Optional("text_input_button_title"): vol.All(str, vol.Length(max=MAX_TEXT_INPUT_LABEL_LEN)),
            **_HTTP_ACTION_FIELDS,
        }
    ),
    # method/headers/body turn the button into a webhook — they need an http(s) url.
    _validate_http_action_fields,
    # text_input (reply-with-text) needs that same silent http(s) shape.
    _validate_text_input_fields,
)


def _validate_recurrence_end(data: dict) -> dict:
    """until and count both end a series; the server takes one or the other."""
    if data.get("until") is not None and data.get("count") is not None:
        raise vol.Invalid("recurrence takes until or count, not both")
    return data


# The cron expression itself is checked by the server (syntax, 15-minute minimum
# spacing); its 400 detail reaches the user through _surface_api_errors.
SCHEMA_RECURRENCE = vol.All(
    vol.Schema(
        {
            vol.Required("cron"): vol.All(cv.string, vol.Length(min=1, max=RECURRENCE_CRON_MAX_LEN)),
            # Defaults to Home Assistant's time zone in the service handler.
            vol.Optional("timezone"): cv.time_zone,
            vol.Optional("until"): vol.All(cv.datetime, dt_util.as_utc),
            vol.Optional("count"): vol.All(vol.Coerce(int), vol.Range(min=1, max=RECURRENCE_MAX_COUNT)),
        }
    ),
    _validate_recurrence_end,
)

SCHEMA_ACKNOWLEDGE_OPTIONS = vol.Schema(
    {
        vol.Optional("repeat_seconds"): vol.All(
            vol.Coerce(int), vol.Range(min=ACK_REPEAT_SECONDS_MIN, max=ACK_REPEAT_SECONDS_MAX)
        ),
        vol.Optional("expire_seconds"): vol.All(
            vol.Coerce(int), vol.Range(min=ACK_EXPIRE_SECONDS_MIN, max=ACK_EXPIRE_SECONDS_MAX)
        ),
        vol.Optional("action_title"): vol.All(cv.string, vol.Length(min=1, max=ACK_ACTION_TITLE_MAX)),
    }
)


def _acknowledge(value: object) -> dict | None:
    """true asks for the server's defaults, an object sets any of them, false for none."""
    if value is None or isinstance(value, bool):
        return {} if value else None
    return SCHEMA_ACKNOWLEDGE_OPTIONS(value)


def _answerable(action: dict) -> bool:
    """An action PushWard records the tap of itself: no url and not foreground."""
    return not action.get("url") and not action.get("foreground")


def _validate_acknowledge(data: dict) -> dict:
    """The acknowledge rules that span fields, checked before the server sees them."""
    if not data.get("tags"):
        data.pop("tags", None)
    if data.get("acknowledge") is None:
        data.pop("acknowledge", None)
        if "tags" in data or "callback_url" in data:
            raise vol.Invalid("tags and callback_url require acknowledge")
        return data
    if not data["push"]:
        raise vol.Invalid("acknowledge needs push: an inbox-only notification does not repeat")
    if data.get("level") == "passive":
        raise vol.Invalid("acknowledge is not available for level passive")
    actions = data.get("actions") or []
    if any(action["id"] == ACK_ACTION_ID for action in actions):
        raise vol.Invalid(f"action id {ACK_ACTION_ID} is reserved for the Acknowledge button")
    if len(actions) >= NOTIFICATION_ACTIONS_MAX and not any(_answerable(action) for action in actions):
        raise vol.Invalid(
            "acknowledge adds an Acknowledge button: send at most 9 actions, or make one of them"
            " answerable (no url, not foreground)"
        )
    if "tags" in data:
        data["tags"] = list(dict.fromkeys(data["tags"]))
    return data


def _distinct(values: list) -> list:
    if len(set(values)) != len(values):
        raise vol.Invalid("snooze durations must be different from each other")
    return values


def _validate_snooze(data: dict) -> dict:
    """snooze rules that span fields, as the server checks them."""
    if not data.get("snooze"):
        data.pop("snooze", None)  # an emptied UI field
        return data
    if "acknowledge" in data:
        raise vol.Invalid("snooze cannot be combined with acknowledge: an acknowledged notification repeats instead")
    if len(data.get("actions") or []) + len(data["snooze"]) > NOTIFICATION_ACTIONS_MAX:
        raise vol.Invalid(f"actions and snooze together make at most {NOTIFICATION_ACTIONS_MAX} buttons")
    return data


def _validate_open_url_on_tap(data: dict) -> dict:
    """open_url_on_tap goes out only when true, and only with a url (sealed or not, it is in the call)."""
    if not data.get("open_url_on_tap"):
        data.pop("open_url_on_tap", None)  # false sends the body older servers know
    elif not data.get("url"):
        raise vol.Invalid("open_url_on_tap requires url")
    return data


SCHEMA_SEND_NOTIFICATION_FIELDS = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("title"): str,
        vol.Required("body"): str,
        vol.Optional("subtitle"): str,
        vol.Optional("level"): vol.In(NOTIFICATION_LEVELS),
        vol.Optional("volume"): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=1.0)),
        vol.Optional("thread_id"): str,
        vol.Optional("collapse_id"): vol.All(str, vol.Length(max=64)),
        vol.Optional("source"): str,
        vol.Optional("source_display_name"): str,
        vol.Optional("activity_slug"): validate_slug,
        vol.Optional("url"): _ha_path_or(validate_url),
        vol.Optional("open_url_on_tap"): cv.boolean,
        vol.Optional("media"): SCHEMA_MEDIA,
        vol.Optional("icon_url"): validate_url,
        vol.Optional("metadata"): vol.Schema({str: str}),
        vol.Optional("actions"): vol.All([SCHEMA_ACTION], vol.Length(max=NOTIFICATION_ACTIONS_MAX)),
        vol.Optional("push", default=True): bool,
        # Naive values (the UI datetime picker) are in Home Assistant's time zone.
        vol.Optional("send_at"): vol.All(cv.datetime, dt_util.as_utc),
        vol.Optional("recurrence"): SCHEMA_RECURRENCE,
        vol.Optional("acknowledge"): _acknowledge,
        vol.Optional("tags"): vol.All(
            cv.ensure_list, [validate_notification_tag], vol.Length(max=NOTIFICATION_TAGS_MAX)
        ),
        vol.Optional("callback_url"): validate_callback_url,
        # Minutes; the UI field sends them as strings.
        vol.Optional("snooze"): vol.All(
            cv.ensure_list,
            [vol.All(vol.Coerce(int), vol.Range(min=SNOOZE_MINUTES_MIN, max=SNOOZE_MINUTES_MAX))],
            vol.Length(max=SNOOZE_MAX),
            _distinct,
        ),
    }
)
SCHEMA_SEND_NOTIFICATION = vol.All(
    SCHEMA_SEND_NOTIFICATION_FIELDS, _validate_acknowledge, _validate_snooze, _validate_open_url_on_tap
)

SCHEMA_CANCEL_SCHEDULED_NOTIFICATION = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("scheduled_notification_id"): vol.All(vol.Coerce(int), vol.Range(min=1)),
    }
)

SCHEMA_GET_NOTIFICATION_ANSWER = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("notification_id"): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Optional("timeout", default=ANSWER_DEFAULT_TIMEOUT): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=ANSWER_MAX_TIMEOUT)
        ),
    }
)

SCHEMA_CANCEL_NOTIFICATIONS = vol.All(
    vol.Schema(
        {
            **_ENTRY_TARGET_FIELD,
            vol.Exclusive("tag", "cancel_target"): validate_notification_tag,
            vol.Exclusive("notification_id", "cancel_target"): vol.All(vol.Coerce(int), vol.Range(min=1)),
        }
    ),
    cv.has_at_least_one_key("tag", "notification_id"),
)

SCHEMA_CLEAR_NOTIFICATION = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Required("collapse_id"): vol.All(cv.string, vol.Length(min=1, max=RETRACT_COLLAPSE_ID_MAX)),
    }
)

SCHEMA_LIST_SCHEDULED_NOTIFICATIONS = vol.Schema(
    {
        **_ENTRY_TARGET_FIELD,
        vol.Optional("status", default="scheduled"): vol.In(SCHEDULED_NOTIFICATION_STATUSES),
    }
)


def _mute_mode(value: object) -> str:
    """silent or off; YAML 1.1 reads an unquoted `mode: off` as false."""
    return "off" if value is False else vol.In(MUTE_MODES)(value)


_MUTE_TARGET_FIELDS = {
    **_ENTRY_TARGET_FIELD,
    vol.Required("target"): vol.All(cv.string, vol.Length(min=1, max=MUTE_TARGET_MAX)),
}
SCHEMA_MUTE = vol.Schema(
    {
        **_MUTE_TARGET_FIELDS,
        vol.Optional("applies_to", default="both"): vol.In(MUTE_APPLIES_TO),
        vol.Optional("mode", default="silent"): _mute_mode,
        vol.Exclusive("duration", "mute_end"): vol.All(cv.time_period, vol.Range(min=timedelta(seconds=1))),
        # Naive values (the UI datetime picker) are in Home Assistant's time zone.
        vol.Exclusive("until", "mute_end"): vol.All(cv.datetime, dt_util.as_utc),
        vol.Optional("label"): vol.All(cv.string, vol.Length(max=MUTE_LABEL_MAX)),
    }
)
SCHEMA_UNMUTE = vol.Schema({**_MUTE_TARGET_FIELDS, vol.Optional("applies_to"): vol.In(MUTE_APPLIES_TO)})


def _no_line_breaks(value: str) -> str:
    """Reject CR/LF — guards against email header injection via to/subject."""
    if "\r" in value or "\n" in value:
        raise vol.Invalid("must not contain line breaks")
    return value


def _require_email_body(data: dict) -> dict:
    """Require a non-empty plain-text or HTML body — empty strings don't count.

    `cv.has_at_least_one_key` only checks key presence, so `body: ""` would slip
    through and ship an empty payload the server rejects.
    """
    if not (data.get("body") or data.get("html_body")):
        raise vol.Invalid("must provide a non-empty 'body', 'html_body', or both")
    return data


# `body` maps to the API `text_body`; `html_body` passes through.
SCHEMA_SEND_EMAIL = vol.All(
    vol.Schema(
        {
            **_ENTRY_TARGET_FIELD,
            vol.Required("to"): vol.All(str, vol.Email(), vol.Length(max=254)),
            vol.Required("subject"): vol.All(str, _no_line_breaks, vol.Length(min=1, max=256)),
            vol.Optional("body"): str,
            vol.Optional("html_body"): str,
        }
    ),
    _require_email_body,
)

# Target a single widget by slug XOR entity_id (an entity_id resolves to its tracked widget's
# slug). Shared by widget_refresh and delete_widget so the targeting contract is defined once.
SCHEMA_WIDGET_TARGET = vol.All(
    vol.Schema(
        {
            **_ENTRY_TARGET_FIELD,
            vol.Exclusive("slug", "widget_target"): validate_slug,
            vol.Exclusive("entity_id", "widget_target"): cv.entity_id,
        }
    ),
    cv.has_at_least_one_key("slug", "entity_id"),
)
SCHEMA_WIDGET_REFRESH = SCHEMA_WIDGET_TARGET
SCHEMA_DELETE_WIDGET = SCHEMA_WIDGET_TARGET


def _target_entries(hass: HomeAssistant, call: ServiceCall, *, single: bool = False) -> list[tuple[ConfigEntry, dict]]:
    """The loaded config entries (one per PushWard account) a service call goes to.

    config_entry_id names them; without it the call goes to every loaded entry, in the
    order they were added. single is for calls whose ids or response belong to one
    account: with several entries set up, those have to name it, even while all but one
    are down (otherwise they would quietly reach whichever account is up).
    """
    domain_data = hass.data.get(DOMAIN) or {}
    configured = hass.config_entries.async_entries(DOMAIN, include_ignore=False, include_disabled=False)
    loaded = [(entry, domain_data[entry.entry_id]) for entry in configured if entry.entry_id in domain_data]
    if not loaded:
        raise HomeAssistantError("PushWard is not configured. Add the integration via Settings → Devices & Services.")
    if (wanted := call.data.get(ATTR_CONFIG_ENTRY_ID)) is not None:
        by_id = {entry.entry_id: (entry, data) for entry, data in loaded}
        if missing := next((entry_id for entry_id in wanted if entry_id not in by_id), None):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_loaded",
                translation_placeholders={"config_entry_id": missing},
            )
        if single and len(wanted) > 1:
            raise _config_entry_required(call)
        return [by_id[entry_id] for entry_id in wanted]
    if single and len(configured) > 1:
        raise _config_entry_required(call)
    if skipped := [entry.title for entry in configured if entry.entry_id not in domain_data]:
        # The entry card already shows the failed or reauth state; this names the skip.
        _LOGGER.debug("PushWard %s skipped accounts that are not loaded: %s", call.service, ", ".join(skipped))
    return loaded


def _config_entry_required(call: ServiceCall) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="config_entry_required",
        translation_placeholders={"service": f"{DOMAIN}.{call.service}"},
    )


def _single_api(hass: HomeAssistant, call: ServiceCall) -> PushWardApiClient:
    """The API client of the one account a call addresses (see _target_entries)."""
    [(_, data)] = _target_entries(hass, call, single=True)
    return data["api"]


# Refusals the user can act on, by Problem code: shown as translated validation
# errors instead of the raw server message.
_TRANSLATED_ERROR_CODES = {
    "notification_receipt.limit_exceeded": "receipt_limit_exceeded",
    "notification_receipt.disabled": "receipts_disabled",
    "notification.encryption_unavailable": "e2e_unavailable",
    "notification.encrypted_too_large": "e2e_too_large",
}


@contextmanager
def _surface_api_errors():
    """Translate PushWard API errors into user-facing HA errors.

    Without this, an exception from the API bubbles up to the service layer as a
    generic "Unknown error" with no hint of the cause. A 403 (missing capability,
    unverified recipient, …) is user-fixable, so it becomes a ServiceValidationError;
    so is an exhausted quota (wait for the reset or upgrade). Everything else
    (4xx/5xx/connection) becomes a HomeAssistantError carrying the server's message.
    """
    try:
        yield
    except PushWardAccountPermissionError as err:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="account_permission_required") from err
    except (PushWardForbiddenError, PushWardQuotaExceededError) as err:
        raise ServiceValidationError(str(err)) from err
    except PushWardApiError as err:
        if (translation_key := _TRANSLATED_ERROR_CODES.get(err.code)) is not None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key=translation_key) from err
        raise HomeAssistantError(str(err)) from err
    except E2EError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="e2e_seal_failed",
            translation_placeholders={"error": str(err)},
        ) from err


async def _fan_out(
    targets: list[tuple[ConfigEntry, dict]], send: Callable[[dict], Coroutine[Any, Any, Any]]
) -> list[Any]:
    """Run send (one API call, given the entry's data) for every targeted account.

    One account failing (a quota, a missing permission) must not keep the others from
    getting the update, so every account is tried before the first error is raised;
    with several accounts each failure is logged with the account it came from.
    """

    async def surfaced(data: dict) -> Any:
        with _surface_api_errors():
            return await send(data)

    results = await asyncio.gather(*(surfaced(data) for _, data in targets), return_exceptions=True)
    entries = [entry for entry, _ in targets]
    failures = [(entry, res) for entry, res in zip(entries, results, strict=True) if isinstance(res, BaseException)]
    if len(targets) > 1:
        for entry, err in failures:
            _LOGGER.warning("PushWard account %s: %s", entry.title, err)
    if failures:
        raise failures[0][1]
    return results


def _url_holders(payload: dict) -> list[tuple[dict, str, bool]]:
    """(object, key, silent) for every tap target and button url an activity or notification payload carries.

    silent marks a url the phone requests in the background rather than opens: media
    controls and approval options always, any other action object unless it sets
    foreground. The plain url / secondary_url strings are always opened.
    """
    routed = [payload.get(key) for key in ("tap_action", "url_action", "secondary_url_action")]
    routed += [tile.get("url_action") for tile in payload.get("tiles") or []]
    routed += payload.get("actions") or []  # notification buttons
    controls = payload.get("controls") or {}
    webhooks = [control for slot, control in controls.items() if slot != "extra"]
    webhooks += controls.get("extra") or []
    webhooks += payload.get("options") or []  # approval
    holders = [(payload, "url", False), (payload, "secondary_url", False)]
    holders += [(action, "url", not action.get("foreground")) for action in routed if isinstance(action, dict)]
    holders += [(action, "url", True) for action in webhooks if isinstance(action, dict)]
    return holders


def _ha_base_url(hass: HomeAssistant, path: str, *, https: bool) -> str:
    """Home Assistant's external URL, else its Home Assistant Cloud URL, to put path on.

    Never the internal one: the phone that gets the push is often away from home.
    allow_ip keeps an external URL on a bare IP, which get_url skips by default once
    Home Assistant serves TLS itself. https is for a silent request: the iOS extensions
    that fire those ship no App Transport Security exception, and Android drops a
    cleartext button, so an http external URL gives way to the Cloud URL. get_url's
    require_ssl also refuses https on a bare IP, hence the second lookup only after the
    first one came back http.
    """
    try:
        url = get_url(hass, allow_internal=False, allow_ip=True)
    except NoURLAvailableError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="external_url_required",
            translation_placeholders={"path": path},
        ) from err
    if https and urlparse(url).scheme != "https":
        try:
            url = get_url(hass, allow_internal=False, require_ssl=True)
        except NoURLAvailableError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="https_external_url_required",
                translation_placeholders={"path": path},
            ) from err
    return url.rstrip("/")


def _resolve_ha_paths(hass: HomeAssistant, payload: dict, *, url_validator=validate_tap_action_url) -> dict:
    """The payload with every Home Assistant path (/lovelace/kitchen) turned into a URL the phone can use.

    The base comes from _ha_base_url, https for a silent request. A payload without a
    path comes back untouched, as the same object. url_validator checks the payload's
    own url (send_notification's is http(s) only); button urls get
    validate_tap_action_url, like the schema gives them.
    """
    if not any(_is_ha_path(holder.get(key)) for holder, key, _ in _url_holders(payload)):
        return payload
    payload = copy.deepcopy(payload)
    bases: dict[bool, str] = {}
    for holder, key, silent in _url_holders(payload):
        path = holder.get(key)
        if not _is_ha_path(path):
            continue
        if silent not in bases:
            bases[silent] = _ha_base_url(hass, path, https=silent)
        url = bases[silent] + path
        validator = url_validator if holder is payload else validate_tap_action_url
        try:
            holder[key] = validator(url)
        except vol.Invalid as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="ha_path_invalid",
                translation_placeholders={"url": url, "error": str(err)},
            ) from err
    return payload


async def _send_activity_update(hass: HomeAssistant, call: ServiceCall, *, template: str | None = None) -> None:
    """PATCH an activity from a service call.

    sound/priority and the ended/stale/dismissal TTLs are top-level PATCH kwargs; every
    remaining field is content. state_text is the user-facing name for the content "state"
    string. The per-template actions inject their template (their schema omits it); the
    deprecated alias lets the caller pass it.
    """
    targets = _target_entries(hass, call)
    content = dict(call.data)
    content.pop(ATTR_CONFIG_ENTRY_ID, None)
    slug = content.pop("slug")
    state = content.pop("state")
    sound = content.pop("sound", None) or None
    priority = content.pop("priority", None)
    ended_ttl = content.pop("ended_ttl", None)
    stale_ttl = content.pop("stale_ttl", None)
    dismissal_ttl = content.pop("dismissal_ttl", None)
    if "state_text" in content:
        content["state"] = content.pop("state_text")
    if template is not None:
        content["template"] = template
    elif (canonical := TEMPLATE_ALIASES.get(content.get("template"))) is not None:
        # Only the deprecated alias lets the caller name the template; "timer" is
        # what the docs call countdown.
        content["template"] = canonical
    content = _resolve_ha_paths(hass, content)
    # An automation that names a picture should not also have to hash it; a failure
    # here is silent and just leaves the activity relying on the URL alone.
    await async_ensure_thumbhash(hass, content)
    await _fan_out(
        targets,
        lambda data: data["api"].update_activity(
            slug,
            state,
            content,
            sound=sound,
            priority=priority,
            ended_ttl=ended_ttl,
            stale_ttl=stale_ttl,
            dismissal_ttl=dismissal_ttl,
        ),
    )


async def _async_handle_update_activity(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the deprecated update_activity service call.

    Superseded by the per-template ``update_activity_<template>`` services. Kept as a
    backward-compatible alias; raises an idempotent Repair issue (cleared on restart once
    automations migrate) instead of logging a warning on every call.
    """
    ir.async_create_issue(
        hass,
        DOMAIN,
        "deprecated_update_activity",
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="deprecated_update_activity",
    )
    await _send_activity_update(hass, call)


async def _async_handle_update_template(hass: HomeAssistant, call: ServiceCall, *, template: str) -> None:
    """Handle an update_activity_<template> service call (template implied by the name)."""
    await _send_activity_update(hass, call, template=template)


async def _async_handle_create_activity(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the create_activity service call."""
    await _fan_out(
        _target_entries(hass, call),
        lambda data: data["api"].create_activity(
            slug=call.data["slug"],
            name=call.data["name"],
            priority=call.data["priority"],
            ended_ttl=call.data.get("ended_ttl"),
            stale_ttl=call.data.get("stale_ttl"),
            dismissal_ttl=call.data.get("dismissal_ttl"),
        ),
    )


async def _async_handle_end_activity(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the end_activity service call."""
    targets = _target_entries(hass, call)
    slug = call.data["slug"]
    content = {}
    if "completion_message" in call.data:
        content["completion_message"] = call.data["completion_message"]
    await _fan_out(targets, lambda data: data["api"].update_activity(slug, ACTIVITY_STATE_ENDED, content))


async def _async_handle_delete_activity(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the delete_activity service call."""
    await _fan_out(_target_entries(hass, call), lambda data: data["api"].delete_activity(call.data["slug"]))


async def _async_handle_pause_timer(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the pause_timer service call: pause or resume a countdown's clock.

    The PATCH names neither state nor template. "ongoing" on an ended activity
    starts a new run, and a template would turn any other card into a countdown;
    without either the server keeps both, and refuses paused off the countdown.
    """
    slug = call.data["slug"]
    content = {"paused": call.data["paused"]}
    await _fan_out(_target_entries(hass, call), lambda data: data["api"].update_activity(slug, None, content))


async def _async_handle_generate_thumbhash(hass: HomeAssistant, call: ServiceCall) -> dict[str, str]:
    """Handle the generate_thumbhash service call.

    Response-only: it touches no activity, it just hands back a hash to paste into an
    automation or an entity's image settings. Unlike the automatic path this reports
    failures, because the user explicitly asked for a hash.
    """
    url = call.data.get("image_url")
    path = call.data.get("image_path")
    try:
        if url:
            thumbhash = await async_thumbhash_for_url(hass, url, use_cache=False)
        else:
            thumbhash = await async_thumbhash_for_path(hass, path)
    except ThumbhashError as err:
        detail = str(err)
        if (user_id := call.context.user_id) is not None:
            user = await hass.auth.async_get_user(user_id)
            if user is None or not user.is_admin:
                # Which hosts and ports answer, and how, is not a non-admin's to map;
                # the detail goes to the log for the admin instead.
                _LOGGER.warning("PushWard could not make a ThumbHash for a non-admin user: %s", detail)
                detail = "could not fetch or decode the image"
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="thumbhash_failed",
            translation_placeholders={"error": detail},
        ) from err
    return {"thumbhash": thumbhash}


_NOTIFICATION_FIELDS = [
    "subtitle",
    "level",
    "volume",
    "thread_id",
    "collapse_id",
    "source",
    "source_display_name",
    "activity_slug",
    "url",
    "open_url_on_tap",
    "media",
    "icon_url",
    "metadata",
    "actions",
    "acknowledge",
    "tags",
    "callback_url",
    "snooze",
]


async def _async_handle_send_notification(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Handle the send_notification service call.

    With send_at and/or recurrence the notification is queued server-side
    instead of sent now, and the optional response carries the id to cancel it
    with. Sent now, the response says whether the server records an answer
    (answerable: at least one action had no url), read with get_notification_answer,
    and for an acknowledged notification carries its receipt, or acknowledge_refused
    when the server refused the acknowledge and it went out once without repeats.
    """
    # The response carries ids that belong to one account, so asking for it means naming one.
    targets = _target_entries(hass, call, single=call.return_response)
    kwargs: dict = {field: call.data[field] for field in _NOTIFICATION_FIELDS if field in call.data}
    kwargs = _resolve_ha_paths(hass, kwargs, url_validator=validate_url)
    send_at = call.data.get("send_at")
    recurrence = call.data.get("recurrence")
    if recurrence is not None:
        # cron times are wall-clock times in this zone, kept across DST changes.
        recurrence = {"timezone": hass.config.time_zone, **recurrence}
    results = await _fan_out(
        targets,
        lambda data: data["api"].create_notification(
            title=call.data["title"],
            body=call.data["body"],
            push=call.data["push"],
            send_at=send_at,
            recurrence=recurrence,
            **kwargs,
        ),
    )
    if not call.return_response:
        return None
    created = results[0] or {}
    if send_at is None and recurrence is None:
        response: dict = {"notification_id": created.get("id"), "answerable": bool(created.get("answerable"))}
        if created.get("receipt") is not None:
            response["receipt"] = created["receipt"]
        if created.get("acknowledge_refused"):
            response["acknowledge_refused"] = created["acknowledge_refused"]
        return response
    return {
        "scheduled_notification_id": created.get("id"),
        "send_at": created.get("send_at"),
        "recurrence": created.get("recurrence"),
    }


async def _async_handle_get_notification_answer(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Wait up to timeout seconds for the answer to a notification sent with url-less actions."""
    api = _single_api(hass, call)
    notification_id = call.data["notification_id"]
    with _surface_api_errors():
        try:
            return await api.wait_for_notification_answer(notification_id, call.data["timeout"])
        except PushWardNotFoundError as err:
            raise ServiceValidationError(
                f"Notification {notification_id} has no answer to read: none of its actions was sent without"
                " a url, it was sent with another integration key, or it is older than 30 days"
            ) from err


async def _async_handle_cancel_scheduled_notification(hass: HomeAssistant, call: ServiceCall) -> None:
    """Cancel a scheduled notification. Unknown ids are a no-op."""
    api = _single_api(hass, call)
    with _surface_api_errors():
        await api.cancel_scheduled_notification(call.data["scheduled_notification_id"])


async def _async_handle_cancel_notifications(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Stop acknowledged notifications repeating: every active one with a tag, or one by id."""
    if "tag" in call.data:
        # Every account stops its own receipts with the tag.
        tag = call.data["tag"]
        counts = await _fan_out(
            _target_entries(hass, call), lambda data: data["api"].cancel_notification_receipts_by_tag(tag)
        )
        return {"canceled": sum(counts)} if call.return_response else None
    api = _single_api(hass, call)
    notification_id = call.data["notification_id"]
    with _surface_api_errors():
        try:
            response = {"receipt": await api.cancel_notification_receipt(notification_id)}
        except PushWardNotFoundError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="receipt_not_found",
                translation_placeholders={"notification_id": str(notification_id)},
            ) from err
    return response if call.return_response else None


async def _async_handle_clear_notification(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Take back the notifications sent with a collapse_id, on every targeted account."""
    collapse_id = call.data["collapse_id"]
    counts = await _fan_out(_target_entries(hass, call), lambda data: data["api"].retract_notifications(collapse_id))
    return {"devices": sum(counts)} if call.return_response else None


async def _write_mutes(
    hass: HomeAssistant, call: ServiceCall, write: Callable[[PushWardApiClient], Coroutine[Any, Any, Any]]
) -> None:
    """Run a mute change on every targeted account; a change to "*" re-reads the pause switch's state."""

    async def send(data: dict) -> None:
        await write(data["api"])
        if call.data["target"] == MUTE_TARGET_ALL:
            await data["mute_coordinator"].async_refresh()

    await _fan_out(_target_entries(hass, call), send)


async def _async_handle_mute(hass: HomeAssistant, call: ServiceCall) -> None:
    """Mute a source, an activity or "*" (everything but critical alerts) on every device of the account."""
    until = call.data.get("until")
    if (duration := call.data.get("duration")) is not None:
        until = dt_util.utcnow() + duration
    await _write_mutes(
        hass,
        call,
        lambda api: api.create_mute(
            call.data["target"],
            applies_to=call.data["applies_to"],
            mode=call.data["mode"],
            label=call.data.get("label"),
            until=until,
        ),
    )


async def _async_handle_unmute(hass: HomeAssistant, call: ServiceCall) -> None:
    """Remove a target's mutes, daily schedules excepted. Nothing to remove is not an error."""
    await _write_mutes(hass, call, lambda api: api.unmute(call.data["target"], call.data.get("applies_to")))


async def _async_handle_list_scheduled_notifications(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Return scheduled notifications: pending soonest first, any other status latest first."""
    api = _single_api(hass, call)
    with _surface_api_errors():
        items = await api.list_scheduled_notifications(call.data["status"])
    return {"scheduled_notifications": items}


async def _async_handle_send_email(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the send_email service call.

    One account sends it: the recipient is named in the call, so sending from every
    account would only deliver copies (or fail where the address is not verified).
    """
    api = _single_api(hass, call)
    with _surface_api_errors():
        await api.send_email(
            to=call.data["to"],
            subject=call.data["subject"],
            text_body=call.data.get("body") or None,
            html_body=call.data.get("html_body") or None,
        )


async def _async_handle_widget_refresh(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the widget_refresh service call.

    Routes the refresh to each targeted config entry's WidgetManager at once; the
    managers that own the slug / entity_id refresh it, others raise ValueError.
    """
    slug = call.data.get("slug")
    entity_id = call.data.get("entity_id")
    managers: list[WidgetManager] = [
        manager for _, data in _target_entries(hass, call) if (manager := data.get("widget_manager")) is not None
    ]
    results = await asyncio.gather(
        *(manager.async_refresh(slug=slug, entity_id=entity_id) for manager in managers), return_exceptions=True
    )
    if errors := [err for err in results if isinstance(err, BaseException) and not isinstance(err, ValueError)]:
        raise errors[0]
    if all(isinstance(result, ValueError) for result in results):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="widget_not_found",
            translation_placeholders={"slug": slug or "", "entity_id": entity_id or ""},
        )


async def _async_handle_delete_widget(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the delete_widget service call.

    Deletes the server-side widget (DELETE /widgets/{slug}). If a tracked_widget subentry
    still drives this slug it will be recreated on the next restart/sync — remove the subentry
    to delete it permanently (subentry removal also deletes the server widget automatically).
    A slug is deleted on every targeted account (404 is a no-op); an entity_id only on the
    accounts with a tracked widget whose own entity it is (a stat-list row does not count),
    each by its own slug. Two such widgets on one account are refused: the slug tells them apart.
    """
    targets = _target_entries(hass, call)
    if (slug := call.data.get("slug")) is not None:
        await _fan_out(targets, lambda data: data["api"].delete_widget(slug))
        return
    entity_id = call.data["entity_id"]
    owners = [
        (entry, data)
        for entry, data in targets
        if (manager := data.get("widget_manager")) is not None and manager.slugs_for_entity(entity_id)
    ]
    if not owners:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="widget_not_found",
            translation_placeholders={"slug": "", "entity_id": entity_id},
        )
    # Checked on every account before any delete, so a refusal deletes nothing.
    for _, data in owners:
        if len(slugs := data["widget_manager"].slugs_for_entity(entity_id)) > 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="widget_entity_ambiguous",
                translation_placeholders={"entity_id": entity_id, "slugs": ", ".join(slugs)},
            )
    await _fan_out(
        owners, lambda data: data["api"].delete_widget(data["widget_manager"].slugs_for_entity(entity_id)[0])
    )


def _register_services(hass: HomeAssistant) -> None:
    """Register PushWard services (only once)."""
    if hass.services.has_service(DOMAIN, SERVICE_UPDATE_ACTIVITY):
        return

    hass.services.async_register(
        DOMAIN, SERVICE_UPDATE_ACTIVITY, partial(_async_handle_update_activity, hass), SCHEMA_UPDATE_ACTIVITY
    )
    for template in SERVICE_TEMPLATES:
        hass.services.async_register(
            DOMAIN,
            f"{SERVICE_UPDATE_TEMPLATE_PREFIX}{template}",
            partial(_async_handle_update_template, hass, template=template),
            _UPDATE_TEMPLATE_SCHEMAS[template],
        )
    hass.services.async_register(
        DOMAIN, SERVICE_CREATE_ACTIVITY, partial(_async_handle_create_activity, hass), SCHEMA_CREATE_ACTIVITY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_END_ACTIVITY, partial(_async_handle_end_activity, hass), SCHEMA_END_ACTIVITY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_DELETE_ACTIVITY, partial(_async_handle_delete_activity, hass), SCHEMA_DELETE_ACTIVITY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_PAUSE_TIMER, partial(_async_handle_pause_timer, hass), SCHEMA_PAUSE_TIMER
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GENERATE_THUMBHASH,
        partial(_async_handle_generate_thumbhash, hass),
        SCHEMA_GENERATE_THUMBHASH,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_NOTIFICATION,
        partial(_async_handle_send_notification, hass),
        SCHEMA_SEND_NOTIFICATION,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CANCEL_SCHEDULED_NOTIFICATION,
        partial(_async_handle_cancel_scheduled_notification, hass),
        SCHEMA_CANCEL_SCHEDULED_NOTIFICATION,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_LIST_SCHEDULED_NOTIFICATIONS,
        partial(_async_handle_list_scheduled_notifications, hass),
        SCHEMA_LIST_SCHEDULED_NOTIFICATIONS,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_NOTIFICATION_ANSWER,
        partial(_async_handle_get_notification_answer, hass),
        SCHEMA_GET_NOTIFICATION_ANSWER,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CANCEL_NOTIFICATIONS,
        partial(_async_handle_cancel_notifications, hass),
        SCHEMA_CANCEL_NOTIFICATIONS,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CLEAR_NOTIFICATION,
        partial(_async_handle_clear_notification, hass),
        SCHEMA_CLEAR_NOTIFICATION,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, SERVICE_MUTE, partial(_async_handle_mute, hass), SCHEMA_MUTE)
    hass.services.async_register(DOMAIN, SERVICE_UNMUTE, partial(_async_handle_unmute, hass), SCHEMA_UNMUTE)
    hass.services.async_register(DOMAIN, SERVICE_SEND_EMAIL, partial(_async_handle_send_email, hass), SCHEMA_SEND_EMAIL)
    hass.services.async_register(
        DOMAIN, SERVICE_WIDGET_REFRESH, partial(_async_handle_widget_refresh, hass), SCHEMA_WIDGET_REFRESH
    )
    hass.services.async_register(
        DOMAIN, SERVICE_DELETE_WIDGET, partial(_async_handle_delete_widget, hass), SCHEMA_DELETE_WIDGET
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register PushWard services at component setup.

    Services live for the component's lifetime (not per config entry) so automations that
    reference them validate even before an entry loads; the handlers raise a clear error via
    ``_target_entries`` when no entry is configured.
    """
    _register_services(hass)
    async_register_media_control_view(hass)
    await async_register_static_path(hass)
    async_register_commands(hass)
    return True


def _e2e_key(entry: ConfigEntry) -> bytes | None:
    """The encryption key from the entry options (the options flow stored it validated)."""
    raw = entry.options.get(CONF_E2E_KEY)
    return parse_key(raw) if raw else None


def _entity_configs(entry: ConfigEntry) -> list[dict]:
    """The tracked-entity configs, each tagged with the subentry that owns it.

    The id is Home Assistant's and is never stored in the data, but a media control
    URL has to name the subentry its callback then looks up - so it rides along on
    the copy the manager works from.
    """
    return [
        {**sub.data, CONF_SUBENTRY_ID: sub.subentry_id}
        for sub in entry.subentries.values()
        if sub.subentry_type == SUBENTRY_TYPE_ENTITY
    ]


@callback
def _adopt_account_id(hass: HomeAssistant, entry: ConfigEntry, me: dict | None) -> None:
    """Give an entry from before several accounts were allowed its account's id.

    Those entries carry the domain as their unique_id. The config flow keys entries by
    the /auth/me id, which the first usage refresh has just read.
    """
    if entry.unique_id != DOMAIN or not (account_id := (me or {}).get("id")):
        return
    account_id = str(account_id)
    if hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, account_id) is not None:
        _LOGGER.warning("PushWard entry %s uses the same account as another entry", entry.title)
        return
    hass.config_entries.async_update_entry(entry, unique_id=account_id)


@callback
def _heal_subentry_unique_ids(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Give each tracked entity and widget the unique_id of what it tracks.

    Older versions moved a subentry to another entity or slug on reconfigure but kept
    the old unique_id, which then blocks adding or moving another subentry onto it.
    The stale ones drop their id first, so swapped or chained ids all resolve; a
    duplicate of an id another subentry rightly holds stays without one.
    """
    keys = {SUBENTRY_TYPE_ENTITY: CONF_ENTITY_ID, SUBENTRY_TYPE_WIDGET: CONF_SLUG}
    stale = [
        sub
        for sub in entry.subentries.values()
        if sub.subentry_type in keys and sub.unique_id != sub.data.get(keys[sub.subentry_type])
    ]
    for sub in stale:
        hass.config_entries.async_update_subentry(entry, sub, unique_id=None)
    for sub in stale:
        want = sub.data.get(keys[sub.subentry_type])
        if want and all(other.unique_id != want for other in entry.subentries.values()):
            hass.config_entries.async_update_subentry(entry, sub, unique_id=want)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up PushWard from a config entry."""
    # Before the update listener is registered, so the re-keying reloads nothing.
    _heal_subentry_unique_ids(hass, entry)
    session = async_get_clientsession(hass)
    # One quota gate per entry: the client arms it on a quota 429, the coordinator
    # releases it once /auth/me shows the counters back under the cap.
    quota_gate = QuotaGate(hass, entry.entry_id)
    entry.async_on_unload(quota_gate.async_shutdown)
    api = PushWardApiClient(
        session,
        entry.data[CONF_SERVER_URL],
        entry.data[CONF_INTEGRATION_KEY],
        quota_gate=quota_gate,
        e2e_key=_e2e_key(entry),
    )

    # The usage coordinator's first refresh doubles as the connection/key check:
    # a bad key surfaces as ConfigEntryAuthFailed (→ reauth); a transient failure
    # surfaces as UpdateFailed, which async_config_entry_first_refresh translates
    # to ConfigEntryNotReady (→ retry).
    coordinator = PushWardUsageCoordinator(hass, api, entry, quota_gate)
    await coordinator.async_config_entry_first_refresh()
    _adopt_account_id(hass, entry, coordinator.data)

    # Before the managers start: the to-do reminders they schedule are answerable too.
    answer_stream = AnswerStream(hass, api, entry, entry.data[CONF_INTEGRATION_KEY])
    await answer_stream.async_start()
    entry.async_on_unload(answer_stream.async_stop)

    entities = _entity_configs(entry)
    widgets = [dict(sub.data) for sub in entry.subentries.values() if sub.subentry_type == SUBENTRY_TYPE_WIDGET]
    manager = ActivityManager(hass, api, entities, entry)
    widget_manager = WidgetManager(hass, api, widgets, entry)
    todo_manager = TodoReminderManager(
        hass, api, todo_configs(entry), entry, entry.data[CONF_INTEGRATION_KEY], answer_stream=answer_stream
    )
    await asyncio.gather(manager.async_start(), widget_manager.async_start(), todo_manager.async_start())

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "api": api,
        "manager": manager,
        "widget_manager": widget_manager,
        "todo_manager": todo_manager,
        "coordinator": coordinator,
        # Refreshed by the pause switch once added, so a key that cannot read mutes fails nothing else.
        "mute_coordinator": PushWardMuteCoordinator(hass, api, entry, coordinator),
        "quota_gate": quota_gate,
        "answer_stream": answer_stream,
        "e2e_key": entry.options.get(CONF_E2E_KEY),
        # Two saves close together (back-to-back panel edits) must not interleave reloads.
        "reload_lock": asyncio.Lock(),
    }
    await async_register_panel(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))

    return True


async def _async_entry_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle config entry or subentry updates: reload entity, widget and to-do tracking."""
    data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if data is None:
        return
    # The options hold only the encryption key, which the client takes as is.
    # Reloading the managers for it would end and restart every Live Activity.
    if entry.options.get(CONF_E2E_KEY) != data.get("e2e_key"):
        data["e2e_key"] = entry.options.get(CONF_E2E_KEY)
        data["api"].e2e_key = _e2e_key(entry)
        if (todo_manager := data.get("todo_manager")) is not None:
            todo_manager.async_retry_refused()
        return
    async with data["reload_lock"]:
        if hass.data.get(DOMAIN, {}).get(entry.entry_id) is not data:
            return  # unloaded while this reload waited: restarting its managers would orphan them
        # Read inside the lock, so a reload that waited applies the newest subentries.
        entities = _entity_configs(entry)
        widgets = [dict(sub.data) for sub in entry.subentries.values() if sub.subentry_type == SUBENTRY_TYPE_WIDGET]
        widget_manager: WidgetManager | None = data.get("widget_manager")
        todo_manager: TodoReminderManager | None = data.get("todo_manager")
        # Only a manager whose configs changed restarts: a reload ends and restarts
        # every card it owns, and every subentry save, reauth or id heal lands here.
        reloads = []
        if entities != data["manager"]._entities:
            reloads.append(data["manager"].async_reload(entities))
        if widget_manager is not None and widgets != widget_manager._widgets:
            reloads.append(widget_manager.async_reload(widgets))
        if todo_manager is not None:
            reloads.append(todo_manager.async_reload(todo_configs(entry)))
        await asyncio.gather(*reloads)


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Migrate old config entry to current version."""
    _LOGGER.debug("Migrating PushWard from version %s", config_entry.version)

    if config_entry.version == 1:
        # V1 stored entities in options; V2 uses subentries.
        # Clear legacy options — users re-add entities as subentries.
        hass.config_entries.async_update_entry(config_entry, version=2, options={})

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload PushWard config entry."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False

    data = hass.data[DOMAIN].pop(entry.entry_id, None)
    # Decided before the stops yield: an entry set up meanwhile keeps its panel.
    if not hass.data[DOMAIN]:
        async_remove_panel(hass)
    if data:
        widget_manager: WidgetManager | None = data.get("widget_manager")
        todo_manager: TodoReminderManager | None = data.get("todo_manager")
        # Waits out a reload already running; one still queued finds the entry gone and skips.
        async with data["reload_lock"]:
            stops = [data["manager"].async_stop()]
            if widget_manager is not None:
                stops.append(widget_manager.async_stop())
            if todo_manager is not None:
                stops.append(todo_manager.async_stop())
            await asyncio.gather(*stops)

    # Non-persistent usage-limit repair issues clear on restart but not on a plain
    # unload/reload — drop any outstanding ones so they don't linger after teardown.
    for resource in USAGE_LIMIT_RESOURCES:
        ir.async_delete_issue(hass, DOMAIN, usage_limit_issue_id(entry.entry_id, resource.used_key))

    # Reloading is how a user asks the integration to look again, so the remembered
    # image hashes go with everything else scoped to the entry.
    clear_thumbhash_cache(hass)

    return True


async def _panel_cleanup(call: Coroutine[Any, Any, None], what: str) -> None:
    """One best-effort call removing a panel test item, given up after PANEL_CLEANUP_TIMEOUT."""
    try:
        async with asyncio.timeout(PANEL_CLEANUP_TIMEOUT):
            await call
    except Exception as err:
        _LOGGER.debug("Could not remove the panel's test %s: %r", what, err)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete server-side widgets and pending to-do reminders, then the persisted stores.

    Removing the whole integration must also delete every tracked widget server-side
    (otherwise the widget rows + device widget-push tokens leak forever) and cancel the
    reminders its to-do lists still have pending. Per-subentry removal is handled by the
    managers' async_reload, but no manager is live here (async_unload_entry already ran
    and popped hass.data), so build a throwaway client from entry.data.
    """
    widget_store = build_widget_store(hass, entry.entry_id)
    # The cache also holds removed subentries' widgets whose delete has not landed yet.
    widget_slugs = set(await async_load_widget_cache(widget_store)) | {
        slug
        for sub in entry.subentries.values()
        if sub.subentry_type == SUBENTRY_TYPE_WIDGET and (slug := sub.data.get(CONF_SLUG))
    }
    api = PushWardApiClient(
        async_get_clientsession(hass),
        entry.data[CONF_SERVER_URL],
        entry.data[CONF_INTEGRATION_KEY],
    )
    # delete_widget is 404-safe; isolate failures so one bad slug can't strand the rest.
    # The panel's test items outlive the subentries that previewed them, but most entries
    # never had any, so their cleanup gets a short cap instead of the full retry loop.
    await asyncio.gather(
        _panel_cleanup(api.delete_widget(PREVIEW_WIDGET_SLUG), "widget"),
        # DELETE ends the test activity too, and unlike an ended update it is not metered and 404-safe.
        _panel_cleanup(api.delete_activity(PREVIEW_ACTIVITY_SLUG), "activity"),
        *(api.delete_widget(slug) for slug in widget_slugs),
        return_exceptions=True,
    )
    await async_cancel_stored_schedules(hass, api, entry.entry_id)
    await build_history_store(hass, entry.entry_id).async_remove()
    await widget_store.async_remove()
    await build_answer_store(hass, entry.entry_id).async_remove()
