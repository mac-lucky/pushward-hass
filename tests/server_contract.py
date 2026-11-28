"""PushWard REST API contract assertions for tests.

This module encodes the **public** PushWard API validation contract — the same
constraints advertised by the public OpenAPI spec and already mirrored by the
caps in ``custom_components/pushward/const.py``. It exists so realistic tests can
assert that whatever the integration's mappers emit would be *accepted* by the
PushWard server, not merely that it has the shape we expected locally.

It is a faithful re-statement of documented limits (template-required fields,
length caps, colour/slug/tap-action rules), built from the public constants the
integration already ships. It contains no server implementation — only the
public contract that the integration is required to honour. Caps that exist in
``const.py`` are imported from there (single source of truth); the few public
limits ``const.py`` does not yet name are defined once at the top of this module.

Usage::

    from .server_contract import assert_valid_activity_content, assert_valid_widget_content

    content = map_content(state, config)
    assert_valid_activity_content(content)
"""

from __future__ import annotations

import base64
import binascii
import ipaddress
import math
import re
import time
from datetime import datetime, timedelta
from typing import NoReturn
from urllib.parse import urlparse

from custom_components.pushward.const import (
    ACK_ACTION_TITLE_MAX,
    ACK_EXPIRE_SECONDS_MAX,
    ACK_EXPIRE_SECONDS_MIN,
    ACK_REPEAT_SECONDS_MAX,
    ACK_REPEAT_SECONDS_MIN,
    ACTIVITY_UNIT_MAX,
    APPROVAL_DETAIL_LABEL_MAX,
    APPROVAL_DETAIL_VALUE_MAX,
    APPROVAL_DETAILS_MAX,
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
    CHECKLIST_ITEM_LABEL_MAX,
    CHECKLIST_ITEMS_MAX,
    CHECKLIST_ITEMS_MIN,
    CODE_MAX,
    CODE_QR_MAX_BYTES,
    COUNTDOWN_DIRECTION_UP,
    COUNTDOWN_DIRECTIONS,
    COUNTDOWN_DOWN_ONLY_FIELDS,
    GAUGE_THRESHOLDS_MAX,
    IMAGE_SHAPES,
    IMAGE_THUMBHASH_MAX,
    IMAGE_URL_MAX,
    LOG_LEVELS,
    LOG_LINE_TEXT_MAX,
    LOG_MAX_LINES,
    MAX_COMPACT_LABEL_LEN,
    MAX_COMPACT_TRAILING_ICON_LEN,
    MAX_COMPACT_TRAILING_LABEL_LEN,
    MAX_LONG_TEXT_LEN,
    MAX_SEVERITY_LABEL_LEN,
    MAX_TAP_ACTION_ICON_LEN,
    MAX_TAP_ACTION_TITLE_LEN,
    MAX_TEXT_LEN,
    MAX_URL_LEN,
    MEDIA_CONTROL_SLOTS,
    MEDIA_DURATION_MAX,
    MEDIA_EXTRA_CONTROLS_MAX,
    MEDIA_POSITION_MAX_AGE,
    MEDIA_TITLE_MAX,
    NOTIFICATION_ACTIONS_MAX,
    NOTIFICATION_LEVELS,
    NOTIFICATION_TAG_MAX_LEN,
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
    SCALES,
    SCHEDULE_LEVELS,
    SERVICE_TEMPLATES,
    SEVERITIES,
    SNOOZE_SECONDS_MAX,
    SNOOZE_SECONDS_MIN,
    SOUNDS,
    STEP_LABEL_MAX,
    STEP_ROW_MAX,
    STEP_ROW_MIN,
    THRESHOLD_LABEL_MAX,
    THRESHOLDS_MAX,
    TIMELINE_MAX_SERIES,
    TIMELINE_SERIES_LABEL_MAX,
    TIMER_STYLES,
    TOTAL_STEPS_MAX,
    WARNING_THRESHOLD_MAX,
    WIDGET_CHECK_LABEL_MAX,
    WIDGET_DATE_FLOOR_TS,
    WIDGET_DATE_HORIZON_DAYS,
    WIDGET_DEVICE_SORT_DIRECTIONS,
    WIDGET_DEVICE_SORT_FIELDS,
    WIDGET_EXPIRED_TEXT_MAX,
    WIDGET_LABEL_MAX,
    WIDGET_MAX_BATTERY_DEVICES,
    WIDGET_MAX_CHECKS,
    WIDGET_MAX_DEVICE_SORT_KEYS,
    WIDGET_MAX_FLOW_INPUTS,
    WIDGET_MAX_HEATMAP_CELLS,
    WIDGET_MAX_SCHEDULE_PERIODS,
    WIDGET_MAX_STAT_ROWS,
    WIDGET_MAX_TREND_POINTS,
    WIDGET_MIN_HEATMAP_CELLS,
    WIDGET_MIN_TREND_POINTS,
    WIDGET_NODE_ICON_MAX,
    WIDGET_NODE_NAME_MAX,
    WIDGET_SEGMENTS_MAX,
    WIDGET_SEGMENTS_MIN,
    WIDGET_SEVERITIES,
    WIDGET_STAT_LABEL_MAX,
    WIDGET_STAT_UNIT_MAX,
    WIDGET_STAT_VALUE_MAX,
    WIDGET_SUBTITLE_MAX,
    WIDGET_TEMPLATES,
    WIDGET_TREND_DOWN,
    WIDGET_TREND_FLAT,
    WIDGET_TREND_UP,
    WIDGET_UNIT_MAX,
)
from custom_components.pushward.content_mapper import _COLOR_HEX_RE, _COLOR_NAMED
from custom_components.pushward.e2e import BODY_MAX, ENVELOPE_MAX_LEN, SUBTITLE_MAX, TITLE_MAX

# --- Public caps that const.py does not (yet) name --------------------------------
# Real server limits the integration honours but has no named constant for; defined
# once here so the contract validator can't drift. Do NOT alias these onto unrelated
# const.py symbols that merely share a value (that would couple distinct fields).
ICON_MAX = 128
TIMELINE_DECIMALS_MIN = 0
TIMELINE_DECIMALS_MAX = 10
# Promoted to const.py (single source of truth); aliased here for the assertions
# below, which read as the server-contract names.
TIMELINE_VALUE_KEY_MAX = TIMELINE_SERIES_LABEL_MAX
MAX_TIMELINE_SERIES = TIMELINE_MAX_SERIES
# Countdowns may be scheduled up to ~5 years out; the extra 30 h is slack for leap
# days / timezone offsets so a legitimately-far countdown isn't wrongly rejected.
# "Historical" timestamps (fired_at / history points) may drift at most a few
# minutes into the future to tolerate clock skew.
MAX_FUTURE_OFFSET = 5 * 365 * 24 * 3600 + 30 * 3600
MAX_CLOCK_SKEW = 5 * 60
# The server's charset for compact_trailing_icon, restated rather than imported
# so a wrong pattern in const.py cannot pass its own check.
_ICON_NAME_CHARS = re.compile(r"[A-Za-z0-9._:-]+")

# Restated rather than imported from const.py: this module deliberately re-states
# the public REST contract from the outside, not the integration's own view of it.
# The caps these two gates enforce are imported above, so a limit still has exactly
# one definition; only the template allowlists are written out again.
LIVE_PROGRESS_TEMPLATES = ("generic", "steps")
IMAGE_TEMPLATES = ("generic", "steps", "media")
# The media-only content fields; the server 422s them on every other template.
MEDIA_FIELDS = (
    "media_title",
    "playback_state",
    "position_seconds",
    "duration_seconds",
    "position_at",
    "volume",
    "favorite",
    "controls",
)
# The approval-only content fields; the server 422s them on every other template.
# `answer` (who tapped what, when) is server-owned and a violation even on
# approval itself, so it rides the leak tuple AND gets a key-presence check there.
APPROVAL_FIELDS = ("options", "source", "details", "on_expire", "answer")
# The countdown clock fields; the server 422s them on every other template.
# paused_at / paused_seconds are server-owned and never sent, so they are refused
# on countdown too. COUNTDOWN_DOWN_ONLY_FIELDS comes from const.py like the caps.
CLOCK_FIELDS = ("direction", "show_ruler", "goal", "paused")
CLOCK_SERVER_OWNED = ("paused_at", "paused_seconds")
# Restated rather than imported, like the template allowlists above: the same
# leading-alphanumeric / [a-zA-Z0-9_-] / 64-char rule as an activity slug.
# \Z, not $: Python's $ also matches before a trailing newline; the server's does not.
_APPROVAL_OPTION_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
# The checklist-only content fields. `tick_url` is server-owned, so it is a
# violation even on checklist itself.
CHECKLIST_FIELDS = ("items", "tick_url")
# auto_end is checklist's switch, shared with queue. false counts as sent.
AUTO_END_TEMPLATES = ("checklist", "queue")
# Restated like the approval option id: 1-16 of [A-Za-z0-9_-], no leading rule.
_CHECKLIST_ITEM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,16}\Z")
# The code-only and queue-only content fields; the server 422s them elsewhere.
# sensitive false counts as absent there, as on the server.
CODE_FIELDS = ("code", "qr", "sensitive")
QUEUE_FIELDS = ("rows", "row_progress", "order")
# What the server writes on these templates for older app builds; a client never sends it.
CODE_SERVER_FILLED = ("state", "progress", "start_date", "live_progress")
QUEUE_SERVER_FILLED = ("state", "progress", "live_progress")
# Restated rather than imported, like the patterns above: what the server
# counts as a line break inside a code.
_CODE_LINE_BREAKS = "\n\r\v\f\x85\u2028\u2029"

# Padded standard-alphabet base64 - the only form Swift's Data(base64Encoded:) reads.
_THUMBHASH_B64_RE = re.compile(r"[A-Za-z0-9+/]+={0,2}")

# Written out here rather than imported so the contract still says what it says even
# if const.py loosens: a URL carrying whitespace or a control byte, or a host outside
# dot-separated letters/digits/hyphens, is refused by the server whatever urlparse
# makes of it.
_URL_FORBIDDEN_RE = re.compile(r"[\x00-\x20\x7f]")
_URL_HOST_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_URL_HOST_RE = re.compile(rf"^{_URL_HOST_LABEL}(?:\.{_URL_HOST_LABEL})*\.?$")

_HTTP_SCHEMES = ("http", "https")
_TRENDS = ("", WIDGET_TREND_UP, WIDGET_TREND_DOWN, WIDGET_TREND_FLAT)
# Widget looks and stat_list row densities, restated like the template allowlists
# above. Every template takes every style; density is stat_list only. The server
# also maps the looks' pre-rename names silently, but they are undocumented, so
# the contract refuses them.
_WIDGET_STYLES = ("standard", "bold", "classic")
_WIDGET_DENSITIES = ("auto", "compact", "comfortable")
_WIDGET_SIZES = ("small", "medium", "large", "lock_screen")


class PushWardContractError(AssertionError):
    """Raised when a content payload violates the public PushWard API contract."""


def _fail(where: str, msg: str) -> NoReturn:
    prefix = f"[{where}] " if where else ""
    raise PushWardContractError(f"{prefix}{msg}")


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_finite_number(v: object) -> bool:
    return _is_number(v) and math.isfinite(float(v))


def _is_int(v: object) -> bool:
    # bool is an int subclass, but the server types these fields as integers and
    # rejects a JSON boolean — so a bool is not a valid int here.
    return isinstance(v, int) and not isinstance(v, bool)


def _check_color(value: object, field: str, where: str) -> None:
    if value in (None, ""):
        return
    if not isinstance(value, str):
        _fail(where, f"{field} colour must be a string, got {type(value).__name__}")
    stripped = value.strip()
    if _COLOR_HEX_RE.match(stripped) or stripped.lower() in _COLOR_NAMED:
        return
    _fail(where, f"{field} colour {value!r} is not a named colour or #RRGGBB/#RRGGBBAA hex")


def _check_len(value: object, limit: int, field: str, where: str) -> None:
    if value in (None, ""):
        return
    if not isinstance(value, str):
        _fail(where, f"{field} must be a string, got {type(value).__name__}")
    if len(value) > limit:
        _fail(where, f"{field} must be at most {limit} chars, got {len(value)}")


def _check_tap_action(action: object, field: str, where: str) -> None:
    if action is None:
        return
    if not isinstance(action, dict):
        _fail(where, f"{field} must be an object, got {type(action).__name__}")
    # A null field is a merge-patch delete: the server validates the action without it.
    action = {k: v for k, v in action.items() if v is not None}
    url = action.get("url", "")
    if not url:
        _fail(where, f"{field}.url is required when {field} is present")
    _check_len(url, MAX_URL_LEN, f"{field}.url", where)
    _check_len(action.get("title", ""), MAX_TAP_ACTION_TITLE_LEN, f"{field}.title", where)
    _check_len(action.get("icon", ""), MAX_TAP_ACTION_ICON_LEN, f"{field}.icon", where)
    # method/headers/body are HTTP-only — they may only accompany an http(s) URL.
    if any(k in action for k in ("method", "headers", "body")):
        scheme = urlparse(str(url)).scheme.lower()
        if scheme not in _HTTP_SCHEMES:
            _fail(where, f"{field} sets method/headers/body but url scheme {scheme!r} is not http(s)")


def assert_valid_activity_content(content: dict, *, where: str = "activity") -> None:
    """Assert ``content`` satisfies the public Live-Activity content contract.

    Raises ``PushWardContractError`` describing the first violation. Mirrors the
    template-specific required fields, length caps, colour rules and tap-action
    rules the server enforces — so a passing assertion means the payload would be
    accepted by ``POST/PATCH /activities``.
    """
    if not isinstance(content, dict):
        _fail(where, f"content must be a dict, got {type(content).__name__}")

    template = content.get("template")
    if template not in SERVICE_TEMPLATES:
        _fail(where, f"template {template!r} is not one of {SERVICE_TEMPLATES}")

    progress = content.get("progress", 0.0)
    if not _is_finite_number(progress) or not (0.0 <= float(progress) <= 1.0):
        _fail(where, f"progress must be a finite number in [0.0, 1.0], got {progress!r}")

    rt = content.get("remaining_time")
    if rt is not None and (not _is_int(rt) or rt < 0):
        _fail(where, f"remaining_time must be a non-negative int, got {rt!r}")

    _check_len(content.get("state"), MAX_TEXT_LEN, "state", where)
    _check_len(content.get("subtitle"), MAX_TEXT_LEN, "subtitle", where)
    _check_len(content.get("compact_label"), MAX_COMPACT_LABEL_LEN, "compact_label", where)
    _check_len(content.get("compact_trailing_label"), MAX_COMPACT_TRAILING_LABEL_LEN, "compact_trailing_label", where)
    _check_len(content.get("compact_trailing_icon"), MAX_COMPACT_TRAILING_ICON_LEN, "compact_trailing_icon", where)
    trailing_icon = content.get("compact_trailing_icon")
    if trailing_icon and not _ICON_NAME_CHARS.fullmatch(trailing_icon):
        _fail(where, f"compact_trailing_icon may use only [A-Za-z0-9._:-], got {trailing_icon!r}")
    _check_len(content.get("completion_message"), MAX_LONG_TEXT_LEN, "completion_message", where)
    _check_len(content.get("icon"), ICON_MAX, "icon", where)

    for field in ("accent_color", "background_color", "text_color"):
        _check_color(content.get(field), field, where)

    for field in ("tap_action", "url_action", "secondary_url_action"):
        _check_tap_action(content.get(field), field, where)

    # Mirrors the server's Content.Validate() allowlist. Checked before the
    # per-template dispatch, since the per-template asserts only run for the two
    # templates that accept it -- a mapper leaking live_progress onto alert or
    # countdown would otherwise pass here and 422 in production.
    if content.get("live_progress") and template not in LIVE_PROGRESS_TEMPLATES:
        _fail(where, f"live_progress is only supported by {sorted(LIVE_PROGRESS_TEMPLATES)}, got {template!r}")

    # Same shape of rule for the image trio, and checked here for the same reason:
    # the per-template asserts below only run for the two templates that accept it,
    # so a mapper leaking image_url onto alert would pass and then 422 in production.
    _assert_image(content, where, template)
    # And again for the media fields: media_title on a generic card is a 422, not a no-op.
    _assert_media(content, where, template)
    # And the approval fields, for the same reason.
    _assert_approval(content, where, template)
    # And the checklist fields, and the code and queue ones.
    _assert_checklist(content, where, template)
    _assert_code(content, where, template)
    _assert_queue(content, where, template)
    if content.get("auto_end") is not None:
        if template not in AUTO_END_TEMPLATES:
            _fail(where, f"auto_end is only supported by {list(AUTO_END_TEMPLATES)}, got {template!r}")
        if not isinstance(content["auto_end"], bool):
            _fail(where, f"auto_end must be a bool, got {content['auto_end']!r}")
    # And the countdown clock fields.
    if template != "countdown" and (present := [f for f in CLOCK_FIELDS if f in content]):
        _fail(where, f"{present} are only supported by the 'countdown' template, got {template!r}")
    for field in CLOCK_SERVER_OWNED:
        if field in content:
            _fail(where, f"{field} is server-owned and must not be sent")

    if template == "generic":
        _assert_generic(content, where)
    elif template == "countdown":
        _assert_countdown(content, where)
    elif template == "steps":
        _assert_steps(content, where)
    elif template == "alert":
        _assert_alert(content, where)
    elif template == "gauge":
        _assert_gauge(content, where)
    elif template == "timeline":
        _assert_timeline(content, where)
    elif template == "board":
        _assert_board(content, where)
    elif template == "log":
        _assert_log(content, where)


def _assert_image(content: dict, where: str, template: str) -> None:
    """The optional image trio: generic/steps only, https URL, enum shape, base64 hash.

    The server rejects these fields outright on a template with no image slot rather
    than dropping them, so presence alone is a contract violation elsewhere.
    """
    url = content.get("image_url")
    shape = content.get("image_shape")
    thumbhash = content.get("image_thumbhash")
    if all(value in (None, "") for value in (url, shape, thumbhash)):
        return
    if template not in IMAGE_TEMPLATES:
        _fail(where, f"image fields are only supported by {sorted(IMAGE_TEMPLATES)}, got {template!r}")

    if url not in (None, ""):
        _check_len(url, IMAGE_URL_MAX, "image_url", where)
        if _URL_FORBIDDEN_RE.search(str(url)):
            _fail(where, f"image_url must not contain whitespace or control characters, got {url!r}")
        try:
            parsed = urlparse(str(url))
        except ValueError:
            # urlparse raises on a bracketed non-IP host ("https://[camera]/a.jpg").
            # The contract has to fail on it, not error out of the assertion.
            _fail(where, f"image_url could not be parsed as a URL, got {url!r}")
        if parsed.scheme != "https" or not parsed.netloc:
            _fail(where, f"image_url must be an https URL with a host, got {url!r}")
        # The device fetches this and never re-validates it, so credentials in the
        # URL would ride along to every phone the activity is shared with. Checked on
        # the netloc: an empty userinfo ("https://@host/") leaves username == "".
        if "@" in parsed.netloc:
            _fail(where, f"image_url must not contain userinfo, got {url!r}")
        try:
            _ = parsed.port
        except ValueError:
            _fail(where, f"image_url must have a numeric port, got {url!r}")
        if not parsed.netloc.startswith("[") and not _URL_HOST_RE.match(parsed.hostname or ""):
            _fail(where, f"image_url host contains characters the server rejects, got {url!r}")

    if shape not in (None, "") and shape not in IMAGE_SHAPES:
        _fail(where, f"image_shape must be one of {list(IMAGE_SHAPES)}, got {shape!r}")

    if thumbhash in (None, ""):
        return
    _check_len(thumbhash, IMAGE_THUMBHASH_MAX, "image_thumbhash", where)
    if len(thumbhash) % 4 or not _THUMBHASH_B64_RE.fullmatch(str(thumbhash)):
        _fail(where, f"image_thumbhash must be padded standard-alphabet base64, got {thumbhash!r}")
    try:
        base64.b64decode(thumbhash, validate=True)
    except (binascii.Error, ValueError):
        _fail(where, f"image_thumbhash must be padded standard-alphabet base64, got {thumbhash!r}")


def _check_media_control(action: object, field: str, where: str) -> None:
    """One media control slot: a tap action that, on http(s), is a silent webhook.

    The server runs the shared tap-action rules and then rejects foreground on an
    http(s) control (it would open Safari on top of the player on every skip);
    custom schemes open that app and foreground is left alone there.
    """
    if action is None:
        return
    _check_tap_action(action, field, where)
    scheme = urlparse(str(action.get("url", ""))).scheme.lower()
    if scheme in _HTTP_SCHEMES and action.get("foreground") is True:
        _fail(where, f"{field}: media controls are always silent webhooks; foreground is not allowed")


def _assert_media(content: dict, where: str, template: str) -> None:
    """The media template's fields: media only, bounded, and controls as silent webhooks."""
    # "" counts as absent, as it does for the image trio (a cleared field is not a leak).
    present = [f for f in MEDIA_FIELDS if content.get(f) not in (None, "")]
    if template != "media":
        if present:
            _fail(where, f"{present} are only supported by the 'media' template, got {template!r}")
        return

    _check_len(content.get("media_title"), MEDIA_TITLE_MAX, "media_title", where)
    state = content.get("playback_state")
    if state not in (None, "") and state not in PLAYBACK_STATES:
        _fail(where, f"playback_state must be one of {list(PLAYBACK_STATES)}, got {state!r}")
    position = content.get("position_seconds")
    if position is not None and (not _is_finite_number(position) or not (0 <= float(position) <= MEDIA_DURATION_MAX)):
        _fail(where, f"position_seconds must be a finite number in [0, {MEDIA_DURATION_MAX}], got {position!r}")
    duration = content.get("duration_seconds")
    if duration is not None and (not _is_finite_number(duration) or not (0 < float(duration) <= MEDIA_DURATION_MAX)):
        _fail(where, f"duration_seconds must be a finite number in (0, {MEDIA_DURATION_MAX}], got {duration!r}")
    position_at = content.get("position_at")
    if position_at is not None:
        # A bare anchor says nothing: the server only ever stamps or clears it in
        # response to a position_seconds, so a frame carrying position_at alone
        # means the mapper broke its pairing rule.
        if content.get("position_seconds") is None:
            _fail(where, "position_at without position_seconds anchors nothing")
        if not _is_int(position_at) or position_at <= 0:
            _fail(where, f"position_at must be a positive unix timestamp, got {position_at!r}")
        if position_at > _now() + MAX_CLOCK_SKEW:
            _fail(where, f"position_at must not be in the future, got {position_at}")
        # A playhead sampled half a day ago says nothing about where the track is
        # now, and the server refuses to store one.
        if position_at < _now() - MEDIA_POSITION_MAX_AGE:
            _fail(where, f"position_at must be within the last {MEDIA_POSITION_MAX_AGE} seconds, got {position_at}")
    volume = content.get("volume")
    if volume is not None and (not _is_finite_number(volume) or not (0.0 <= float(volume) <= 1.0)):
        _fail(where, f"volume must be a finite number in [0.0, 1.0], got {volume!r}")
    favorite = content.get("favorite")
    if favorite is not None and not isinstance(favorite, bool):
        _fail(where, f"favorite must be a bool, got {favorite!r}")

    controls = content.get("controls")
    if controls is None:
        return
    if not isinstance(controls, dict):
        _fail(where, f"controls must be an object, got {type(controls).__name__}")
    unknown = sorted(set(controls) - set(MEDIA_CONTROL_SLOTS) - {"extra"})
    if unknown:
        _fail(where, f"controls has unknown slot(s) {unknown}")
    for slot in MEDIA_CONTROL_SLOTS:
        _check_media_control(controls.get(slot), f"controls.{slot}", where)
    extra = controls.get("extra")
    if extra is None:
        return
    if not isinstance(extra, list):
        _fail(where, f"controls.extra must be a list, got {type(extra).__name__}")
    if len(extra) > MEDIA_EXTRA_CONTROLS_MAX:
        _fail(where, f"controls.extra supports at most {MEDIA_EXTRA_CONTROLS_MAX} buttons, got {len(extra)}")
    for i, action in enumerate(extra):
        field = f"controls.extra[{i}]"
        if not isinstance(action, dict):
            _fail(where, f"{field} must be an object, got {type(action).__name__}")
        _check_media_control(action, field, where)
        if not action.get("icon"):
            _fail(where, f"{field}.icon is required")


def _check_approval_option(option: object, field: str, where: str) -> None:
    """One answer button: id+title, bounded, and any url routed like a media control."""
    if not isinstance(option, dict):
        _fail(where, f"{field} must be an object, got {type(option).__name__}")
    option_id = option.get("id")
    if not isinstance(option_id, str) or not _APPROVAL_OPTION_ID_RE.match(option_id):
        _fail(where, f"{field}.id must match {_APPROVAL_OPTION_ID_RE.pattern}, got {option_id!r}")
    title = option.get("title")
    if not title or not str(title).strip():
        _fail(where, f"{field}.title is required")
    _check_len(title, APPROVAL_OPTION_TITLE_MAX, f"{field}.title", where)
    style = option.get("style")
    if style not in (None, "") and style not in APPROVAL_OPTION_STYLES:
        _fail(where, f"{field}.style must be one of {list(APPROVAL_OPTION_STYLES)}, got {style!r}")
    _check_len(option.get("icon"), MAX_TAP_ACTION_ICON_LEN, f"{field}.icon", where)
    url = option.get("url")
    if url in (None, ""):
        # A url-less option is answered through a server-signed URL; the HTTP
        # routing keys would have nothing to route.
        for key in ("method", "headers", "body", "foreground"):
            # Truthiness, not presence: `foreground: false` or empty headers carry
            # nothing to route, and the server's checks are length-based.
            if option.get(key):
                _fail(where, f"{field}.{key} requires a url")
        return
    _check_len(url, MAX_URL_LEN, f"{field}.url", where)
    scheme = urlparse(str(url)).scheme.lower()
    if scheme in _HTTP_SCHEMES:
        if option.get("foreground") is True:
            _fail(where, f"{field}: an http(s) option is always a silent webhook; foreground is not allowed")
    elif any(option.get(k) for k in ("method", "headers", "body")):
        _fail(where, f"{field} sets method/headers/body but url scheme {scheme!r} is not http(s)")


def _assert_approval(content: dict, where: str, template: str) -> None:
    """The approval template's fields: approval only, bounded, answer server-owned."""
    # "" counts as absent, as it does for the image trio, and so do [] and {}:
    # the server's presence checks are length-based, a cleared field is not a leak.
    present = [f for f in APPROVAL_FIELDS if content.get(f) not in (None, "", [], {})]
    if template != "approval":
        if present:
            _fail(where, f"{present} are only supported by the 'approval' template, got {template!r}")
        return

    if "answer" in content:
        _fail(where, "approval must not send answer (server-owned field)")
    # The card renders its own answer buttons and no button row or alarm; the
    # server rejects these outright on this template rather than ignoring them.
    for field in ("url_action", "secondary_url_action", "alarm", "snooze_seconds"):
        if content.get(field) is not None:
            _fail(where, f"{field} is not supported by the 'approval' template")

    options = content.get("options")
    if options is not None:
        if not isinstance(options, list):
            _fail(where, f"options must be a list, got {type(options).__name__}")
        if not (APPROVAL_OPTIONS_MIN <= len(options) <= APPROVAL_OPTIONS_MAX):
            _fail(
                where,
                f"approval requires {APPROVAL_OPTIONS_MIN}-{APPROVAL_OPTIONS_MAX} options, got {len(options)}",
            )
        for i, option in enumerate(options):
            _check_approval_option(option, f"options[{i}]", where)
        ids = [option.get("id") for option in options]
        if len(set(ids)) != len(ids):
            _fail(where, f"option ids must be unique, got {ids}")
        # Three or more buttons render icon-only, so each needs an icon then.
        if len(options) >= 3 and not all(option.get("icon") for option in options):
            _fail(where, "every option needs an icon when there are three or more options")

    _check_len(content.get("source"), APPROVAL_SOURCE_MAX, "source", where)

    details = content.get("details")
    if details is not None:
        if not isinstance(details, list):
            _fail(where, f"details must be a list, got {type(details).__name__}")
        # [] is accepted: details replace wholesale, so an empty list is the
        # clearing form, not a violation.
        if len(details) > APPROVAL_DETAILS_MAX:
            _fail(where, f"details supports at most {APPROVAL_DETAILS_MAX} rows, got {len(details)}")
        for i, row in enumerate(details):
            if not isinstance(row, dict):
                _fail(where, f"details[{i}] must be an object, got {type(row).__name__}")
            # label and value are the same shape: a required, capped string.
            for key, cap in (("label", APPROVAL_DETAIL_LABEL_MAX), ("value", APPROVAL_DETAIL_VALUE_MAX)):
                text = row.get(key)
                if not text or not str(text).strip():
                    _fail(where, f"details[{i}].{key} is required")
                _check_len(text, cap, f"details[{i}].{key}", where)

    end_date = content.get("end_date")
    if end_date is not None:
        if not _is_int(end_date) or end_date <= 0:
            _fail(where, f"approval end_date must be a positive timestamp, got {end_date!r}")
        if end_date > _now() + MAX_FUTURE_OFFSET:
            _fail(where, f"approval end_date must be within 5 years of now, got {end_date}")

    on_expire = content.get("on_expire")
    if on_expire not in (None, ""):
        if on_expire != "none" and (not isinstance(on_expire, str) or not _APPROVAL_OPTION_ID_RE.match(on_expire)):
            _fail(where, f'on_expire must be an option id or "none", got {on_expire!r}')
        # The server checks the end_date pairing on the MERGED content, and even
        # a new round may inherit the stored deadline - that check is the
        # server's alone. Options replace wholesale, so sent equals merged and
        # membership is the one locally checkable rule ("none" skips it).
        if on_expire != "none" and options and on_expire not in [option.get("id") for option in options]:
            _fail(where, f"on_expire {on_expire!r} must name one of the sent options")


def _assert_checklist(content: dict, where: str, template: str) -> None:
    """The checklist template's items: checklist only, 1-8 rows, ids unique, tick_url server-owned."""
    present = [f for f in CHECKLIST_FIELDS if content.get(f) not in (None, "", [])]
    if template != "checklist":
        if present:
            _fail(where, f"{present} are only supported by the 'checklist' template, got {template!r}")
        return

    if "tick_url" in content:
        _fail(where, "checklist must not send tick_url (server-owned field)")
    # Board tiles and log lines are refused on a checklist, not ignored.
    for field in ("tiles", "lines"):
        if content.get(field) not in (None, []):
            _fail(where, f"{field} is not supported by the 'checklist' template")
    # Every item is a tap target, so the button slots, their legacy url strings and
    # the alarm are refused too ("" counts as an absent url string, as on the server).
    for field in ("url", "secondary_url"):
        if content.get(field) not in (None, ""):
            _fail(where, f"{field} is not supported by the 'checklist' template")
    for field in ("url_action", "secondary_url_action", "alarm"):
        if content.get(field) is not None:
            _fail(where, f"{field} is not supported by the 'checklist' template")

    items = content.get("items")
    if items is None:
        return
    if not isinstance(items, list):
        _fail(where, f"items must be a list, got {type(items).__name__}")
    if not (CHECKLIST_ITEMS_MIN <= len(items) <= CHECKLIST_ITEMS_MAX):
        _fail(where, f"checklist requires {CHECKLIST_ITEMS_MIN}-{CHECKLIST_ITEMS_MAX} items, got {len(items)}")
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            _fail(where, f"items[{i}] must be an object, got {type(item).__name__}")
        item_id = item.get("id")
        if not isinstance(item_id, str) or not _CHECKLIST_ITEM_ID_RE.match(item_id):
            _fail(where, f"items[{i}].id must match {_CHECKLIST_ITEM_ID_RE.pattern}, got {item_id!r}")
        label = item.get("label")
        if not isinstance(label, str) or not label:
            _fail(where, f"items[{i}].label is required")
        _check_len(label, CHECKLIST_ITEM_LABEL_MAX, f"items[{i}].label", where)
        if "checked" in item and not isinstance(item["checked"], bool):
            _fail(where, f"items[{i}].checked must be a bool, got {item['checked']!r}")
    ids = [item.get("id") for item in items]
    if len(set(ids)) != len(ids):
        _fail(where, f"item ids must be unique, got {ids}")


def _assert_code(content: dict, where: str, template: str) -> None:
    """The code template: code only, one line of 1-16 characters, qr in bytes, no buttons, nothing server-filled."""
    present = [f for f in CODE_FIELDS if content.get(f) not in (None, "", False)]
    if template != "code":
        if present:
            _fail(where, f"{present} are only supported by the 'code' template, got {template!r}")
        return

    # Presence, not value: the card has no buttons, and a null would only ask the
    # server to clear a key the template refuses anyway.
    for field in (*CODE_SERVER_FILLED, "url", "secondary_url", "url_action", "secondary_url_action", "alarm"):
        if field in content:
            _fail(where, f"code must not send {field}")
    for field in ("tiles", "lines"):
        if content.get(field) not in (None, []):
            _fail(where, f"{field} is not supported by the 'code' template")

    code = content.get("code")
    if not isinstance(code, str) or not code:
        _fail(where, f"code requires code as a non-empty string, got {code!r}")
    if len(code) > CODE_MAX:
        _fail(where, f"code must be at most {CODE_MAX} characters, got {len(code)}")
    if any(char in _CODE_LINE_BREAKS for char in code):
        _fail(where, f"code must be one line, got {code!r}")
    qr = content.get("qr")
    if qr is not None:
        if not isinstance(qr, str):
            _fail(where, f"qr must be a string, got {type(qr).__name__}")
        if len(qr.encode()) > CODE_QR_MAX_BYTES:
            _fail(where, f"qr must be at most {CODE_QR_MAX_BYTES} bytes, got {len(qr.encode())}")
    if "sensitive" in content and not isinstance(content["sensitive"], bool):
        _fail(where, f"sensitive must be a bool, got {content['sensitive']!r}")
    end_date = content.get("end_date")
    if end_date is not None:
        if not _is_int(end_date) or end_date <= 0:
            _fail(where, f"code end_date must be a positive timestamp, got {end_date!r}")
        if end_date > _now() + MAX_FUTURE_OFFSET:
            _fail(where, f"code end_date must be within 5 years of now, got {end_date}")


def _assert_queue(content: dict, where: str, template: str) -> None:
    """The queue template: queue only, 1-8 bounded rows, nothing server-filled."""
    present = [f for f in QUEUE_FIELDS if content.get(f) not in (None, "", [])]
    if template != "queue":
        if present:
            _fail(where, f"{present} are only supported by the 'queue' template, got {template!r}")
        return

    for field in QUEUE_SERVER_FILLED:
        if field in content:
            _fail(where, f"queue must not send {field} (server-filled)")
    for field in ("tiles", "lines"):
        if content.get(field) not in (None, []):
            _fail(where, f"{field} is not supported by the 'queue' template")
    if content.get("alarm") is not None:
        _fail(where, "alarm is not supported by the 'queue' template")
    row_progress = content.get("row_progress")
    if row_progress is not None and row_progress not in QUEUE_ROW_PROGRESS_STYLES:
        _fail(where, f"row_progress must be one of {list(QUEUE_ROW_PROGRESS_STYLES)}, got {row_progress!r}")
    order = content.get("order")
    if order is not None and order not in QUEUE_ORDERS:
        _fail(where, f"order must be one of {list(QUEUE_ORDERS)}, got {order!r}")

    rows = content.get("rows")
    if rows is None:
        return
    if not isinstance(rows, list):
        _fail(where, f"rows must be a list, got {type(rows).__name__}")
    if not (QUEUE_ROWS_MIN <= len(rows) <= QUEUE_ROWS_MAX):
        _fail(where, f"queue requires {QUEUE_ROWS_MIN}-{QUEUE_ROWS_MAX} rows, got {len(rows)}")
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            _fail(where, f"rows[{i}] must be an object, got {type(row).__name__}")
        label = row.get("label")
        if not isinstance(label, str) or not label:
            _fail(where, f"rows[{i}].label is required")
        _check_len(label, QUEUE_ROW_LABEL_MAX, f"rows[{i}].label", where)
        status = row.get("status")
        if status is not None and status not in QUEUE_ROW_STATUSES:
            _fail(where, f"rows[{i}].status must be one of {list(QUEUE_ROW_STATUSES)}, got {status!r}")
        progress = row.get("progress")
        if progress is not None and (not _is_finite_number(progress) or not (0.0 <= float(progress) <= 1.0)):
            _fail(where, f"rows[{i}].progress must be a finite number in [0.0, 1.0], got {progress!r}")
        value = row.get("value")
        if value is not None and not isinstance(value, str):
            _fail(where, f"rows[{i}].value must be a string, got {type(value).__name__}")
        _check_len(value, QUEUE_ROW_VALUE_MAX, f"rows[{i}].value", where)


def _assert_live_progress(content: dict, where: str, template: str) -> None:
    """live_progress is a generic/steps opt-in pairing with a future end_date.

    Generic fills the whole bar to 1.0 by end_date; steps fills the current step
    across start_date..end_date. Deliberately at least as strict as the server: it
    also requires end_date to be in the *future*, where the server accepts any
    positive timestamp within five years.
    """
    live_progress = content.get("live_progress")
    if live_progress is not None and not isinstance(live_progress, bool):
        _fail(where, f"live_progress must be a bool, got {live_progress!r}")
    end_date = content.get("end_date")
    if end_date is not None:
        if not _is_int(end_date) or end_date <= 0:
            _fail(where, f"{template} end_date must be a positive timestamp, got {end_date!r}")
        if end_date > _now() + MAX_FUTURE_OFFSET:
            _fail(where, f"{template} end_date must be within 5 years of now, got {end_date}")
    if live_progress and (not _is_int(end_date) or end_date <= _now()):
        _fail(where, f"live_progress requires a future end_date, got {end_date!r}")


def _assert_generic(content: dict, where: str) -> None:
    _assert_live_progress(content, where, "generic")


def _assert_countdown(content: dict, where: str) -> None:
    direction = content.get("direction")
    if direction is not None and direction not in COUNTDOWN_DIRECTIONS:
        _fail(where, f"direction must be one of {COUNTDOWN_DIRECTIONS}, got {direction!r}")
    for field in ("show_ruler", "paused"):
        if field in content and not isinstance(content[field], bool):
            _fail(where, f"{field} must be a boolean, got {content[field]!r}")
    # A null goal is the clear: the merge deletes the key before anything reads it,
    # so it passes in either direction.
    goal = content.get("goal")
    if goal is not None and not isinstance(goal, str) and (not _is_int(goal) or goal < 1):
        _fail(where, f"goal must be at least 1 second or a duration string, got {goal!r}")
    if direction == COUNTDOWN_DIRECTION_UP:
        _assert_count_up(content, where)
        return
    if goal is not None:
        _fail(where, "goal is only used when direction is 'up'")
    end_date = content.get("end_date")
    if not _is_int(end_date) or end_date <= 0:
        _fail(where, f"countdown requires a positive end_date, got {end_date!r}")
    if end_date > _now() + MAX_FUTURE_OFFSET:
        _fail(where, f"countdown end_date must be within 5 years of now, got {end_date}")
    start_date = content.get("start_date")
    if start_date is not None:
        if not _is_int(start_date) or start_date <= 0:
            _fail(where, f"countdown start_date must be a positive timestamp, got {start_date!r}")
        if start_date >= end_date:
            _fail(where, f"countdown start_date ({start_date}) must be before end_date ({end_date})")
    wt = content.get("warning_threshold")
    if wt is not None and (not _is_int(wt) or not (0 <= wt <= WARNING_THRESHOLD_MAX)):
        _fail(where, f"warning_threshold must be an int in [0, {WARNING_THRESHOLD_MAX}], got {wt!r}")
    snooze = content.get("snooze_seconds")
    if snooze is not None and (not _is_int(snooze) or not (SNOOZE_SECONDS_MIN <= snooze <= SNOOZE_SECONDS_MAX)):
        _fail(where, f"snooze_seconds must be an int in [{SNOOZE_SECONDS_MIN}, {SNOOZE_SECONDS_MAX}], got {snooze!r}")


def _assert_count_up(content: dict, where: str) -> None:
    """An up clock: no end at all, and a start that is not ahead of now.

    start_date may be left out (the server starts the clock at the write). An empty
    completion_message is no message, which is how the server reads it too.
    """
    for field in COUNTDOWN_DOWN_ONLY_FIELDS:
        if field in content and content[field] != "":
            _fail(where, f"{field} is not used when direction is 'up'")
    start_date = content.get("start_date")
    if start_date is not None:
        if not _is_int(start_date) or start_date <= 0:
            _fail(where, f"countdown start_date must be a positive timestamp, got {start_date!r}")
        if start_date > _now() + MAX_CLOCK_SKEW:
            _fail(where, f"an up countdown's start_date must not be in the future, got {start_date}")


def _assert_steps(content: dict, where: str) -> None:
    total = content.get("total_steps")
    current = content.get("current_step")
    if not _is_int(total) or total < 1:
        _fail(where, f"steps requires total_steps >= 1, got {total!r}")
    if total > TOTAL_STEPS_MAX:
        _fail(where, f"steps total_steps must be <= {TOTAL_STEPS_MAX}, got {total}")
    if not _is_int(current) or current < 0:
        _fail(where, f"steps requires current_step >= 0, got {current!r}")
    if current > total:
        _fail(where, f"current_step ({current}) cannot exceed total_steps ({total})")
    rows = content.get("step_rows")
    if rows:
        if len(rows) != total:
            _fail(where, f"step_rows length ({len(rows)}) must equal total_steps ({total})")
        for i, r in enumerate(rows):
            if not _is_int(r) or not (STEP_ROW_MIN <= r <= STEP_ROW_MAX):
                _fail(where, f"step_rows[{i}] must be an int in [{STEP_ROW_MIN}, {STEP_ROW_MAX}], got {r!r}")
    labels = content.get("step_labels")
    if labels:
        if len(labels) != total:
            _fail(where, f"step_labels length ({len(labels)}) must equal total_steps ({total})")
        for i, label in enumerate(labels):
            _check_len(label, STEP_LABEL_MAX, f"step_labels[{i}]", where)
    weights = content.get("step_weights")
    if weights:
        if len(weights) != total:
            _fail(where, f"step_weights length ({len(weights)}) must equal total_steps ({total})")
        for i, w in enumerate(weights):
            if isinstance(w, bool) or not isinstance(w, (int, float)):
                _fail(where, f"step_weights[{i}] must be a number, got {w!r}")
            if not math.isfinite(w) or w <= 0:
                _fail(where, f"step_weights[{i}] must be a positive finite number, got {w!r}")
    colors = content.get("step_colors")
    if colors:
        if len(colors) != total:
            _fail(where, f"step_colors length ({len(colors)}) must equal total_steps ({total})")
        for i, col in enumerate(colors):
            # "" is legal here: the server reads it as "fall back to accent_color".
            _check_color(col, f"step_colors[{i}]", where)
    _assert_live_progress(content, where, "steps")
    # The animated window must be a real forward range, else iOS renders nothing.
    start_date = content.get("start_date")
    if content.get("live_progress"):
        if not _is_int(start_date) or start_date <= 0:
            _fail(where, f"steps live_progress requires a positive start_date, got {start_date!r}")
        if start_date >= content["end_date"]:
            _fail(where, f"steps start_date ({start_date}) must precede end_date ({content['end_date']})")


def _assert_alert(content: dict, where: str) -> None:
    severity = content.get("severity")
    if severity not in SEVERITIES:
        _fail(where, f"alert severity must be one of {SEVERITIES}, got {severity!r}")
    _check_len(content.get("severity_label"), MAX_SEVERITY_LABEL_LEN, "severity_label", where)
    fired_at = content.get("fired_at")
    if fired_at is not None:
        if not _is_int(fired_at) or fired_at <= 0:
            _fail(where, f"fired_at must be a positive timestamp, got {fired_at!r}")
        if fired_at > _now() + MAX_CLOCK_SKEW:
            _fail(where, f"fired_at must not be in the future, got {fired_at}")


def _assert_gauge(content: dict, where: str) -> None:
    value = content.get("value")
    min_v = content.get("min_value")
    max_v = content.get("max_value")
    for name, v in (("value", value), ("min_value", min_v), ("max_value", max_v)):
        if v is None:
            _fail(where, f"gauge requires {name}")
        if not _is_finite_number(v):
            _fail(where, f"gauge {name} must be a finite number, got {v!r}")
    if float(min_v) >= float(max_v):
        _fail(where, f"gauge min_value ({min_v}) must be less than max_value ({max_v})")
    if not (float(min_v) <= float(value) <= float(max_v)):
        _fail(where, f"gauge value ({value}) must be within [{min_v}, {max_v}]")
    _check_len(content.get("unit"), ACTIVITY_UNIT_MAX, "unit", where)
    # Out-of-range thresholds are accepted and not drawn, so only the shape is checked.
    _check_thresholds(content, GAUGE_THRESHOLDS_MAX, "gauge", where)


def _check_thresholds(content: dict, cap: int, template: str, where: str) -> None:
    thresholds = content.get("thresholds") or []
    if len(thresholds) > cap:
        _fail(where, f"{template} supports at most {cap} thresholds, got {len(thresholds)}")
    for i, t in enumerate(thresholds):
        if not isinstance(t, dict):
            _fail(where, f"thresholds[{i}] must be an object, got {type(t).__name__}")
        if not _is_finite_number(t.get("value")):
            _fail(where, f"thresholds[{i}].value must be a finite number")
        _check_color(t.get("color"), f"thresholds[{i}].color", where)
        _check_len(t.get("label"), THRESHOLD_LABEL_MAX, f"thresholds[{i}].label", where)


def _assert_timeline(content: dict, where: str) -> None:
    value = content.get("value")
    if value is None:
        _fail(where, "timeline requires value as a non-empty labelled map")
    if _is_number(value):
        _fail(where, "timeline value must be a labelled map (e.g. {'CPU': 72.5}), not a number")
    if not isinstance(value, dict) or not value:
        _fail(where, f"timeline value must be a non-empty map, got {value!r}")
    if len(value) > MAX_TIMELINE_SERIES:
        _fail(where, f"timeline value supports at most {MAX_TIMELINE_SERIES} series, got {len(value)}")
    for key, v in value.items():
        if key == "":
            _fail(where, "timeline value key must not be empty")
        _check_len(key, TIMELINE_VALUE_KEY_MAX, f"value key {key!r}", where)
        if not _is_finite_number(v):
            _fail(where, f"timeline values[{key!r}] must be a finite number, got {v!r}")

    primary = content.get("primary_series")
    if primary is not None:
        if not isinstance(primary, str):
            _fail(where, f"timeline primary_series must be a string, got {type(primary).__name__}")
        _check_len(primary, TIMELINE_VALUE_KEY_MAX, "primary_series", where)

    scale = content.get("scale")
    if scale not in (None, "") and scale not in SCALES:
        _fail(where, f"timeline scale must be one of {SCALES}, got {scale!r}")
    decimals = content.get("decimals")
    if decimals is not None and (
        not _is_int(decimals) or not (TIMELINE_DECIMALS_MIN <= decimals <= TIMELINE_DECIMALS_MAX)
    ):
        # decimals is a display-precision count: the server types it as an integer
        # 0..10, so a float (or bool) is rejected at decode/validation time.
        _fail(where, f"timeline decimals must be an int in [0, 10], got {decimals!r}")
    _check_len(content.get("unit"), ACTIVITY_UNIT_MAX, "unit", where)

    _check_thresholds(content, THRESHOLDS_MAX, "timeline", where)

    units = content.get("units") or {}
    if len(units) > MAX_TIMELINE_SERIES:
        _fail(where, f"timeline units supports at most {MAX_TIMELINE_SERIES} entries, got {len(units)}")
    for key, u in units.items():
        # `value` is guaranteed a non-empty dict by the checks above.
        if key not in value:
            _fail(where, f"units key {key!r} must match a values key")
        _check_len(u, ACTIVITY_UNIT_MAX, f"units[{key!r}]", where)

    history = content.get("history") or {}
    max_future = _now() + MAX_CLOCK_SKEW
    for key, points in history.items():
        for i, p in enumerate(points):
            if not isinstance(p, dict):
                _fail(where, f"history[{key!r}][{i}] must be an object, got {type(p).__name__}")
            ts = p.get("timestamp")
            if not _is_int(ts) or ts <= 0:
                _fail(where, f"history[{key!r}][{i}].timestamp must be a positive timestamp, got {ts!r}")
            if ts > max_future:
                _fail(where, f"history[{key!r}][{i}].timestamp must not be in the future, got {ts}")
            if not _is_finite_number(p.get("value")):
                _fail(where, f"history[{key!r}][{i}].value must be a finite number")


def _assert_board(content: dict, where: str) -> None:
    tiles = content.get("tiles")
    if not isinstance(tiles, list) or not tiles:
        _fail(where, f"board requires a non-empty tiles list, got {tiles!r}")
    if len(tiles) > BOARD_MAX_TILES:
        _fail(where, f"board supports at most {BOARD_MAX_TILES} tiles, got {len(tiles)}")
    for i, tile in enumerate(tiles):
        if not isinstance(tile, dict):
            _fail(where, f"tiles[{i}] must be an object, got {type(tile).__name__}")
        label = tile.get("label")
        if not label or not str(label).strip():
            _fail(where, f"tiles[{i}].label is required")
        _check_len(label, BOARD_TILE_LABEL_MAX, f"tiles[{i}].label", where)
        # value is a STRING field on the server (BoardTile.Value) — a JSON number/bool
        # would fail to decode, so the contract requires a non-empty string.
        value = tile.get("value")
        if not isinstance(value, str):
            _fail(where, f"tiles[{i}].value must be a string, got {type(value).__name__}")
        if not value:
            _fail(where, f"tiles[{i}].value is required")
        _check_len(value, BOARD_TILE_VALUE_MAX, f"tiles[{i}].value", where)
        _check_len(tile.get("unit"), BOARD_TILE_UNIT_MAX, f"tiles[{i}].unit", where)
        _check_len(tile.get("icon"), BOARD_TILE_ICON_MAX, f"tiles[{i}].icon", where)
        _check_color(tile.get("color"), f"tiles[{i}].color", where)
        trend = tile.get("trend")
        if trend not in (None, "") and trend not in BOARD_TRENDS:
            _fail(where, f"tiles[{i}].trend must be one of {BOARD_TRENDS}, got {trend!r}")
        _check_tap_action(tile.get("url_action"), f"tiles[{i}].url_action", where)


def _assert_log(content: dict, where: str) -> None:
    lines = content.get("lines")
    if not isinstance(lines, list) or not lines:
        _fail(where, f"log requires a non-empty lines list, got {lines!r}")
    if len(lines) > LOG_MAX_LINES:
        _fail(where, f"log supports at most {LOG_MAX_LINES} lines, got {len(lines)}")
    for i, line in enumerate(lines):
        if not isinstance(line, dict):
            _fail(where, f"lines[{i}] must be an object, got {type(line).__name__}")
        text = line.get("text")
        if not text or not str(text).strip():
            _fail(where, f"lines[{i}].text is required")
        _check_len(text, LOG_LINE_TEXT_MAX, f"lines[{i}].text", where)
        at = line.get("at")
        if at is not None and (not _is_int(at) or at <= 0):
            # at is a *int64 unix timestamp on the server — a non-int JSON fails decode.
            _fail(where, f"lines[{i}].at must be a positive timestamp, got {at!r}")
        level = line.get("level")
        if level not in (None, "") and level not in LOG_LEVELS:
            _fail(where, f"lines[{i}].level must be one of {LOG_LEVELS}, got {level!r}")
    # log_backlog is server-owned — the integration must never send it.
    if "log_backlog" in content:
        _fail(where, "log must not send log_backlog (server-owned field)")


def _check_widget_date(value: object, field: str, where: str) -> datetime:
    """Assert an RFC 3339 widget date inside the server's floor/horizon window."""
    if not isinstance(value, str) or not value:
        _fail(where, f"{field} must be an RFC 3339 timestamp string, got {value!r}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(where, f"{field} is not a parseable RFC 3339 timestamp: {value!r}")
    if parsed.tzinfo is None:
        _fail(where, f"{field} must carry a UTC offset, got {value!r}")
    ts = parsed.timestamp()
    if ts < WIDGET_DATE_FLOOR_TS:
        _fail(where, f"{field} predates the widget date floor (2000-01-01), got {value!r}")
    horizon = (datetime.now(parsed.tzinfo) + timedelta(days=WIDGET_DATE_HORIZON_DAYS + 1)).timestamp()
    if ts > horizon:
        _fail(where, f"{field} is beyond the widget date horizon, got {value!r}")
    return parsed


def _check_timer(timer: object, field: str, where: str) -> None:
    """Assert an optional self-updating timer slot: {date, style?}."""
    if timer is None:
        return
    if not isinstance(timer, dict):
        _fail(where, f"{field} must be an object, got {type(timer).__name__}")
    _check_widget_date(timer.get("date"), f"{field}.date", where)
    style = timer.get("style") or ""
    if style not in TIMER_STYLES and style != "":
        _fail(where, f"{field}.style must be one of {TIMER_STYLES}, got {style!r}")


def _check_node(node: object, field: str, where: str, *, require_name: bool) -> None:
    """Assert the presentation fields a battery device and a flow node share."""
    name = node.get("name") if isinstance(node, dict) else None
    if require_name and not str(name or "").strip():
        _fail(where, f"{field}.name must not be empty")
    _check_len(name, WIDGET_NODE_NAME_MAX, f"{field}.name", where)
    _check_len(node.get("icon"), WIDGET_NODE_ICON_MAX, f"{field}.icon", where)
    _check_color(node.get("color"), f"{field}.color", where)


def _check_percent(value: object, field: str, where: str) -> None:
    if not _is_finite_number(value):
        _fail(where, f"{field} must be a finite number, got {value!r}")
    if not (0 <= float(value) <= 100):
        _fail(where, f"{field} must be between 0 and 100, got {value!r}")


def _assert_widget_collections(content: dict, where: str) -> None:
    """Bound every widget array/nested-object field, for EVERY template.

    Mirrors the server's own validateCollections, which deliberately runs
    template-agnostically: PATCH merges arrays wholesale, so a half-built element
    stored under a template that ignores the field still breaks the iOS decode of
    the whole widget list later.
    """
    points = content.get("points")
    if points is not None:
        if not isinstance(points, list):
            _fail(where, f"points must be a list, got {type(points).__name__}")
        if points and not (WIDGET_MIN_TREND_POINTS <= len(points) <= WIDGET_MAX_TREND_POINTS):
            _fail(
                where,
                f"trend requires between {WIDGET_MIN_TREND_POINTS} and {WIDGET_MAX_TREND_POINTS} points, "
                f"got {len(points)}",
            )
        for i, point in enumerate(points):
            if not _is_finite_number(point):
                _fail(where, f"points[{i}] must be a finite number, got {point!r}")

    cells = content.get("cells")
    if cells is not None:
        if not isinstance(cells, list):
            _fail(where, f"cells must be a list, got {type(cells).__name__}")
        if cells and not (WIDGET_MIN_HEATMAP_CELLS <= len(cells) <= WIDGET_MAX_HEATMAP_CELLS):
            _fail(
                where,
                f"heatmap requires between {WIDGET_MIN_HEATMAP_CELLS} and {WIDGET_MAX_HEATMAP_CELLS} cells, "
                f"got {len(cells)}",
            )
        for i, cell in enumerate(cells):
            # null is a day without data; every other cell is a finite number.
            if cell is not None and not _is_finite_number(cell):
                _fail(where, f"cells[{i}] must be a finite number or null, got {cell!r}")

    devices = content.get("devices")
    if devices is not None:
        if not isinstance(devices, list):
            _fail(where, f"devices must be a list, got {type(devices).__name__}")
        if len(devices) > WIDGET_MAX_BATTERY_DEVICES:
            _fail(where, f"battery supports at most {WIDGET_MAX_BATTERY_DEVICES} devices, got {len(devices)}")
        for i, device in enumerate(devices):
            if not isinstance(device, dict):
                _fail(where, f"devices[{i}] must be an object, got {type(device).__name__}")
            _check_node(device, f"devices[{i}]", where, require_name=True)
            _check_percent(device.get("level"), f"devices[{i}].level", where)

    sort_keys = content.get("device_sort")
    if sort_keys is not None:
        if not isinstance(sort_keys, list):
            _fail(where, f"device_sort must be a list, got {type(sort_keys).__name__}")
        if len(sort_keys) > WIDGET_MAX_DEVICE_SORT_KEYS:
            _fail(where, f"device_sort supports at most {WIDGET_MAX_DEVICE_SORT_KEYS} keys, got {len(sort_keys)}")
        seen_sort_fields = set()
        for i, key in enumerate(sort_keys):
            if not isinstance(key, dict):
                _fail(where, f"device_sort[{i}] must be an object, got {type(key).__name__}")
            field = key.get("field")
            if field not in WIDGET_DEVICE_SORT_FIELDS:
                _fail(where, f"device_sort[{i}].field must be one of {WIDGET_DEVICE_SORT_FIELDS}, got {field!r}")
            # An absent direction is read as ascending, so "" is a legal value.
            direction = key.get("direction") or ""
            if direction not in WIDGET_DEVICE_SORT_DIRECTIONS:
                _fail(where, f"device_sort[{i}].direction must be one of asc/desc, got {direction!r}")
            if field in seen_sort_fields:
                _fail(where, f"device_sort[{i}].field duplicates an earlier key, got {field!r}")
            seen_sort_fields.add(field)

    periods = content.get("periods")
    if periods is not None:
        if not isinstance(periods, list):
            _fail(where, f"periods must be a list, got {type(periods).__name__}")
        if len(periods) > WIDGET_MAX_SCHEDULE_PERIODS:
            _fail(where, f"schedule supports at most {WIDGET_MAX_SCHEDULE_PERIODS} periods, got {len(periods)}")
        previous: datetime | None = None
        for i, period in enumerate(periods):
            if not isinstance(period, dict):
                _fail(where, f"periods[{i}] must be an object, got {type(period).__name__}")
            start = _check_widget_date(period.get("start"), f"periods[{i}].start", where)
            if previous is not None and start <= previous:
                _fail(where, f"periods[{i}].start must be after periods[{i - 1}].start")
            previous = start
            if not _is_finite_number(period.get("value")):
                _fail(where, f"periods[{i}].value must be a finite number, got {period.get('value')!r}")
            level = period.get("level") or ""
            if level and level not in SCHEDULE_LEVELS:
                _fail(where, f"periods[{i}].level must be one of {SCHEDULE_LEVELS}, got {level!r}")

    flow = content.get("flow")
    if flow is not None:
        if not isinstance(flow, dict):
            _fail(where, f"flow must be an object, got {type(flow).__name__}")
        inputs = flow.get("inputs") or []
        if len(inputs) > WIDGET_MAX_FLOW_INPUTS:
            _fail(where, f"flow supports at most {WIDGET_MAX_FLOW_INPUTS} inputs, got {len(inputs)}")
        slots = [(f"flow.inputs[{i}]", node) for i, node in enumerate(inputs)]
        slots += [(f"flow.{name}", flow[name]) for name in ("output", "storage", "exchange") if flow.get(name)]
        for field, node in slots:
            if not isinstance(node, dict):
                _fail(where, f"{field} must be an object, got {type(node).__name__}")
            if not _is_finite_number(node.get("rate")):
                _fail(where, f"{field}.rate is required and must be finite, got {node.get('rate')!r}")
            total = node.get("total")
            if total is not None:
                if not _is_finite_number(total):
                    _fail(where, f"{field}.total must be a finite number, got {total!r}")
                if float(total) < 0:
                    _fail(where, f"{field}.total must not be negative, got {total!r}")
            if node.get("level") is not None:
                _check_percent(node.get("level"), f"{field}.level", where)
            _check_node(node, field, where, require_name=False)

    _check_len(content.get("expired_text"), WIDGET_EXPIRED_TEXT_MAX, "expired_text", where)
    _check_timer(content.get("subtitle_timer"), "subtitle_timer", where)

    start_date, end_date = content.get("start_date"), content.get("end_date")
    parsed_start = _check_widget_date(start_date, "start_date", where) if start_date is not None else None
    parsed_end = _check_widget_date(end_date, "end_date", where) if end_date is not None else None
    if parsed_start is not None and parsed_end is not None and parsed_start >= parsed_end:
        _fail(where, f"start_date ({start_date}) must be before end_date ({end_date})")


def _check_one_of(value: object, allowed: tuple[str, ...], field: str, where: str) -> None:
    if not isinstance(value, str):
        _fail(where, f"{field} must be a string, got {type(value).__name__}")
    if value.lower() not in allowed:
        _fail(where, f'{field} must be one of {", ".join(allowed)}, got "{value.lower()}"')


def _check_widget_looks(content: dict, template: str, where: str) -> None:
    """style / style_by_size on any template, density / density_by_size on stat_list.

    null or "" (a map: null or {}) clears on PATCH and sets nothing on POST; case is
    folded. Anything else outside the allowlist is a 422 widget.content_invalid
    with the server's message.
    """
    for field, allowed in (("style", _WIDGET_STYLES), ("density", _WIDGET_DENSITIES)):
        value, by_size = content.get(field), content.get(f"{field}_by_size")
        if value not in (None, ""):
            _check_one_of(value, allowed, field, where)
        if by_size is not None:
            if not isinstance(by_size, dict):
                _fail(where, f"{field}_by_size must be an object, got {type(by_size).__name__}")
            seen: set[str] = set()
            for size, v in by_size.items():
                _check_one_of(size, _WIDGET_SIZES, f"{field}_by_size key", where)
                if size.lower() in seen:
                    _fail(where, f"{field}_by_size names {size.lower()} twice")
                seen.add(size.lower())
                _check_one_of(v, allowed, f"{field}_by_size.{size.lower()}", where)
        if field == "density" and template != "stat_list":
            if value not in (None, ""):
                _fail(where, f'density is only available for template "stat_list", not "{template}"')
            if by_size:
                _fail(where, f'density_by_size is only available for template "stat_list", not "{template}"')


def _check_widget_template_keys(content: dict, template: str, where: str) -> None:
    """checks (status) and segments (progress, gauge): refused on any other template.

    null clears either on PATCH. The server stores an empty checks array as absent,
    but this integration omits the key instead, so an empty list fails here.
    """
    checks = content.get("checks")
    if checks is not None:
        if template != "status":
            _fail(where, f'checks is only available for template "status", not "{template}"')
        if not isinstance(checks, list):
            _fail(where, f"checks must be a list, got {type(checks).__name__}")
        if not 1 <= len(checks) <= WIDGET_MAX_CHECKS:
            _fail(where, f"checks must have 1 to {WIDGET_MAX_CHECKS} entries, got {len(checks)}")
        for i, check in enumerate(checks):
            if not isinstance(check, dict):
                _fail(where, f"checks[{i}] must be an object, got {type(check).__name__}")
            unknown = set(check) - {"label", "severity"}
            if unknown:
                _fail(where, f"checks[{i}] has unknown fields {sorted(unknown)}")
            label = check.get("label")
            if not isinstance(label, str) or not label.strip():
                _fail(where, f"checks[{i}].label must not be empty")
            _check_len(label, WIDGET_CHECK_LABEL_MAX, f"checks[{i}].label", where)
            # Case-sensitive and required: the "" (none) of the widget severity does not count.
            if check.get("severity") not in [s for s in WIDGET_SEVERITIES if s]:
                _fail(where, f"checks[{i}].severity must be one of info, warning, critical, success")

    segments = content.get("segments")
    if segments is not None:
        if isinstance(segments, bool) or not isinstance(segments, int):
            _fail(where, f"segments must be an integer, got {segments!r}")
        if not WIDGET_SEGMENTS_MIN <= segments <= WIDGET_SEGMENTS_MAX:
            _fail(where, f"segments must be between {WIDGET_SEGMENTS_MIN} and {WIDGET_SEGMENTS_MAX}, got {segments}")
        if template not in ("progress", "gauge"):
            _fail(where, f'segments is only available for templates "progress" and "gauge", not "{template}"')


def assert_valid_widget_content(content: dict, template: str | None = None, *, where: str = "widget") -> None:
    """Assert ``content`` satisfies the public widget content contract.

    ``template`` may be passed explicitly (the mappers return content *without*
    the template — the API client injects it on create), or read from
    ``content['template']`` when present.
    """
    if not isinstance(content, dict):
        _fail(where, f"content must be a dict, got {type(content).__name__}")
    template = template or content.get("template")
    if template not in WIDGET_TEMPLATES:
        _fail(where, f"widget template {template!r} is not one of {WIDGET_TEMPLATES}")

    _check_len(content.get("icon"), ICON_MAX, "icon", where)
    _check_len(content.get("label"), WIDGET_LABEL_MAX, "label", where)
    _check_len(content.get("subtitle"), WIDGET_SUBTITLE_MAX, "subtitle", where)
    _check_len(content.get("unit"), WIDGET_UNIT_MAX, "unit", where)

    # `or ""` coerces both an absent key and an explicit null to the empty-string
    # sentinel — the server treats a null severity/trend as "no annotation".
    severity = content.get("severity") or ""
    if severity not in WIDGET_SEVERITIES:
        _fail(where, f"widget severity must be one of {WIDGET_SEVERITIES}, got {severity!r}")
    trend = content.get("trend") or ""
    if trend not in _TRENDS:
        _fail(where, f"widget trend must be one of up/down/flat, got {trend!r}")
    for field in ("accent_color", "background_color", "text_color"):
        _check_color(content.get(field), field, where)
    for field in ("tap_action", "url_action", "secondary_url_action"):
        _check_tap_action(content.get(field), field, where)
    _check_widget_looks(content, template, where)

    _assert_widget_collections(content, where)
    _check_widget_template_keys(content, template, where)

    if template == "progress":
        value = content.get("value")
        has_window = content.get("start_date") is not None and content.get("end_date") is not None
        if value is None and not has_window:
            _fail(where, "progress widget requires a value unless start_date and end_date are both set")
        if value is not None:
            if not _is_finite_number(value):
                _fail(where, f"progress widget requires a finite value, got {value!r}")
            if not (0.0 <= float(value) <= 1.0):
                _fail(where, f"progress widget value must be in [0.0, 1.0], got {value!r}")
    elif template == "trend":
        value = content.get("value")
        if value is None or not _is_finite_number(value):
            _fail(where, f"trend widget requires a finite value, got {value!r}")
        if not content.get("points"):
            _fail(where, "trend widget requires points")
        min_v, max_v = content.get("min_value"), content.get("max_value")
        if min_v is not None and max_v is not None and float(min_v) >= float(max_v):
            _fail(where, f"trend widget min_value ({min_v}) must be less than max_value ({max_v})")
    elif template == "heatmap":
        cells = content.get("cells")
        if not cells:
            _fail(where, "heatmap widget requires cells")
        if all(cell is None for cell in cells):
            _fail(where, "heatmap widget cells must hold at least one number, not only nulls")
        value = content.get("value")
        if value is not None and not _is_finite_number(value):
            _fail(where, f"heatmap widget value must be a finite number, got {value!r}")
        min_v, max_v = content.get("min_value"), content.get("max_value")
        if min_v is not None and max_v is not None and float(min_v) >= float(max_v):
            _fail(where, f"heatmap widget min_value ({min_v}) must be less than max_value ({max_v})")
    elif template == "countdown":
        if content.get("end_date") is None:
            _fail(where, "countdown widget requires end_date")
    elif template == "battery":
        if not content.get("devices"):
            _fail(where, "battery widget requires at least one device")
    elif template == "schedule":
        if not content.get("periods"):
            _fail(where, "schedule widget requires at least one period")
    elif template == "flow":
        flow = content.get("flow")
        if not flow:
            _fail(where, "flow widget requires a flow object")
        if not any(flow.get(slot) for slot in ("inputs", "output", "storage", "exchange")):
            _fail(where, "flow widget requires at least one of inputs, output, storage, or exchange")
    elif template == "gauge":
        value, min_v, max_v = content.get("value"), content.get("min_value"), content.get("max_value")
        for name, v in (("value", value), ("min_value", min_v), ("max_value", max_v)):
            if v is None or not _is_finite_number(v):
                _fail(where, f"gauge widget {name} must be a finite number, got {v!r}")
        if float(min_v) >= float(max_v):
            _fail(where, f"gauge widget min_value ({min_v}) must be less than max_value ({max_v})")
        if not (float(min_v) <= float(value) <= float(max_v)):
            _fail(where, f"gauge widget value ({value}) must be within [{min_v}, {max_v}]")
    elif template == "value":
        value = content.get("value")
        if value is not None and not _is_finite_number(value):
            _fail(where, f"value widget value must be a finite number, got {value!r}")
    elif template == "stat_list":
        rows = content.get("stat_rows")
        if not rows:
            _fail(where, "stat_list widget requires at least one stat_rows entry")
        if len(rows) > WIDGET_MAX_STAT_ROWS:
            _fail(where, f"stat_list supports at most {WIDGET_MAX_STAT_ROWS} rows, got {len(rows)}")
        for i, row in enumerate(rows):
            if not str(row.get("label", "")).strip():
                _fail(where, f"stat_rows[{i}].label must not be empty")
            if not str(row.get("value", "")).strip():
                _fail(where, f"stat_rows[{i}].value must not be empty")
            _check_len(row.get("label"), WIDGET_STAT_LABEL_MAX, f"stat_rows[{i}].label", where)
            _check_len(row.get("value"), WIDGET_STAT_VALUE_MAX, f"stat_rows[{i}].value", where)
            _check_len(row.get("unit"), WIDGET_STAT_UNIT_MAX, f"stat_rows[{i}].unit", where)
            _check_timer(row.get("timer"), f"stat_rows[{i}].timer", where)
            progress = row.get("progress")
            if progress is not None and not (_is_finite_number(progress) and 0 <= float(progress) <= 1):
                _fail(where, f"stat_rows[{i}].progress must be a finite number from 0 to 1, got {progress!r}")


def assert_valid_sound(sound: object, *, where: str = "sound") -> None:
    """Assert ``sound`` is an accepted Live-Activity alert sound (or empty/None)."""
    if sound in (None, ""):
        return
    if sound not in SOUNDS:
        _fail(where, f"sound {sound!r} is not one of {SOUNDS}")


def assert_valid_priority(priority: object, *, where: str = "priority") -> None:
    """Assert a Live-Activity priority is within the accepted range."""
    if not _is_int(priority) or not (PRIORITY_MIN <= priority <= PRIORITY_MAX):
        _fail(where, f"priority must be an int in [{PRIORITY_MIN}, {PRIORITY_MAX}], got {priority!r}")


def _now() -> int:
    return int(time.time())


# --- Notifications (POST /notifications and /notifications/scheduled) -------------

# Restated from the public spec rather than imported, like the allowlists above.
_ENVELOPE_RE = re.compile(r"^pw1\.[0-9a-f]{8}\.[A-Za-z0-9_-]{40,}\Z")
_SEALED_FIELDS = ("title", "subtitle", "body", "url")
_ACK_FIELDS = ("repeat_seconds", "expire_seconds", "action_title")
_ACK_ACTION_ID = "pw_ack"
_TAG_RE = re.compile(rf"^[\x21-\x7e]{{1,{NOTIFICATION_TAG_MAX_LEN}}}\Z")
_LOCAL_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".svc", ".cluster.local", ".home.arpa")
RECEIPT_STATUSES = ("active", "acknowledged", "expired", "canceled")
RECEIPT_CANCEL_REASONS = ("api", "tag", "superseded", "key_revoked", "org_disabled", "retracted")
RECEIPT_CALLBACK_STATUSES = ("pending", "delivered", "failed")
# snooze: 1-3 distinct minute durations, each 1-1440.
_SNOOZE_MAX = 3
_SNOOZE_MINUTES = (1, 1440)
_COLLAPSE_ID_MAX = 64


def _check_callback_url(url: object, where: str) -> None:
    """https on a public host: no userinfo, no private/reserved IP, no local-only name."""
    if not isinstance(url, str) or not url:
        _fail(where, "callback_url must be a non-empty string")
    _check_len(url, MAX_URL_LEN, "callback_url", where)
    if _URL_FORBIDDEN_RE.search(url):
        _fail(where, "callback_url contains whitespace or control characters")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        _fail(where, f"callback_url must be https with a host, got {url!r}")
    if "@" in parsed.netloc:
        _fail(where, "callback_url must not carry credentials")
    host = parsed.hostname.lower().removesuffix(".")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if host == "localhost" or "." not in host or host.endswith(_LOCAL_HOST_SUFFIXES):
            _fail(where, f"callback_url host {host!r} is local")
        return
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global:
        _fail(where, f"callback_url points at the non-public address {ip}")


def _answerable(action: dict) -> bool:
    return not action.get("url") and not action.get("foreground")


def assert_valid_notification_request(payload: dict, *, where: str = "notification") -> None:
    """Assert a create-notification body would be accepted.

    Covers what the plain fields need, the end-to-end ``encrypted`` envelope
    (which replaces title, subtitle, body and url) and the acknowledged-alert
    fields (``acknowledge``, ``tags``, ``callback_url``).
    """
    if not isinstance(payload, dict):
        _fail(where, f"body must be an object, got {type(payload).__name__}")
    level = payload.get("level")
    if level is not None and level not in NOTIFICATION_LEVELS:
        _fail(where, f"level {level!r} is not one of {NOTIFICATION_LEVELS}")

    encrypted = payload.get("encrypted")
    if encrypted is not None:
        if not isinstance(encrypted, str) or len(encrypted) > ENVELOPE_MAX_LEN or not _ENVELOPE_RE.match(encrypted):
            _fail(where, f"encrypted must be a pw1 envelope of at most {ENVELOPE_MAX_LEN} characters")
        for field in _SEALED_FIELDS:
            if payload.get(field):
                _fail(where, f"{field} must not be sent next to encrypted (it travels inside the envelope)")
    else:
        for field in ("title", "body"):
            if not isinstance(payload.get(field), str) or not payload[field]:
                _fail(where, f"{field} is required")
        _check_len(payload.get("title"), TITLE_MAX, "title", where)
        _check_len(payload.get("subtitle"), SUBTITLE_MAX, "subtitle", where)
        _check_len(payload.get("body"), BODY_MAX, "body", where)

    open_url_on_tap = payload.get("open_url_on_tap")
    if open_url_on_tap is not None and not isinstance(open_url_on_tap, bool):
        _fail(where, f"open_url_on_tap must be a boolean, got {open_url_on_tap!r}")
    if open_url_on_tap and not payload.get("url") and encrypted is None:
        _fail(where, "open_url_on_tap requires url, or encrypted (422 notification.open_url_on_tap_requires_url)")

    actions = payload.get("actions") or []
    if not isinstance(actions, list) or len(actions) > NOTIFICATION_ACTIONS_MAX:
        _fail(where, f"actions must be a list of at most {NOTIFICATION_ACTIONS_MAX}")

    snooze = payload.get("snooze")
    if snooze is not None:
        low, high = _SNOOZE_MINUTES
        if not isinstance(snooze, list) or not 1 <= len(snooze) <= _SNOOZE_MAX:
            _fail(where, f"snooze must be a list of 1-{_SNOOZE_MAX} durations")
        if not all(_is_int(m) and low <= m <= high for m in snooze) or len(set(snooze)) != len(snooze):
            _fail(where, f"snooze durations must be distinct ints in [{low}, {high}], got {snooze!r}")
        if payload.get("acknowledge") is not None:
            _fail(where, "snooze cannot be combined with acknowledge (422 notification.snooze_invalid)")
        if len(actions) + len(snooze) > NOTIFICATION_ACTIONS_MAX:
            _fail(where, f"actions plus snooze exceed {NOTIFICATION_ACTIONS_MAX} (422 notification.snooze_invalid)")

    ack = payload.get("acknowledge")
    tags = payload.get("tags")
    callback_url = payload.get("callback_url")
    if ack is None:
        if tags or callback_url:
            _fail(where, "tags and callback_url require acknowledge")
        return
    if not isinstance(ack, dict):
        _fail(where, f"acknowledge must be an object, got {type(ack).__name__}")
    unknown = set(ack) - set(_ACK_FIELDS)
    if unknown:
        _fail(where, f"acknowledge has unknown fields {sorted(unknown)}")
    for field, low, high in (
        ("repeat_seconds", ACK_REPEAT_SECONDS_MIN, ACK_REPEAT_SECONDS_MAX),
        ("expire_seconds", ACK_EXPIRE_SECONDS_MIN, ACK_EXPIRE_SECONDS_MAX),
    ):
        value = ack.get(field)
        if value is not None and (not _is_int(value) or not low <= value <= high):
            _fail(where, f"acknowledge.{field} must be an int in [{low}, {high}], got {value!r}")
    title = ack.get("action_title")
    if title is not None and (not isinstance(title, str) or not 1 <= len(title) <= ACK_ACTION_TITLE_MAX):
        _fail(where, f"acknowledge.action_title must be 1-{ACK_ACTION_TITLE_MAX} characters")
    if payload.get("push") is False:
        _fail(where, "acknowledge requires push")
    if level == "passive":
        _fail(where, "acknowledge is not available for level passive")
    if any(isinstance(a, dict) and a.get("id") == _ACK_ACTION_ID for a in actions):
        _fail(where, f"action id {_ACK_ACTION_ID} is reserved")
    if len(actions) >= NOTIFICATION_ACTIONS_MAX and not any(_answerable(a) for a in actions):
        _fail(where, "acknowledge leaves no room for its button among 10 unanswerable actions")
    if tags is not None:
        if not isinstance(tags, list) or len(tags) > NOTIFICATION_TAGS_MAX:
            _fail(where, f"tags must be a list of at most {NOTIFICATION_TAGS_MAX}")
        for i, tag in enumerate(tags):
            if not isinstance(tag, str) or not _TAG_RE.match(tag):
                _fail(where, f"tags[{i}] {tag!r} is not 1-{NOTIFICATION_TAG_MAX_LEN} printable ASCII without spaces")
    if callback_url is not None:
        _check_callback_url(callback_url, where)


def _check_timestamp(value: object, field: str, where: str, *, required: bool = False) -> None:
    if value is None:
        if required:
            _fail(where, f"{field} is required")
        return
    if not isinstance(value, str):
        _fail(where, f"{field} must be an RFC 3339 string")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(where, f"{field} {value!r} is not RFC 3339")


def assert_valid_notification_receipt(receipt: object, *, where: str = "receipt") -> None:
    """Assert ``receipt`` has the NotificationReceipt shape the server returns.

    It comes back on an acknowledged send (``receipt``), from
    GET /notifications/receipts/{id} and from POST .../{id}/cancel.
    """
    if not isinstance(receipt, dict):
        _fail(where, f"receipt must be an object, got {type(receipt).__name__}")
    for field in ("notification_id", "repeat_seconds", "repeats_sent"):
        if not _is_int(receipt.get(field)) or receipt[field] < 0:
            _fail(where, f"{field} must be a non-negative int, got {receipt.get(field)!r}")
    status = receipt.get("status")
    if status not in RECEIPT_STATUSES:
        _fail(where, f"status {status!r} is not one of {RECEIPT_STATUSES}")
    for field in ("expires_at", "created_at"):
        _check_timestamp(receipt.get(field), field, where, required=True)
    for field in ("last_delivered_at", "acknowledged_at", "canceled_at"):
        _check_timestamp(receipt.get(field), field, where)
    for field in ("acknowledged_by", "acknowledged_by_device", "action_id"):
        if receipt.get(field) is not None and not isinstance(receipt[field], str):
            _fail(where, f"{field} must be a string")
    reason = receipt.get("cancel_reason")
    if reason is not None and reason not in RECEIPT_CANCEL_REASONS:
        _fail(where, f"cancel_reason {reason!r} is not one of {RECEIPT_CANCEL_REASONS}")
    if status == "acknowledged" and receipt.get("acknowledged_at") is None:
        _fail(where, "an acknowledged receipt carries acknowledged_at")
    if status == "canceled" and (receipt.get("canceled_at") is None or reason is None):
        _fail(where, "a canceled receipt carries canceled_at and cancel_reason")
    tags = receipt.get("tags")
    if tags is not None and (not isinstance(tags, list) or not all(isinstance(t, str) for t in tags)):
        _fail(where, "tags must be a list of strings")
    callback = receipt.get("callback")
    if callback is not None:
        if not isinstance(callback, dict) or callback.get("status") not in RECEIPT_CALLBACK_STATUSES:
            _fail(where, f"callback.status must be one of {RECEIPT_CALLBACK_STATUSES}")
        if not _is_int(callback.get("attempts")):
            _fail(where, "callback.attempts must be an int")
        _check_timestamp(callback.get("delivered_at"), "callback.delivered_at", where)
        code = callback.get("last_status_code")
        if code is not None and not _is_int(code):
            _fail(where, "callback.last_status_code must be an int")


def assert_valid_receipts_canceled(body: object, *, where: str = "receipts_cancel") -> None:
    """Assert the POST /notifications/receipts/cancel response: ``{"canceled": n}``."""
    if not isinstance(body, dict) or not _is_int(body.get("canceled")) or body["canceled"] < 0:
        _fail(where, f"expected {{'canceled': <non-negative int>}}, got {body!r}")


# --- Answer stream and retract (GET /notifications/answers, POST /notifications/retract) ----


def assert_valid_answer_feed(body: object, *, where: str = "answer_feed") -> None:
    """Assert a GET /notifications/answers page: ``{items, cursor}``, every item answered."""
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        _fail(where, f"expected {{'items': [...], 'cursor': str}}, got {body!r}")
    cursor = body.get("cursor")
    if not isinstance(cursor, str) or not cursor:
        _fail(where, "cursor must be a non-empty opaque string")
    for i, item in enumerate(body["items"]):
        at = f"{where}.items[{i}]"
        if not isinstance(item, dict) or not _is_int(item.get("notification_id")):
            _fail(at, "an item needs an int notification_id")
        if item.get("status") != "answered":
            _fail(at, f"status must be answered, got {item.get('status')!r}")
        for field in ("action_id", "text", "collapse_id", "thread_id"):
            if item.get(field) is not None and not isinstance(item[field], str):
                _fail(at, f"{field} must be a string")
        _check_timestamp(item.get("answered_at"), "answered_at", at)
        if "title" in item:
            _fail(at, "the feed carries no action title")


def assert_valid_retract_request(body: object, *, where: str = "retract") -> None:
    """Assert a POST /notifications/retract body: ``{"collapse_id": 1-64 characters}`` and nothing else."""
    if not isinstance(body, dict) or set(body) != {"collapse_id"}:
        _fail(where, f"expected {{'collapse_id': str}} only, got {body!r}")
    collapse_id = body["collapse_id"]
    if not isinstance(collapse_id, str) or not 1 <= len(collapse_id) <= _COLLAPSE_ID_MAX:
        _fail(where, f"collapse_id must be 1-{_COLLAPSE_ID_MAX} characters")


def assert_valid_retract_response(body: object, *, where: str = "retract_response") -> None:
    """Assert the 202 body of POST /notifications/retract: ``{"devices": n}``."""
    if not isinstance(body, dict) or not _is_int(body.get("devices")) or body["devices"] < 0:
        _fail(where, f"expected {{'devices': <non-negative int>}}, got {body!r}")


# --- Mutes (GET/POST /app/mutes, DELETE /app/mutes/{id}) -------------------------------------

MUTE_APPLIES_TO = ("notifications", "activities", "both")
MUTE_MODES = ("silent", "off")
_MUTE_FIELDS = ("target", "label", "applies_to", "mode", "until", "schedule")


def _check_mute_schedule(schedule: object, where: str) -> None:
    if not isinstance(schedule, dict) or set(schedule) != {"start_minute", "end_minute", "time_zone"}:
        _fail(where, f"schedule must be {{start_minute, end_minute, time_zone}}, got {schedule!r}")
    for field in ("start_minute", "end_minute"):
        if not _is_int(schedule[field]) or not 0 <= schedule[field] <= 1439:
            _fail(where, f"schedule.{field} must be an int in [0, 1439]")
    if schedule["start_minute"] == schedule["end_minute"]:
        _fail(where, "schedule.end_minute must differ from start_minute")
    if not isinstance(schedule["time_zone"], str) or not 1 <= len(schedule["time_zone"]) <= 64:
        _fail(where, "schedule.time_zone must be a 1-64 character IANA name")


def assert_valid_mute_request(body: object, *, where: str = "mute") -> None:
    """Assert a POST /app/mutes body (CreateMuteBody) the server would accept."""
    if not isinstance(body, dict):
        _fail(where, f"body must be an object, got {type(body).__name__}")
    if unknown := set(body) - set(_MUTE_FIELDS):
        _fail(where, f"unknown fields {sorted(unknown)} (additionalProperties: false)")
    target = body.get("target")
    if not isinstance(target, str) or not 1 <= len(target) <= 128 or not target.strip():
        _fail(where, f"target must be 1-128 characters, not blank, got {target!r}")
    if body.get("applies_to") not in MUTE_APPLIES_TO:
        _fail(where, f"applies_to {body.get('applies_to')!r} is not one of {MUTE_APPLIES_TO}")
    if "mode" in body and body["mode"] not in MUTE_MODES:
        _fail(where, f"mode {body['mode']!r} is not one of {MUTE_MODES}")
    if "label" in body and (not isinstance(body["label"], str) or len(body["label"]) > 100):
        _fail(where, "label must be a string of at most 100 characters")
    if "until" in body:
        _check_timestamp(body["until"], "until", where, required=True)
        until = datetime.fromisoformat(body["until"].replace("Z", "+00:00"))
        if until.tzinfo is None:
            _fail(where, "until must carry a time zone offset")
        if until.timestamp() <= _now():
            _fail(where, "until must be in the future")
    if "schedule" in body:
        _check_mute_schedule(body["schedule"], where)


def assert_valid_mute(mute: object, *, where: str = "mute") -> None:
    """Assert ``mute`` has the Mute shape the server returns (201 body and GET list items)."""
    if not isinstance(mute, dict):
        _fail(where, f"mute must be an object, got {type(mute).__name__}")
    for field in ("id", "target"):
        if not isinstance(mute.get(field), str) or not mute[field]:
            _fail(where, f"{field} must be a non-empty string")
    if mute.get("applies_to") not in MUTE_APPLIES_TO:
        _fail(where, f"applies_to {mute.get('applies_to')!r} is not one of {MUTE_APPLIES_TO}")
    if mute.get("mode") not in MUTE_MODES:
        _fail(where, f"mode {mute.get('mode')!r} is not one of {MUTE_MODES}")
    _check_timestamp(mute.get("created_at"), "created_at", where, required=True)
    _check_timestamp(mute.get("until"), "until", where)
    if mute.get("schedule") is not None:
        _check_mute_schedule(mute["schedule"], where)
