"""Tests for the server-contract assertion helpers themselves.

A contract validator is only useful if it *rejects* violations — a lenient one
would silently bless server-invalid payloads and give every other test a false
sense of safety. These tests pin both directions: valid payloads pass, and each
documented rule rejects a concrete violating payload.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.pushward.const import (
    IMAGE_SHAPES,
    IMAGE_THUMBHASH_MAX,
    LOG_LINE_TEXT_MAX,
    MAX_COMPACT_TRAILING_ICON_LEN,
    MAX_URL_LEN,
    MEDIA_POSITION_MAX_AGE,
    WIDGET_DENSITIES,
    WIDGET_SIZES,
    WIDGET_STYLES,
    WIDGET_TEMPLATES,
)

from .server_contract import (
    _WIDGET_DENSITIES,
    _WIDGET_SIZES,
    _WIDGET_STYLES,
    PushWardContractError,
    _check_widget_looks,
    assert_valid_activity_content,
    assert_valid_answer_feed,
    assert_valid_notification_receipt,
    assert_valid_notification_request,
    assert_valid_priority,
    assert_valid_receipts_canceled,
    assert_valid_retract_request,
    assert_valid_retract_response,
    assert_valid_sound,
    assert_valid_widget_content,
)

# A real 8x6 ThumbHash (21 bytes -> 28 padded base64 chars), and an image URL in the
# only form the server accepts.
THUMBHASH_OK = "3gYKnZp4iHiAeHiHiHiId4B1CPeI"
IMAGE_OK = "https://example.com/cover.jpg"
# The status check severities, case-sensitive like the server's enum tag.
_CHECK_SEVERITIES = ["info", "warning", "critical", "success"]


def _iso(**delta) -> str:
    """An RFC 3339 timestamp offset from now, for the widget date-bounded fields."""
    return (datetime.now(UTC) + timedelta(**delta)).isoformat()


# --- minimal valid payload factories ---------------------------------------


def valid_generic() -> dict:
    return {
        "template": "generic",
        "progress": 0.0,
        "state": "On",
        "icon": "mdi:washing-machine",
        "subtitle": "Washer",
        "accent_color": "blue",
    }


def valid_countdown() -> dict:
    now = int(time.time())
    return {
        "template": "countdown",
        "progress": 0.4,
        "state": "Running",
        "accent_color": "blue",
        "start_date": now,
        "end_date": now + 3600,
    }


def valid_steps() -> dict:
    return {
        "template": "steps",
        "progress": 0.33,
        "state": "Washing",
        "accent_color": "blue",
        "total_steps": 3,
        "current_step": 1,
    }


def valid_alert() -> dict:
    return {"template": "alert", "progress": 0.0, "state": "Triggered", "accent_color": "red", "severity": "critical"}


def valid_gauge() -> dict:
    return {
        "template": "gauge",
        "progress": 0.5,
        "state": "50",
        "accent_color": "blue",
        "value": 50.0,
        "min_value": 0.0,
        "max_value": 100.0,
    }


def valid_timeline() -> dict:
    return {"template": "timeline", "progress": 0.0, "state": "x", "accent_color": "blue", "value": {"CPU": 50.0}}


def valid_board() -> dict:
    return {
        "template": "board",
        "progress": 0.0,
        "state": "Status",
        "accent_color": "blue",
        "tiles": [{"label": "CPU", "value": "72", "unit": "%", "trend": "up"}],
    }


def valid_log() -> dict:
    return {
        "template": "log",
        "progress": 0.0,
        "state": "Log",
        "accent_color": "blue",
        "lines": [{"text": "Front door opened", "at": int(time.time()), "level": "info"}],
    }


def valid_media() -> dict:
    return {
        "template": "media",
        "progress": 0.0,
        "state": "Now Playing",
        "accent_color": "pink",
        "media_title": "Snooze",
        "subtitle": "SZA",
        "playback_state": "playing",
        "position_seconds": 47.5,
        "duration_seconds": 214.0,
        "position_at": int(time.time()) - 2,
        "volume": 0.35,
        "favorite": True,
        "image_url": IMAGE_OK,
        "image_thumbhash": THUMBHASH_OK,
        "controls": {
            "previous": {"url": "https://ha.example.com/api/webhook/pw-prev"},
            "play_pause": {"url": "https://ha.example.com/api/webhook/pw-toggle", "method": "POST"},
            "next": {"url": "https://ha.example.com/api/webhook/pw-next"},
            "favorite": {"url": "spotify://track/1"},
            "extra": [{"url": "https://ha.example.com/api/webhook/pw-shuffle", "icon": "shuffle"}],
        },
    }


def _controls(**changes) -> dict:
    """The valid controls object with one slot replaced."""
    c = valid_media()["controls"]
    c.update(changes)
    return c


def valid_approval() -> dict:
    return {
        "template": "approval",
        "progress": 0.0,
        "state": "Open the gate?",
        "accent_color": "orange",
        "source": "Home Assistant",
        "details": [{"label": "Requested by", "value": "Front gate keypad"}],
        "on_expire": "deny",
        "end_date": int(time.time()) + 600,
        "options": [
            {
                "id": "approve",
                "title": "Approve",
                "style": "primary",
                "url": "https://ha.example.com/api/webhook/approve-gate",
                "method": "POST",
            },
            # url-less: the server signs an answer URL into it and records the tap.
            {"id": "deny", "title": "Deny", "style": "destructive"},
        ],
    }


def valid_checklist() -> dict:
    # No progress or state: the server fills both from the ticks.
    return {
        "template": "checklist",
        "subtitle": "Before 9:00",
        "icon": "checklist",
        "items": [
            {"id": "meds", "label": "Take vitamins", "checked": True},
            {"id": "plants", "label": "Water the plants", "checked": False},
            {"id": "bins_out-2", "label": "Bins out"},
        ],
        "auto_end": False,
    }


def valid_code() -> dict:
    # No state, progress, start_date or live_progress: the server fills them.
    return {
        "template": "code",
        "code": "482 913",
        "qr": "P|00000000000|482913",
        "end_date": int(time.time()) + 48 * 3600,
        "sensitive": False,
        "subtitle": "Parcel locker WAW123M",
        "icon": "shippingbox.fill",
        "accent_color": "yellow",
        "tap_action": {"url": "inpost://"},
    }


def valid_queue() -> dict:
    # No state or progress: the server fills both from the rows.
    return {
        "template": "queue",
        "subtitle": "Laundry day",
        "icon": "washer",
        "rows": [
            {"label": "Washer", "status": "active", "progress": 0.6, "value": "24 min"},
            {"label": "Dryer", "status": "pending"},
            {"label": "Dishwasher"},
            {"label": "Oven", "status": "done"},
            {"label": "Robot vacuum", "status": "failed", "value": "stuck"},
        ],
        "row_progress": "ring",
        "order": "status",
        "auto_end": False,
        "url_action": {"url": "https://ha.example.com/api/webhook/pause", "title": "Pause", "method": "POST"},
        "secondary_url_action": {"url": "homeassistant://navigate/lovelace/laundry", "title": "Open"},
    }


def _approval_options(n: int, *, icons: bool = True) -> list:
    """n answer buttons, carrying the icon three-plus options require unless icons=False."""
    icon = {"icon": "checkmark"} if icons else {}
    return [{"id": f"opt-{i}", "title": f"Option {i}", **icon} for i in range(n)]


def _approval_with(**changes) -> dict:
    """valid_approval without the expiry pair, so option mutations need no matching id."""
    return _mut(lambda: _rm(valid_approval, "on_expire", "end_date"), **changes)


def _mut(factory, **changes) -> dict:
    d = factory()
    d.update(changes)
    return d


def _rm(factory, *keys) -> dict:
    d = factory()
    for k in keys:
        d.pop(k, None)
    return d


# --- activity: valid payloads pass -----------------------------------------


@pytest.mark.parametrize(
    "factory",
    [
        valid_generic,
        valid_countdown,
        valid_steps,
        valid_alert,
        valid_gauge,
        valid_timeline,
        valid_board,
        valid_log,
        valid_media,
        valid_approval,
        valid_checklist,
        valid_code,
        valid_queue,
    ],
    ids=[
        "generic",
        "countdown",
        "steps",
        "alert",
        "gauge",
        "timeline",
        "board",
        "log",
        "media",
        "approval",
        "checklist",
        "code",
        "queue",
    ],
)
def test_valid_activity_payloads_pass(factory) -> None:
    assert_valid_activity_content(factory())


def test_valid_steps_weights_and_colors_pass() -> None:
    """Full-length weights + colors, with a blank entry deferring to accent_color."""
    assert_valid_activity_content(_mut(valid_steps, step_weights=[1, 2.5, 1], step_colors=["green", "", "#ff0000"]))


def test_valid_compact_trailing_fields_at_their_caps_pass() -> None:
    """The plane-spotting steps card: leading type label, trailing glyph or a 4-char label, both at the cap."""
    icon = "i" * MAX_COMPACT_TRAILING_ICON_LEN
    assert_valid_activity_content(
        _mut(valid_steps, compact_label="A359", compact_trailing_label="TKOF", compact_trailing_icon=icon)
    )


# --- activity: violations are rejected -------------------------------------

_ACTIVITY_INVALID = [
    pytest.param(lambda: _mut(valid_generic, progress=1.5), id="progress_above_1"),
    pytest.param(lambda: _mut(valid_generic, progress=-0.1), id="progress_below_0"),
    pytest.param(lambda: _mut(valid_generic, accent_color="chartreuse"), id="unknown_named_colour"),
    pytest.param(lambda: _mut(valid_generic, accent_color="#12"), id="bad_hex_colour"),
    pytest.param(lambda: _mut(valid_generic, state="x" * 257), id="state_too_long"),
    pytest.param(lambda: _mut(valid_generic, icon="m" * 129), id="icon_too_long"),
    pytest.param(lambda: _mut(valid_generic, remaining_time=-5), id="negative_remaining_time"),
    pytest.param(lambda: _mut(valid_generic, tap_action={"foreground": True}), id="tap_action_missing_url"),
    pytest.param(
        lambda: _mut(valid_generic, tap_action={"url": "homeassistant://x", "method": "POST"}),
        id="tap_method_on_custom_scheme",
    ),
    pytest.param(lambda: _rm(valid_countdown, "end_date"), id="countdown_missing_end_date"),
    pytest.param(lambda: _mut(valid_countdown, end_date=0), id="countdown_zero_end_date"),
    pytest.param(lambda: (lambda c: {**c, "start_date": c["end_date"] + 10})(valid_countdown()), id="start_after_end"),
    pytest.param(lambda: _mut(valid_countdown, warning_threshold=-1), id="negative_warning_threshold"),
    pytest.param(lambda: _mut(valid_countdown, warning_threshold=86401), id="warning_threshold_above_max"),
    pytest.param(lambda: _mut(valid_countdown, snooze_seconds=30), id="snooze_below_min"),
    pytest.param(lambda: _mut(valid_countdown, snooze_seconds=4000), id="snooze_above_max"),
    pytest.param(lambda: _mut(valid_countdown, end_date=int(time.time()) + 6 * 365 * 24 * 3600), id="end_date_too_far"),
    pytest.param(lambda: _mut(valid_countdown, end_date=True), id="end_date_bool"),
    pytest.param(lambda: _mut(valid_steps, current_step=5), id="current_step_exceeds_total"),
    pytest.param(lambda: _mut(valid_steps, current_step=-1), id="negative_current_step"),
    pytest.param(lambda: _mut(valid_steps, total_steps=0), id="zero_total_steps"),
    pytest.param(lambda: _mut(valid_steps, total_steps=65), id="total_steps_above_max"),
    pytest.param(lambda: _mut(valid_steps, step_rows=[1, 2]), id="step_rows_length_mismatch"),
    pytest.param(lambda: _mut(valid_steps, step_rows=[1, 2, 99]), id="step_rows_out_of_range"),
    pytest.param(lambda: _mut(valid_steps, step_labels=["a", "b"]), id="step_labels_length_mismatch"),
    pytest.param(lambda: _mut(valid_steps, step_labels=["x" * 33, "b", "c"]), id="step_label_too_long"),
    pytest.param(lambda: _mut(valid_steps, step_weights=[1, 2]), id="step_weights_length_mismatch"),
    pytest.param(lambda: _mut(valid_steps, step_weights=[1, 0, 2]), id="step_weights_zero_entry"),
    pytest.param(lambda: _mut(valid_steps, step_weights=[1, -2, 3]), id="step_weights_negative_entry"),
    pytest.param(lambda: _mut(valid_steps, step_weights=[1, float("inf"), 3]), id="step_weights_not_finite"),
    pytest.param(lambda: _mut(valid_steps, step_colors=["red", "blue"]), id="step_colors_length_mismatch"),
    pytest.param(lambda: _mut(valid_steps, step_colors=["red", "chartreuse", "blue"]), id="step_colors_unknown_name"),
    pytest.param(lambda: _mut(valid_steps, step_colors=["red", "#12", "blue"]), id="step_colors_bad_hex"),
    pytest.param(lambda: _mut(valid_alert, severity="meh"), id="alert_bad_severity"),
    pytest.param(lambda: _mut(valid_alert, fired_at=int(time.time()) + 99999), id="alert_fired_at_future"),
    pytest.param(lambda: _mut(valid_alert, fired_at=0), id="alert_fired_at_non_positive"),
    pytest.param(lambda: _rm(valid_gauge, "min_value"), id="gauge_missing_min"),
    pytest.param(lambda: _mut(valid_gauge, min_value=100.0, max_value=100.0), id="gauge_min_eq_max"),
    pytest.param(lambda: _mut(valid_gauge, value=500.0), id="gauge_value_out_of_range"),
    pytest.param(lambda: _mut(valid_gauge, value=float("inf")), id="gauge_value_not_finite"),
    pytest.param(lambda: _mut(valid_gauge, unit="x" * 33), id="gauge_unit_too_long"),
    pytest.param(lambda: _mut(valid_timeline, value=50.0), id="timeline_value_is_number"),
    pytest.param(lambda: _mut(valid_timeline, value={}), id="timeline_value_empty"),
    pytest.param(lambda: _mut(valid_timeline, value={"": 1.0}), id="timeline_value_empty_key"),
    pytest.param(lambda: _mut(valid_timeline, value={"x" * 33: 1.0}), id="timeline_value_key_too_long"),
    pytest.param(lambda: _mut(valid_timeline, value={"CPU": "hot"}), id="timeline_value_not_number"),
    pytest.param(lambda: _mut(valid_timeline, value={f"s{i}": 1.0 for i in range(11)}), id="timeline_too_many_series"),
    pytest.param(lambda: _mut(valid_timeline, units={"DISK": "GB"}), id="timeline_units_key_mismatch"),
    pytest.param(lambda: _mut(valid_timeline, scale="exponential"), id="timeline_bad_scale"),
    pytest.param(lambda: _mut(valid_timeline, decimals=11), id="timeline_decimals_out_of_range"),
    pytest.param(lambda: _mut(valid_timeline, decimals=1.5), id="timeline_decimals_float"),
    pytest.param(
        lambda: _mut(valid_timeline, thresholds=[{"value": float(i)} for i in range(6)]), id="too_many_thresh"
    ),
    pytest.param(lambda: _mut(valid_timeline, thresholds=[42]), id="threshold_not_dict"),
    pytest.param(lambda: _mut(valid_timeline, thresholds=[{"value": "x"}]), id="threshold_value_nan"),
    pytest.param(
        lambda: _mut(valid_timeline, thresholds=[{"value": 1.0, "color": "chartreuse"}]), id="thresh_bad_color"
    ),
    pytest.param(lambda: _mut(valid_timeline, thresholds=[{"value": 1.0, "label": "x" * 13}]), id="thresh_label_long"),
    pytest.param(
        lambda: _mut(valid_timeline, history={"CPU": [{"timestamp": int(time.time()) + 99999, "value": 1.0}]}),
        id="timeline_history_future_ts",
    ),
    pytest.param(
        lambda: _mut(valid_timeline, history={"CPU": [{"timestamp": 0, "value": 1.0}]}), id="timeline_history_bad_ts"
    ),
    pytest.param(
        lambda: _mut(valid_timeline, history={"CPU": [{"timestamp": int(time.time()), "value": "x"}]}),
        id="timeline_history_value_nan",
    ),
    pytest.param(lambda: _mut(valid_timeline, history={"CPU": [42]}), id="timeline_history_point_not_dict"),
    pytest.param(lambda: _mut(valid_generic, remaining_time=True), id="remaining_time_bool"),
    pytest.param(lambda: _mut(valid_generic, remaining_time=5.5), id="remaining_time_float"),
    pytest.param(lambda: _mut(valid_generic, progress=float("inf")), id="progress_not_finite"),
    pytest.param(lambda: _mut(valid_generic, subtitle="x" * 256), id="subtitle_too_long"),
    pytest.param(lambda: _mut(valid_generic, compact_label="WASHX"), id="compact_label_too_long"),
    pytest.param(lambda: _mut(valid_generic, compact_trailing_label="TKOFF"), id="compact_trailing_label_too_long"),
    pytest.param(
        lambda: _mut(valid_steps, compact_trailing_icon="i" * (MAX_COMPACT_TRAILING_ICON_LEN + 1)),
        id="compact_trailing_icon_too_long",
    ),
    pytest.param(lambda: _mut(valid_steps, compact_trailing_icon="mdi:air plane"), id="compact_trailing_icon_bad_char"),
    pytest.param(lambda: _mut(valid_generic, completion_message="x" * 1025), id="completion_message_too_long"),
    pytest.param(lambda: _mut(valid_generic, state=123), id="state_not_string"),
    pytest.param(lambda: _mut(valid_generic, accent_color=123), id="colour_not_string"),
    pytest.param(lambda: _mut(valid_generic, template="bogus"), id="unknown_template"),
    pytest.param(lambda: _mut(valid_generic, tap_action={"url": "https://x", "title": "t" * 65}), id="tap_title_long"),
    pytest.param(lambda: _mut(valid_generic, tap_action={"url": "https://x", "icon": "i" * 65}), id="tap_icon_long"),
    pytest.param(lambda: _mut(valid_generic, tap_action="homeassistant://x"), id="tap_action_not_dict"),
    pytest.param(lambda: ["not", "a", "dict"], id="content_not_dict"),
    # board violations
    pytest.param(lambda: _rm(valid_board, "tiles"), id="board_missing_tiles"),
    pytest.param(lambda: _mut(valid_board, tiles=[]), id="board_empty_tiles"),
    pytest.param(
        lambda: _mut(valid_board, tiles=[{"label": f"t{i}", "value": "1"} for i in range(5)]), id="board_too_many_tiles"
    ),
    pytest.param(lambda: _mut(valid_board, tiles=[{"value": "1"}]), id="board_tile_missing_label"),
    pytest.param(lambda: _mut(valid_board, tiles=[{"label": "x" * 33, "value": "1"}]), id="board_tile_label_too_long"),
    pytest.param(lambda: _mut(valid_board, tiles=[{"label": "L"}]), id="board_tile_missing_value"),
    pytest.param(lambda: _mut(valid_board, tiles=[{"label": "L", "value": 72}]), id="board_tile_value_not_string"),
    pytest.param(lambda: _mut(valid_board, tiles=[{"label": "L", "value": "x" * 17}]), id="board_tile_value_too_long"),
    pytest.param(
        lambda: _mut(valid_board, tiles=[{"label": "L", "value": "1", "unit": "x" * 9}]), id="board_tile_unit_too_long"
    ),
    pytest.param(
        lambda: _mut(valid_board, tiles=[{"label": "L", "value": "1", "icon": "x" * 129}]),
        id="board_tile_icon_too_long",
    ),
    pytest.param(
        lambda: _mut(valid_board, tiles=[{"label": "L", "value": "1", "color": "chartreuse"}]),
        id="board_tile_bad_color",
    ),
    pytest.param(
        lambda: _mut(valid_board, tiles=[{"label": "L", "value": "1", "trend": "sideways"}]), id="board_tile_bad_trend"
    ),
    pytest.param(
        lambda: _mut(valid_board, tiles=[{"label": "L", "value": "1", "url_action": {"foreground": True}}]),
        id="board_tile_url_action_missing_url",
    ),
    # log violations
    pytest.param(lambda: _rm(valid_log, "lines"), id="log_missing_lines"),
    pytest.param(lambda: _mut(valid_log, lines=[]), id="log_empty_lines"),
    pytest.param(lambda: _mut(valid_log, lines=[{"text": f"line {i}"} for i in range(21)]), id="log_too_many_lines"),
    pytest.param(lambda: _mut(valid_log, lines=[{"level": "info"}]), id="log_line_missing_text"),
    pytest.param(lambda: _mut(valid_log, lines=[{"text": "x" * (LOG_LINE_TEXT_MAX + 1)}]), id="log_line_text_too_long"),
    pytest.param(lambda: _mut(valid_log, lines=[{"text": "x", "level": "debug"}]), id="log_line_bad_level"),
    pytest.param(lambda: _mut(valid_log, lines=[{"text": "x", "at": 0}]), id="log_line_at_non_positive"),
    pytest.param(lambda: _mut(valid_log, lines=[{"text": "x", "at": 1.5}]), id="log_line_at_float"),
    pytest.param(lambda: _mut(valid_log, log_backlog=[{"text": "x"}]), id="log_backlog_must_not_be_sent"),
    # live_progress: until these landed, _assert_live_progress had never rejected
    # anything -- it could have returned unconditionally and the suite stayed green.
    pytest.param(lambda: _mut(valid_generic, live_progress=True), id="generic_lp_missing_end_date"),
    pytest.param(
        lambda: _mut(valid_generic, live_progress=True, end_date=int(time.time()) - 10), id="generic_lp_past_end"
    ),
    pytest.param(lambda: _mut(valid_generic, live_progress=1), id="lp_not_a_bool"),
    pytest.param(lambda: _mut(valid_countdown, live_progress=True), id="lp_on_unsupported_template"),
    pytest.param(
        lambda: _mut(valid_steps, live_progress=True, end_date=int(time.time()) + 600),
        id="steps_lp_missing_start_date",
    ),
    pytest.param(
        lambda: _mut(
            valid_steps, live_progress=True, start_date=int(time.time()) + 700, end_date=int(time.time()) + 600
        ),
        id="steps_lp_start_after_end",
    ),
    pytest.param(
        lambda: _mut(valid_steps, live_progress=True, start_date=int(time.time()) - 60, end_date=int(time.time()) - 10),
        id="steps_lp_past_end",
    ),
    # image trio: rejected outright off generic/steps, and the URL is the strict
    # https-no-userinfo form because the device fetches it without re-checking.
    pytest.param(lambda: _mut(valid_alert, image_url=IMAGE_OK), id="image_url_on_unsupported_template"),
    pytest.param(lambda: _mut(valid_gauge, image_shape="circle"), id="image_shape_on_unsupported_template"),
    pytest.param(lambda: _mut(valid_countdown, image_thumbhash=THUMBHASH_OK), id="image_hash_on_unsupported_template"),
    pytest.param(lambda: _mut(valid_generic, image_url="http://example.com/a.jpg"), id="image_url_not_https"),
    pytest.param(lambda: _mut(valid_generic, image_url="https:///a.jpg"), id="image_url_no_host"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://u:p@example.com/a.jpg"), id="image_url_userinfo"),
    # Forms urlparse accepts and the server 422s. Each one used to reach the wire.
    pytest.param(lambda: _mut(valid_generic, image_url="https://@example.com/a.jpg"), id="image_url_empty_userinfo"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://[camera]/snap.jpg"), id="image_url_bracketed_host"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://ex ample.com/a.jpg"), id="image_url_space_in_host"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://example.com/a b.jpg"), id="image_url_space_in_path"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://exa\x01mple.com/a.jpg"), id="image_url_control_char"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://ex^ample.com/a.jpg"), id="image_url_caret_in_host"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://ex|ample.com/a.jpg"), id="image_url_pipe_in_host"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://ex\\ample.com/a.jpg"), id="image_url_backslash_host"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://ex%41mple.com/a.jpg"), id="image_url_escape_in_host"),
    pytest.param(lambda: _mut(valid_generic, image_url="https://example.com:port/a.jpg"), id="image_url_bad_port"),
    pytest.param(
        lambda: _mut(valid_generic, image_url="https://example.com/" + "a" * MAX_URL_LEN), id="image_url_too_long"
    ),
    pytest.param(lambda: _mut(valid_generic, image_url=IMAGE_OK, image_shape="oval"), id="image_shape_not_in_enum"),
    pytest.param(
        lambda: _mut(valid_generic, image_url=IMAGE_OK, image_thumbhash="A" * (IMAGE_THUMBHASH_MAX + 1)),
        id="image_thumbhash_too_long",
    ),
    pytest.param(
        lambda: _mut(valid_generic, image_url=IMAGE_OK, image_thumbhash="3PcNNYSFeXh_d3el"),
        id="image_thumbhash_urlsafe_alphabet",
    ),
    pytest.param(
        lambda: _mut(valid_generic, image_url=IMAGE_OK, image_thumbhash="3PcNNYSFeXh"),
        id="image_thumbhash_unpadded",
    ),
    # media: its fields are a 422 on every other template, and on media each is bounded.
    pytest.param(lambda: _mut(valid_generic, media_title="Snooze"), id="media_title_on_unsupported_template"),
    pytest.param(lambda: _mut(valid_alert, playback_state="playing"), id="playback_state_on_unsupported_template"),
    pytest.param(
        lambda: _mut(valid_steps, controls={"next": {"url": IMAGE_OK}}), id="controls_on_unsupported_template"
    ),
    pytest.param(lambda: _mut(valid_media, media_title="x" * 129), id="media_title_too_long"),
    pytest.param(lambda: _mut(valid_media, playback_state="rewinding"), id="playback_state_not_in_enum"),
    pytest.param(lambda: _mut(valid_media, position_seconds=-0.5), id="position_negative"),
    pytest.param(lambda: _mut(valid_media, position_seconds=float("nan")), id="position_nan"),
    pytest.param(lambda: _mut(valid_media, duration_seconds=0), id="duration_zero"),
    pytest.param(lambda: _mut(valid_media, duration_seconds=604801), id="duration_over_week"),
    pytest.param(lambda: _mut(valid_media, position_at=0), id="position_at_zero"),
    pytest.param(lambda: _mut(valid_media, position_at=int(time.time()) + 3600), id="position_at_in_future"),
    pytest.param(
        lambda: _mut(valid_media, position_at=int(time.time()) - MEDIA_POSITION_MAX_AGE - 60), id="position_at_stale"
    ),
    pytest.param(lambda: _mut(valid_media, position_at=1.5), id="position_at_float"),
    pytest.param(lambda: _mut(valid_media, volume=1.01), id="volume_over_one"),
    pytest.param(lambda: _mut(valid_media, volume=-0.1), id="volume_negative"),
    pytest.param(lambda: _mut(valid_media, favorite="yes"), id="favorite_not_bool"),
    pytest.param(lambda: _mut(valid_media, controls=[]), id="controls_not_object"),
    pytest.param(lambda: _mut(valid_media, controls=_controls(shuffle={"url": IMAGE_OK})), id="controls_unknown_slot"),
    pytest.param(lambda: _mut(valid_media, controls=_controls(next={"title": "Next"})), id="control_missing_url"),
    pytest.param(
        lambda: _mut(valid_media, controls=_controls(next={"url": IMAGE_OK, "foreground": True})),
        id="http_control_foreground",
    ),
    pytest.param(
        lambda: _mut(valid_media, controls=_controls(stop={"url": "homeassistant://x", "method": "POST"})),
        id="custom_scheme_control_with_method",
    ),
    pytest.param(
        lambda: _mut(valid_media, controls=_controls(extra=[{"url": IMAGE_OK, "icon": "shuffle"}] * 4)),
        id="too_many_extra_controls",
    ),
    pytest.param(lambda: _mut(valid_media, controls=_controls(extra=[{"url": IMAGE_OK}])), id="extra_control_no_icon"),
    pytest.param(lambda: _mut(valid_media, controls=_controls(extra={"url": IMAGE_OK})), id="extra_not_list"),
    # approval: its fields are a 422 on every other template, and on approval each is bounded.
    pytest.param(
        lambda: _mut(valid_generic, options=[{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]),
        id="options_on_unsupported_template",
    ),
    pytest.param(lambda: _mut(valid_alert, source="Home Assistant"), id="source_on_unsupported_template"),
    pytest.param(
        lambda: _mut(valid_steps, details=[{"label": "L", "value": "V"}]), id="details_on_unsupported_template"
    ),
    pytest.param(lambda: _mut(valid_board, on_expire="none"), id="on_expire_on_unsupported_template"),
    pytest.param(
        lambda: _mut(valid_approval, answer={"option": "approve", "at": 1755500000, "by": "user"}),
        id="answer_is_server_owned",
    ),
    pytest.param(lambda: _approval_with(options=_approval_options(1)), id="too_few_options"),
    pytest.param(lambda: _approval_with(options=_approval_options(5)), id="too_many_options"),
    pytest.param(lambda: _approval_with(options={"approve": {"title": "A"}}), id="options_not_list"),
    pytest.param(
        # Python's $ would let the trailing newline through; the server's does not
        lambda: _approval_with(options=[{"id": "approve\n", "title": "A"}, {"id": "b", "title": "B"}]),
        id="option_id_trailing_newline",
    ),
    pytest.param(
        lambda: _approval_with(options=[{"id": "same", "title": "A"}, {"id": "same", "title": "B"}]),
        id="duplicate_option_ids",
    ),
    pytest.param(
        lambda: _approval_with(options=[{"id": "-bad", "title": "A"}, {"id": "ok", "title": "B"}]),
        id="option_id_bad_lead",
    ),
    pytest.param(
        lambda: _approval_with(options=[{"id": "a" * 65, "title": "A"}, {"id": "ok", "title": "B"}]),
        id="option_id_too_long",
    ),
    pytest.param(lambda: _approval_with(options=[{"id": "a"}, {"id": "b", "title": "B"}]), id="option_title_missing"),
    pytest.param(
        lambda: _approval_with(options=[{"id": "a", "title": "x" * 25}, {"id": "b", "title": "B"}]),
        id="option_title_too_long",
    ),
    pytest.param(
        lambda: _approval_with(options=[{"id": "a", "title": "A", "style": "danger"}, {"id": "b", "title": "B"}]),
        id="option_style_not_in_enum",
    ),
    pytest.param(lambda: _approval_with(options=_approval_options(3, icons=False)), id="three_options_need_icons"),
    pytest.param(
        lambda: _approval_with(
            options=[{"id": "a", "title": "A", "url": IMAGE_OK, "foreground": True}, {"id": "b", "title": "B"}]
        ),
        id="http_option_foreground",
    ),
    pytest.param(
        lambda: _approval_with(options=[{"id": "a", "title": "A", "method": "POST"}, {"id": "b", "title": "B"}]),
        id="urlless_option_with_method",
    ),
    pytest.param(
        lambda: _approval_with(
            options=[{"id": "a", "title": "A", "url": "homeassistant://x", "method": "POST"}, {"id": "b", "title": "B"}]
        ),
        id="custom_scheme_option_with_method",
    ),
    pytest.param(lambda: _mut(valid_approval, source="x" * 25), id="source_too_long"),
    pytest.param(lambda: _mut(valid_approval, details=[{"label": "L", "value": "V"}] * 3), id="too_many_details"),
    pytest.param(lambda: _mut(valid_approval, details=[{"label": "", "value": "V"}]), id="detail_label_empty"),
    pytest.param(lambda: _mut(valid_approval, details=[{"label": "x" * 25, "value": "V"}]), id="detail_label_too_long"),
    pytest.param(lambda: _mut(valid_approval, details=[{"label": "L", "value": "x" * 65}]), id="detail_value_too_long"),
    pytest.param(lambda: _mut(valid_approval, details=[{"label": "L"}]), id="detail_value_missing"),
    pytest.param(lambda: _mut(valid_approval, on_expire="missing-option"), id="on_expire_not_a_sent_option"),
    pytest.param(lambda: _mut(valid_approval, on_expire="not a valid id!"), id="on_expire_bad_id"),
    pytest.param(lambda: _mut(valid_approval, end_date=0), id="approval_end_date_zero"),
    pytest.param(lambda: _mut(valid_approval, url_action={"url": IMAGE_OK}), id="url_action_on_approval"),
    pytest.param(lambda: _mut(valid_approval, alarm=True), id="alarm_on_approval"),
    pytest.param(lambda: _mut(valid_approval, snooze_seconds=300), id="snooze_on_approval"),
    pytest.param(lambda: _mut(valid_checklist, items=[]), id="checklist_no_items"),
    pytest.param(
        lambda: _mut(valid_checklist, items=[{"id": f"i{n}", "label": "L"} for n in range(9)]),
        id="checklist_nine_items",
    ),
    pytest.param(
        lambda: _mut(valid_checklist, items=[{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]),
        id="checklist_duplicate_id",
    ),
    pytest.param(lambda: _mut(valid_checklist, items=[{"id": "a" * 17, "label": "A"}]), id="checklist_id_too_long"),
    pytest.param(lambda: _mut(valid_checklist, items=[{"id": "a.b", "label": "A"}]), id="checklist_id_bad_char"),
    pytest.param(lambda: _mut(valid_checklist, items=[{"id": "a", "label": ""}]), id="checklist_label_empty"),
    pytest.param(lambda: _mut(valid_checklist, items=[{"id": "a", "label": "x" * 41}]), id="checklist_label_long"),
    pytest.param(
        lambda: _mut(valid_checklist, items=[{"id": "a", "label": "A", "checked": "yes"}]), id="checklist_checked_str"
    ),
    pytest.param(lambda: _mut(valid_checklist, tick_url="https://api.example.com/t"), id="checklist_sends_tick_url"),
    pytest.param(lambda: _mut(valid_checklist, tiles=[{"label": "L", "value": "V"}]), id="tiles_on_checklist"),
    pytest.param(lambda: _mut(valid_checklist, options=_approval_options(2)), id="approval_options_on_checklist"),
    pytest.param(lambda: _mut(valid_checklist, image_url=IMAGE_OK), id="image_on_checklist"),
    pytest.param(lambda: _mut(valid_checklist, url=IMAGE_OK), id="url_on_checklist"),
    pytest.param(lambda: _mut(valid_checklist, secondary_url=IMAGE_OK), id="secondary_url_on_checklist"),
    pytest.param(lambda: _mut(valid_checklist, url_action={"url": IMAGE_OK}), id="url_action_on_checklist"),
    pytest.param(
        lambda: _mut(valid_checklist, secondary_url_action={"url": IMAGE_OK}), id="secondary_url_action_on_checklist"
    ),
    pytest.param(lambda: _mut(valid_checklist, alarm=True), id="alarm_on_checklist"),
    pytest.param(lambda: _mut(valid_generic, items=[{"id": "a", "label": "A"}]), id="items_off_checklist"),
    pytest.param(lambda: _mut(valid_checklist, auto_end="no"), id="checklist_auto_end_str"),
    pytest.param(lambda: _mut(valid_generic, auto_end=False), id="auto_end_off_checklist"),
    pytest.param(lambda: _rm(valid_code, "code"), id="code_missing"),
    pytest.param(lambda: _mut(valid_code, code=""), id="code_empty"),
    pytest.param(lambda: _mut(valid_code, code=482913), id="code_not_a_string"),
    pytest.param(lambda: _mut(valid_code, code="x" * 17), id="code_too_long"),
    pytest.param(lambda: _mut(valid_code, code="482\n913"), id="code_newline"),
    pytest.param(lambda: _mut(valid_code, code="482\u2029913"), id="code_paragraph_separator"),
    pytest.param(lambda: _mut(valid_code, qr="\u00e9" * 43), id="qr_over_84_bytes"),
    pytest.param(lambda: _mut(valid_code, sensitive="yes"), id="sensitive_str"),
    pytest.param(lambda: _mut(valid_code, end_date=0), id="code_end_date_zero"),
    pytest.param(lambda: _mut(valid_code, state="482 913"), id="code_sends_state"),
    pytest.param(lambda: _mut(valid_code, progress=0.0), id="code_sends_progress"),
    pytest.param(lambda: _mut(valid_code, start_date=int(time.time())), id="code_sends_start_date"),
    pytest.param(lambda: _mut(valid_code, live_progress=True), id="code_sends_live_progress"),
    pytest.param(lambda: _mut(valid_code, url_action={"url": IMAGE_OK}), id="url_action_on_code"),
    # A null for a refused key is still a key the server is asked about.
    pytest.param(lambda: _mut(valid_code, secondary_url_action=None), id="null_secondary_url_action_on_code"),
    pytest.param(lambda: _mut(valid_code, url=IMAGE_OK), id="url_on_code"),
    pytest.param(lambda: _mut(valid_code, alarm=True), id="alarm_on_code"),
    pytest.param(lambda: _mut(valid_code, image_url=IMAGE_OK), id="image_on_code"),
    pytest.param(lambda: _mut(valid_code, auto_end=False), id="auto_end_on_code"),
    pytest.param(lambda: _mut(valid_generic, code="1234"), id="code_off_code"),
    pytest.param(lambda: _mut(valid_generic, sensitive=True), id="sensitive_off_code"),
    pytest.param(lambda: _mut(valid_queue, rows=[]), id="queue_no_rows"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"label": f"r{n}"} for n in range(9)]), id="queue_nine_rows"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"status": "done"}]), id="queue_label_missing"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"label": "x" * 41}]), id="queue_label_long"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"label": "A", "status": "running"}]), id="queue_status_unknown"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"label": "A", "progress": 1.5}]), id="queue_row_progress_high"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"label": "A", "progress": float("nan")}]), id="queue_row_nan"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"label": "A", "value": 12}]), id="queue_value_not_a_string"),
    pytest.param(lambda: _mut(valid_queue, rows=[{"label": "A", "value": "x" * 17}]), id="queue_value_long"),
    pytest.param(lambda: _mut(valid_queue, row_progress="dots"), id="queue_row_progress_unknown"),
    pytest.param(lambda: _mut(valid_queue, order="name"), id="queue_order_unknown"),
    pytest.param(lambda: _mut(valid_queue, state="3 of 7"), id="queue_sends_state"),
    pytest.param(lambda: _mut(valid_queue, progress=0.5), id="queue_sends_progress"),
    pytest.param(lambda: _mut(valid_queue, tiles=[{"label": "L", "value": "V"}]), id="tiles_on_queue"),
    pytest.param(lambda: _mut(valid_queue, alarm=True), id="alarm_on_queue"),
    pytest.param(lambda: _mut(valid_queue, items=[{"id": "a", "label": "A"}]), id="items_on_queue"),
    pytest.param(lambda: _mut(valid_checklist, rows=[{"label": "A"}]), id="rows_off_queue"),
    pytest.param(lambda: _mut(valid_generic, order="status"), id="order_off_queue"),
    pytest.param(lambda: _mut(valid_gauge, thresholds=[{"value": float(i)} for i in range(5)]), id="gauge_five_thresh"),
    pytest.param(lambda: _mut(valid_gauge, thresholds=[{"value": "x"}]), id="gauge_threshold_value_nan"),
    pytest.param(
        lambda: _mut(valid_gauge, thresholds=[{"value": 1.0, "label": "x" * 13}]), id="gauge_thresh_label_long"
    ),
]


@pytest.mark.parametrize("builder", _ACTIVITY_INVALID)
def test_invalid_activity_payloads_rejected(builder) -> None:
    with pytest.raises(PushWardContractError):
        assert_valid_activity_content(builder())


def test_valid_gauge_thresholds_pass() -> None:
    """Four marks fit a gauge, and a target outside min..max is accepted (just not drawn)."""
    assert_valid_activity_content(_mut(valid_gauge, thresholds=[{"value": float(v)} for v in (20, 40, 60, 80)]))
    assert_valid_activity_content(_mut(valid_gauge, thresholds=[{"value": 150.0, "label": "Target", "color": "red"}]))


def test_valid_code_and_queue_edge_payloads_pass() -> None:
    """A bare code at the caps, a sensitive one, and a queue update that leaves the rows stored."""
    assert_valid_activity_content({"template": "code", "code": "WDJB MJHT-1234 5", "qr": "\u00e9" * 42})
    assert_valid_activity_content(_mut(valid_code, sensitive=True))
    assert_valid_activity_content({"template": "queue", "order": "sender", "auto_end": True})


def test_valid_image_payloads_pass() -> None:
    """The trio on its two templates, with each shape and with the hash left out."""
    for shape in IMAGE_SHAPES:
        assert_valid_activity_content(_mut(valid_generic, image_url=IMAGE_OK, image_shape=shape))
    assert_valid_activity_content(_mut(valid_steps, image_url=IMAGE_OK, image_thumbhash=THUMBHASH_OK))
    # A URL on its own is complete: the server reads an absent shape as square, and
    # the hash is an optional fallback, not a requirement.
    assert_valid_activity_content(_mut(valid_generic, image_url=IMAGE_OK))
    # Empty strings are how a stored-but-unset config comes through; they are not a
    # trio "present", so they must not trip the unsupported-template gate either.
    assert_valid_activity_content(_mut(valid_alert, image_url="", image_shape="", image_thumbhash=""))


def test_valid_media_payloads_pass() -> None:
    """Media edge shapes the server accepts: bare card, radio (no duration), custom-scheme
    control with foreground, and an image on the media template."""
    assert_valid_activity_content({"template": "media", "progress": 0.0})
    assert_valid_activity_content(_rm(valid_media, "duration_seconds", "position_at", "volume", "favorite"))
    for state in ("playing", "paused", "stopped", "buffering"):
        assert_valid_activity_content(_mut(valid_media, playback_state=state))
    # foreground is only refused on http(s) controls; a deep link opens that app anyway.
    assert_valid_activity_content(
        _mut(valid_media, controls=_controls(favorite={"url": "spotify://track/1", "foreground": True}))
    )
    assert_valid_activity_content(_mut(valid_media, controls={}))
    assert_valid_activity_content(_mut(valid_media, image_shape="circle"))
    # {"stop": null} is the merge-layer way to drop a slot; the contract reads it as absent.
    assert_valid_activity_content(_mut(valid_media, controls=_controls(stop=None)))


def test_valid_approval_payloads_pass() -> None:
    """Approval edge shapes the server accepts: a bare update frame (the stored
    options survive the merge and re-sending them would clear the recorded answer),
    two title-only buttons, four icon-only buttons, a deep-link option with
    foreground, on_expire set to "none" (no default option), an options-less on_expire whose
    end_date pairing only the merged content can settle, and [] as the wholesale
    details-clearing form (absent for the off-template leak check too)."""
    assert_valid_activity_content({"template": "approval", "progress": 0.0})
    assert_valid_activity_content(_rm(valid_approval, "on_expire", "end_date", "source", "details"))
    assert_valid_activity_content(_approval_with(options=[{"id": "yes", "title": "Yes"}, {"id": "no", "title": "No"}]))
    assert_valid_activity_content(_approval_with(options=_approval_options(4)))
    # foreground is only refused on http(s) options; a deep link opens that app anyway.
    assert_valid_activity_content(
        _approval_with(
            options=[{"id": "a", "title": "A", "url": "myapp://open", "foreground": True}, {"id": "b", "title": "B"}]
        )
    )
    assert_valid_activity_content(_mut(valid_approval, on_expire="none"))
    # Without options the merge may inherit the stored deadline; the pairing is
    # the server's call on the merged content, so it passes here.
    assert_valid_activity_content(_rm(valid_approval, "end_date", "options"))
    # on_expire with options but no end_date: even a new round may inherit the
    # stored deadline, so the pairing is the server's call alone
    assert_valid_activity_content(_rm(valid_approval, "end_date"))
    # [] clears details wholesale, and empty collections read as absent even on
    # templates with no approval fields, matching the server's length-based checks.
    assert_valid_activity_content(_mut(valid_approval, details=[]))
    assert_valid_activity_content(_mut(valid_generic, options=[], details=[]))


def test_valid_live_progress_payloads_pass() -> None:
    now = int(time.time())
    assert_valid_activity_content(_mut(valid_generic, live_progress=True, end_date=now + 600))
    assert_valid_activity_content(_mut(valid_steps, live_progress=True, start_date=now, end_date=now + 600))
    # Explicitly off needs no window: that is how a mid-run update stops the animation.
    assert_valid_activity_content(_mut(valid_steps, live_progress=False))


# --- widgets: valid payloads pass ------------------------------------------


@pytest.mark.parametrize(
    "content,template",
    [
        ({"value": 42.0}, "value"),
        ({}, "value"),  # value is optional for the value template
        ({"value": 0.65}, "progress"),
        ({"value": 50.0, "min_value": 0.0, "max_value": 100.0}, "gauge"),
        ({"severity": "warning", "label": "Armed"}, "status"),
        ({"stat_rows": [{"label": "Temp", "value": "21.4", "unit": "°C"}]}, "stat_list"),
        ({"value": 1.0, "severity": None, "trend": None}, "value"),  # null == absent (no annotation)
        ({"value": 12.0, "points": [10.0, 11.0, 12.0]}, "trend"),
        ({"value": 12.0, "points": [10.0, 12.0], "min_value": 0.0, "max_value": 20.0}, "trend"),
        ({"end_date": _iso(hours=2), "expired_text": "Out now"}, "countdown"),
        ({"start_date": _iso(hours=-1), "end_date": _iso(hours=2)}, "progress"),
        ({"devices": [{"name": "Phone", "level": 64.0, "charging": True}]}, "battery"),
        (
            {
                "periods": [
                    {"start": _iso(hours=1), "value": 0.4, "level": "low"},
                    {"start": _iso(hours=2), "value": 0.9, "level": "high"},
                ]
            },
            "schedule",
        ),
        ({"flow": {"inputs": [{"rate": 3200.0}], "storage": {"rate": -450.0, "level": 72.0}}}, "flow"),
        ({"value": 1.0, "subtitle_timer": {"date": _iso(minutes=30), "style": "relative"}}, "value"),
        ({"cells": [None] * 6 + [3.5], "value": 3.5, "label": "Steps", "unit": "steps"}, "heatmap"),
        ({"cells": [1.0] * 153 + [None], "value": None, "min_value": 0.0, "max_value": 5.0}, "heatmap"),
        (
            {"stat_rows": [{"label": "Next", "value": "18:00", "timer": {"date": _iso(hours=3)}}]},
            "stat_list",
        ),
        ({"stat_rows": [{"label": "Encode", "value": "45 %", "progress": 0.45}]}, "stat_list"),
        (
            {"severity": "warning", "checks": [{"label": "x" * 32, "severity": s} for s in _CHECK_SEVERITIES * 5]},
            "status",
        ),
        ({"checks": None}, "status"),  # null clears on PATCH
        ({"value": 0.5, "segments": 2}, "progress"),
        ({"value": 50.0, "min_value": 0.0, "max_value": 100.0, "segments": 10}, "gauge"),
        ({"value": 1.0, "segments": None}, "value"),  # null clears on PATCH, the template move included
    ],
    ids=[
        "value",
        "value_empty",
        "progress",
        "gauge",
        "status",
        "stat_list",
        "null_severity_trend",
        "trend",
        "trend_bounded",
        "countdown",
        "progress_date_window",
        "battery",
        "schedule",
        "flow",
        "subtitle_timer",
        "heatmap_one_week",
        "heatmap_22_weeks_today_empty",
        "stat_row_timer",
        "stat_row_progress",
        "status_20_checks",
        "checks_null",
        "progress_segments",
        "gauge_segments",
        "segments_null_off_template",
    ],
)
def test_valid_widget_payloads_pass(content, template) -> None:
    assert_valid_widget_content(content, template)


# --- widgets: violations are rejected --------------------------------------

_CHECK = {"label": "Front door", "severity": "success"}

# One literal timestamp reused, so the two periods really do collide.
_SAME_START = _iso(hours=1)

_WIDGET_INVALID = [
    pytest.param({}, "progress", id="progress_missing_value"),
    pytest.param({"value": 1.5}, "progress", id="progress_value_above_1"),
    pytest.param({"value": 50.0, "min_value": 0.0}, "gauge", id="gauge_missing_max"),
    pytest.param({"value": 50.0, "min_value": 100.0, "max_value": 0.0}, "gauge", id="gauge_min_gt_max"),
    pytest.param({"value": 500.0, "min_value": 0.0, "max_value": 100.0}, "gauge", id="gauge_value_out_of_range"),
    pytest.param({"stat_rows": []}, "stat_list", id="stat_list_empty"),
    pytest.param(
        {"stat_rows": [{"label": f"r{i}", "value": "1"} for i in range(7)]}, "stat_list", id="stat_list_too_many"
    ),
    pytest.param({"stat_rows": [{"label": "", "value": "1"}]}, "stat_list", id="stat_list_empty_label"),
    pytest.param({"stat_rows": [{"label": "x" * 33, "value": "1"}]}, "stat_list", id="stat_list_label_too_long"),
    pytest.param({"value": 1.0, "severity": "bogus"}, "value", id="bad_severity"),
    pytest.param({"value": 1.0, "trend": "sideways"}, "value", id="bad_trend"),
    pytest.param({"value": 1.0, "accent_color": "chartreuse"}, "value", id="bad_colour"),
    pytest.param({"value": -0.1}, "progress", id="progress_value_below_0"),
    pytest.param({"value": float("inf")}, "value", id="value_widget_not_finite"),
    pytest.param({"value": 1.0, "icon": "x" * 129}, "value", id="widget_icon_too_long"),
    pytest.param({"value": 1.0, "label": "x" * 257}, "value", id="widget_label_too_long"),
    pytest.param({"value": 1.0, "subtitle": "x" * 257}, "value", id="widget_subtitle_too_long"),
    pytest.param({"value": 1.0, "unit": "x" * 33}, "value", id="widget_unit_too_long"),
    pytest.param({"stat_rows": [{"label": "L", "value": ""}]}, "stat_list", id="stat_row_empty_value"),
    pytest.param({"stat_rows": [{"label": "L", "value": "x" * 33}]}, "stat_list", id="stat_row_value_too_long"),
    pytest.param({"stat_rows": [{"label": "L", "value": "1", "unit": "x" * 17}]}, "stat_list", id="stat_row_unit_long"),
    pytest.param({}, "bogus", id="widget_bad_template"),
    pytest.param(["x"], "value", id="widget_content_not_dict"),
    # --- 1.6 templates ---
    pytest.param({"points": [1.0, 2.0]}, "trend", id="trend_missing_value"),
    pytest.param({"value": 1.0}, "trend", id="trend_missing_points"),
    pytest.param({"value": 1.0, "points": [1.0]}, "trend", id="trend_one_point"),
    pytest.param({"value": 1.0, "points": [float(i) for i in range(49)]}, "trend", id="trend_too_many_points"),
    pytest.param({"value": 1.0, "points": [1.0, float("nan")]}, "trend", id="trend_point_not_finite"),
    pytest.param(
        {"value": 1.0, "points": [1.0, 2.0], "min_value": 9.0, "max_value": 1.0}, "trend", id="trend_min_ge_max"
    ),
    pytest.param({}, "countdown", id="countdown_missing_end_date"),
    pytest.param({"end_date": "not-a-date"}, "countdown", id="countdown_unparseable_date"),
    pytest.param({"end_date": _iso(days=800)}, "countdown", id="countdown_beyond_horizon"),
    pytest.param({"end_date": "1999-06-01T00:00:00+00:00"}, "countdown", id="countdown_below_floor"),
    pytest.param({"end_date": _iso(hours=1), "start_date": _iso(hours=5)}, "countdown", id="countdown_start_after_end"),
    pytest.param({"end_date": _iso(hours=2), "expired_text": "x" * 65}, "countdown", id="countdown_expired_too_long"),
    pytest.param({"devices": []}, "battery", id="battery_no_devices"),
    pytest.param({"devices": [{"level": 50.0}]}, "battery", id="battery_missing_name"),
    pytest.param({"devices": [{"name": "P", "level": None}]}, "battery", id="battery_missing_level"),
    pytest.param({"devices": [{"name": "P", "level": 140.0}]}, "battery", id="battery_level_out_of_range"),
    pytest.param({"devices": [{"name": "x" * 33, "level": 1.0}]}, "battery", id="battery_name_too_long"),
    pytest.param({"devices": [{"name": "P", "level": 1.0, "icon": "x" * 129}]}, "battery", id="battery_icon_long"),
    pytest.param({"devices": [{"name": "P", "level": 1.0, "color": "chartreuse"}]}, "battery", id="battery_bad_color"),
    pytest.param({"devices": [{"name": f"d{i}", "level": 1.0} for i in range(9)]}, "battery", id="battery_too_many"),
    pytest.param({"periods": []}, "schedule", id="schedule_no_periods"),
    pytest.param({"periods": [{"start": _iso(hours=1)}]}, "schedule", id="schedule_missing_value"),
    pytest.param(
        {"periods": [{"start": _iso(hours=2), "value": 1.0}, {"start": _iso(hours=1), "value": 2.0}]},
        "schedule",
        id="schedule_not_increasing",
    ),
    pytest.param(
        {"periods": [{"start": _SAME_START, "value": 1.0}, {"start": _SAME_START, "value": 2.0}]},
        "schedule",
        id="schedule_duplicate_start",
    ),
    pytest.param(
        {"periods": [{"start": _iso(hours=1), "value": 1.0, "level": "urgent"}]}, "schedule", id="schedule_bad_level"
    ),
    pytest.param(
        {"periods": [{"start": _iso(hours=i), "value": 1.0} for i in range(1, 51)]},
        "schedule",
        id="schedule_too_many",
    ),
    pytest.param({"flow": {}}, "flow", id="flow_no_slots"),
    pytest.param({"flow": {"output": {"total": 1.0}}}, "flow", id="flow_missing_rate"),
    pytest.param({"flow": {"output": {"rate": 1.0, "total": -1.0}}}, "flow", id="flow_negative_total"),
    pytest.param({"flow": {"storage": {"rate": 1.0, "level": 140.0}}}, "flow", id="flow_level_out_of_range"),
    pytest.param({"flow": {"inputs": [{"rate": float(i)} for i in range(4)]}}, "flow", id="flow_too_many_inputs"),
    pytest.param({"flow": {"output": {"rate": 1.0, "name": "x" * 33}}}, "flow", id="flow_name_too_long"),
    pytest.param({"value": 1.0, "subtitle_timer": {"date": "nope"}}, "value", id="timer_bad_date"),
    pytest.param(
        {"value": 1.0, "subtitle_timer": {"date": _iso(hours=1), "style": "ticking"}}, "value", id="timer_bad_style"
    ),
    pytest.param(
        {"stat_rows": [{"label": "L", "value": "1", "timer": {"date": _iso(days=900)}}]},
        "stat_list",
        id="stat_row_timer_beyond_horizon",
    ),
    # Collection rules run for EVERY template, not just the one that renders them:
    # a PATCH replaces arrays wholesale, so a half-built element still gets stored.
    pytest.param({"value": 1.0, "devices": [{"level": 1.0}]}, "value", id="collections_checked_off_template"),
    pytest.param({}, "heatmap", id="heatmap_missing_cells"),
    pytest.param({"cells": [None] * 7}, "heatmap", id="heatmap_only_nulls"),
    pytest.param({"cells": [1.0] * 6}, "heatmap", id="heatmap_six_cells"),
    pytest.param({"cells": [1.0] * 155}, "heatmap", id="heatmap_155_cells"),
    pytest.param({"cells": [1.0] * 6 + [float("nan")]}, "heatmap", id="heatmap_cell_not_finite"),
    pytest.param({"cells": [1.0] * 6 + ["2"]}, "heatmap", id="heatmap_cell_string"),
    pytest.param({"cells": [1.0] * 7, "min_value": 5.0, "max_value": 5.0}, "heatmap", id="heatmap_min_eq_max"),
    pytest.param({"cells": [1.0] * 7, "value": float("inf")}, "heatmap", id="heatmap_value_not_finite"),
    pytest.param({"value": 1.0, "cells": [1.0] * 3}, "value", id="cells_checked_off_template"),
    # --- TASK-91: checks (status) and segments (progress, gauge), stat row progress ---
    pytest.param({"value": 1.0, "checks": [_CHECK]}, "value", id="checks_off_status"),
    pytest.param({"checks": []}, "status", id="checks_empty"),
    pytest.param({"checks": [_CHECK] * 21}, "status", id="checks_too_many"),
    pytest.param({"checks": [{"severity": "success"}]}, "status", id="check_missing_label"),
    pytest.param({"checks": [{"label": "  ", "severity": "success"}]}, "status", id="check_blank_label"),
    pytest.param({"checks": [{"label": "x" * 33, "severity": "success"}]}, "status", id="check_label_too_long"),
    pytest.param({"checks": [{"label": "Door"}]}, "status", id="check_missing_severity"),
    pytest.param({"checks": [{"label": "Door", "severity": ""}]}, "status", id="check_empty_severity"),
    pytest.param({"checks": [{"label": "Door", "severity": "Warning"}]}, "status", id="check_severity_case"),
    pytest.param({"checks": [{"label": "Door", "severity": "ok"}]}, "status", id="check_severity_unknown"),
    pytest.param({"checks": [{**_CHECK, "icon": "door"}]}, "status", id="check_unknown_field"),
    pytest.param({"value": 0.5, "segments": 1}, "progress", id="segments_below_2"),
    pytest.param({"value": 0.5, "segments": 11}, "progress", id="segments_above_10"),
    pytest.param({"value": 0.5, "segments": 4.0}, "progress", id="segments_float"),
    pytest.param({"value": 0.5, "segments": True}, "progress", id="segments_bool"),
    pytest.param({"segments": 4}, "status", id="segments_off_template"),
    pytest.param(
        {"stat_rows": [{"label": "L", "value": "1", "progress": 1.5}]}, "stat_list", id="stat_row_progress_1_5"
    ),
    pytest.param(
        {"stat_rows": [{"label": "L", "value": "1", "progress": float("nan")}]}, "stat_list", id="stat_row_progress_nan"
    ),
]


@pytest.mark.parametrize("content,template", _WIDGET_INVALID)
def test_invalid_widget_payloads_rejected(content, template) -> None:
    with pytest.raises(PushWardContractError):
        assert_valid_widget_content(content, template)


def test_widget_look_constants_match_the_contract() -> None:
    assert (WIDGET_STYLES, WIDGET_DENSITIES, WIDGET_SIZES) == (_WIDGET_STYLES, _WIDGET_DENSITIES, _WIDGET_SIZES)


@pytest.mark.parametrize("template", WIDGET_TEMPLATES)
def test_every_template_takes_every_style(template) -> None:
    for style in WIDGET_STYLES:
        _check_widget_looks({"style": style, "style_by_size": dict.fromkeys(WIDGET_SIZES, style)}, template, "widget")


def test_widget_looks_clear_and_case() -> None:
    # null, "" and {} are the clear on PATCH and nothing on POST, on any template; case is folded.
    for template in ("value", "stat_list"):
        _check_widget_looks(
            {"style": None, "style_by_size": None, "density": None, "density_by_size": None}, template, "widget"
        )
        _check_widget_looks({"style": "", "style_by_size": {}, "density": "", "density_by_size": {}}, template, "w")
    folded = {
        "style": "Bold",
        "style_by_size": {"Large": "CLASSIC"},
        "density": "Compact",
        "density_by_size": {"SMALL": "auto"},
    }
    _check_widget_looks(folded, "stat_list", "widget")


def test_density_is_stat_list_only() -> None:
    _check_widget_looks({"density": "compact", "density_by_size": {"lock_screen": "comfortable"}}, "stat_list", "w")
    with pytest.raises(PushWardContractError, match='density is only available for template "stat_list", not "value"'):
        _check_widget_looks({"density": "auto"}, "value", "widget")
    with pytest.raises(PushWardContractError, match='density_by_size is only available for template "stat_list"'):
        _check_widget_looks({"density_by_size": {"small": "auto"}}, "gauge", "widget")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ({"style": "fancy"}, 'style must be one of standard, bold, classic, got "fancy"'),
        ({"style": 7}, "style must be a string, got int"),
        ({"style_by_size": ["bold"]}, "style_by_size must be an object, got list"),
        (
            {"style_by_size": {"Watch": "bold"}},
            'style_by_size key must be one of small, medium, large, lock_screen, got "watch"',
        ),
        ({"style_by_size": {"small": "huge"}}, "style_by_size.small must be one of standard, bold, classic"),
        ({"style_by_size": {"small": "bold", "SMALL": "bold"}}, "style_by_size names small twice"),
        ({"density": "tight"}, 'density must be one of auto, compact, comfortable, got "tight"'),
        ({"density_by_size": {"medium": "dense"}}, "density_by_size.medium must be one of auto, compact, comfortable"),
    ],
)
def test_widget_looks_rejected(content, message) -> None:
    with pytest.raises(PushWardContractError, match=re.escape(message)):
        assert_valid_widget_content(
            {"stat_rows": [{"label": "Users", "value": "42"}], **content}, "stat_list", where="widget"
        )


# --- sound & priority ------------------------------------------------------


@pytest.mark.parametrize("sound", ["", None, "default", "chime", "success"])
def test_valid_sounds_pass(sound) -> None:
    assert_valid_sound(sound)


@pytest.mark.parametrize("sound", ["meow", "DEFAULT", "siren"])
def test_invalid_sounds_rejected(sound) -> None:
    with pytest.raises(PushWardContractError):
        assert_valid_sound(sound)


@pytest.mark.parametrize("priority", [0, 1, 5, 10])
def test_valid_priorities_pass(priority) -> None:
    assert_valid_priority(priority)


@pytest.mark.parametrize("priority", [-1, 11, 1.5, True, False])
def test_invalid_priorities_rejected(priority) -> None:
    with pytest.raises(PushWardContractError):
        assert_valid_priority(priority)


# --- boundary payloads that the relaxed/tightened caps must accept ----------


def test_max_length_completion_message_passes() -> None:
    """A 1024-char completion message is valid (regression: the cap was wrongly 512)."""
    assert_valid_activity_content(_mut(valid_countdown, completion_message="x" * 1024))


def test_max_total_steps_passes() -> None:
    """total_steps at the documented ceiling is accepted; one over is rejected."""
    assert_valid_activity_content(_mut(valid_steps, total_steps=64, current_step=64))


# --- targeted matches: a rejection must fire for the RIGHT reason -----------


def test_rejections_pin_the_offending_rule() -> None:
    with pytest.raises(PushWardContractError, match="total_steps must be"):
        assert_valid_activity_content(_mut(valid_steps, total_steps=65))
    with pytest.raises(PushWardContractError, match="warning_threshold"):
        assert_valid_activity_content(_mut(valid_countdown, warning_threshold=99999))
    with pytest.raises(PushWardContractError, match="snooze_seconds"):
        assert_valid_activity_content(_mut(valid_countdown, snooze_seconds=30))
    with pytest.raises(PushWardContractError, match="priority"):
        assert_valid_priority(True)


# --- notifications -----------------------------------------------------------------

ENVELOPE = "pw1.0a1b2c3d." + "A" * 40
LINK = {"id": "open", "title": "Open", "url": "https://example.com"}


def valid_receipt(**overrides) -> dict:
    return {
        "notification_id": 991,
        "status": "active",
        "repeat_seconds": 60,
        "expires_at": "2026-10-07T13:00:00Z",
        "repeats_sent": 0,
        "tags": ["garage"],
        "created_at": "2026-10-07T12:00:00Z",
        **overrides,
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "t", "body": "b"},
        {"title": "t" * 256, "subtitle": "s" * 256, "body": "b" * 4096, "push": True},
        {"encrypted": ENVELOPE, "push": True, "level": "active"},
        {"encrypted": ENVELOPE, "title": "", "body": ""},
        {"title": "t", "body": "b", "acknowledge": {}},
        {
            "title": "t",
            "body": "b",
            "acknowledge": {"repeat_seconds": 30, "expire_seconds": 10800, "action_title": "a" * 64},
            "tags": [f"t{i}" for i in range(10)],
            "callback_url": "https://hooks.example.com/pushward",
        },
        {"title": "t", "body": "b", "acknowledge": {"repeat_seconds": 3600, "expire_seconds": 60}},
        {"title": "t", "body": "b", "acknowledge": {}, "actions": [LINK] * 9},
        {"title": "t", "body": "b", "acknowledge": {}, "actions": [LINK] * 9 + [{"id": "ok", "title": "OK"}]},
        {"encrypted": ENVELOPE, "acknowledge": {}, "callback_url": "https://8.8.8.8/hook"},
        {"title": "t", "body": "b", "snooze": [15, 60]},
        {"title": "t", "body": "b", "snooze": [1, 720, 1440], "actions": [LINK] * 7},
        {"title": "t", "body": "b", "url": "https://example.com", "open_url_on_tap": True},
        {"encrypted": ENVELOPE, "open_url_on_tap": True},
        {"title": "t", "body": "b", "open_url_on_tap": False},
    ],
)
def test_valid_notification_requests_pass(payload) -> None:
    assert_valid_notification_request(payload)


@pytest.mark.parametrize(
    ("payload", "rule"),
    [
        ({"body": "b"}, "title is required"),
        ({"title": "t", "body": ""}, "body is required"),
        ({"title": "t" * 257, "body": "b"}, "title must be at most"),
        ({"title": "t", "body": "b", "level": "loud"}, "level"),
        ({"encrypted": "pw1.0A1B2C3D." + "A" * 40}, "pw1 envelope"),
        ({"encrypted": "pw1.0a1b2c3d." + "A" * 3060}, "pw1 envelope"),
        ({"encrypted": ENVELOPE, "title": "t"}, "title must not be sent next to encrypted"),
        ({"encrypted": ENVELOPE, "url": "https://example.com"}, "url must not be sent next to encrypted"),
        ({"title": "t", "body": "b", "tags": ["x"]}, "require acknowledge"),
        ({"title": "t", "body": "b", "callback_url": "https://hooks.example.com"}, "require acknowledge"),
        ({"title": "t", "body": "b", "acknowledge": True}, "acknowledge must be an object"),
        ({"title": "t", "body": "b", "acknowledge": {"repeat": 60}}, "unknown fields"),
        ({"title": "t", "body": "b", "acknowledge": {"repeat_seconds": 29}}, "repeat_seconds"),
        ({"title": "t", "body": "b", "acknowledge": {"repeat_seconds": 3601}}, "repeat_seconds"),
        ({"title": "t", "body": "b", "acknowledge": {"expire_seconds": 59}}, "expire_seconds"),
        ({"title": "t", "body": "b", "acknowledge": {"expire_seconds": 10801}}, "expire_seconds"),
        ({"title": "t", "body": "b", "acknowledge": {"repeat_seconds": True}}, "repeat_seconds"),
        ({"title": "t", "body": "b", "acknowledge": {"action_title": ""}}, "action_title"),
        ({"title": "t", "body": "b", "acknowledge": {"action_title": "a" * 65}}, "action_title"),
        ({"title": "t", "body": "b", "acknowledge": {}, "push": False}, "requires push"),
        ({"title": "t", "body": "b", "acknowledge": {}, "level": "passive"}, "level passive"),
        ({"title": "t", "body": "b", "acknowledge": {}, "actions": [{"id": "pw_ack", "title": "x"}]}, "reserved"),
        ({"title": "t", "body": "b", "acknowledge": {}, "actions": [LINK] * 10}, "no room"),
        ({"title": "t", "body": "b", "acknowledge": {}, "tags": [f"t{i}" for i in range(11)]}, "at most 10"),
        ({"title": "t", "body": "b", "acknowledge": {}, "tags": ["two words"]}, "printable ASCII"),
        ({"title": "t", "body": "b", "acknowledge": {}, "tags": ["x" * 65]}, "printable ASCII"),
        ({"title": "t", "body": "b", "acknowledge": {}, "callback_url": "http://hooks.example.com"}, "https"),
        ({"title": "t", "body": "b", "acknowledge": {}, "callback_url": "https://u:p@example.com"}, "credentials"),
        ({"title": "t", "body": "b", "acknowledge": {}, "callback_url": "https://192.168.1.2/hook"}, "non-public"),
        ({"title": "t", "body": "b", "acknowledge": {}, "callback_url": "https://[::ffff:10.0.0.1]/"}, "non-public"),
        ({"title": "t", "body": "b", "acknowledge": {}, "callback_url": "https://ha.local/hook"}, "is local"),
        ({"title": "t", "body": "b", "acknowledge": {}, "callback_url": "https://homeassistant/hook"}, "is local"),
        ({"title": "t", "body": "b", "snooze": []}, "1-3 durations"),
        ({"title": "t", "body": "b", "snooze": [5, 10, 15, 30]}, "1-3 durations"),
        ({"title": "t", "body": "b", "snooze": [0]}, "distinct ints"),
        ({"title": "t", "body": "b", "snooze": [1441]}, "distinct ints"),
        ({"title": "t", "body": "b", "snooze": [15, 15]}, "distinct ints"),
        ({"title": "t", "body": "b", "snooze": ["15"]}, "distinct ints"),
        ({"title": "t", "body": "b", "snooze": [15], "acknowledge": {}}, "acknowledge"),
        ({"title": "t", "body": "b", "snooze": [5, 10], "actions": [LINK] * 9}, "exceed 10"),
        ({"title": "t", "body": "b", "open_url_on_tap": True}, "requires url"),
        ({"title": "t", "body": "b", "url": "https://example.com", "open_url_on_tap": "yes"}, "must be a boolean"),
    ],
)
def test_invalid_notification_requests_rejected(payload, rule) -> None:
    with pytest.raises(PushWardContractError, match=rule):
        assert_valid_notification_request(payload)


@pytest.mark.parametrize(
    "receipt",
    [
        valid_receipt(),
        valid_receipt(
            status="acknowledged",
            acknowledged_at="2026-10-07T12:01:00Z",
            acknowledged_by="5b0c6c1e-8d0f-4a59-9a63-0b8f2d3c4e5f",
            acknowledged_by_device="iPhone",
            action_id="pw_ack",
            last_delivered_at="2026-10-07T12:00:01Z",
            callback={
                "status": "delivered",
                "attempts": 1,
                "delivered_at": "2026-10-07T12:01:02Z",
                "last_status_code": 200,
            },
        ),
        valid_receipt(status="canceled", canceled_at="2026-10-07T12:05:00Z", cancel_reason="tag"),
        valid_receipt(status="expired", repeats_sent=50, callback={"status": "failed", "attempts": 7}),
    ],
)
def test_valid_notification_receipts_pass(receipt) -> None:
    assert_valid_notification_receipt(receipt)


@pytest.mark.parametrize(
    ("receipt", "rule"),
    [
        (valid_receipt(status="done"), "status"),
        (valid_receipt(notification_id="991"), "notification_id"),
        (valid_receipt(repeats_sent=-1), "repeats_sent"),
        (valid_receipt(expires_at="tomorrow"), "expires_at"),
        (valid_receipt(created_at=None), "created_at is required"),
        (valid_receipt(status="acknowledged"), "acknowledged_at"),
        (valid_receipt(status="canceled", canceled_at="2026-10-07T12:05:00Z"), "cancel_reason"),
        (valid_receipt(status="canceled", canceled_at="2026-10-07T12:05:00Z", cancel_reason="user"), "cancel_reason"),
        (valid_receipt(callback={"status": "sent", "attempts": 1}), "callback.status"),
        (valid_receipt(callback={"status": "pending"}), "callback.attempts"),
    ],
)
def test_invalid_notification_receipts_rejected(receipt, rule) -> None:
    with pytest.raises(PushWardContractError, match=rule):
        assert_valid_notification_receipt(receipt)


def test_receipts_canceled_response() -> None:
    assert_valid_receipts_canceled({"canceled": 0})
    assert_valid_receipts_canceled({"canceled": 3})
    for bad in ({}, {"canceled": -1}, {"canceled": True}, {"canceled": "2"}, []):
        with pytest.raises(PushWardContractError):
            assert_valid_receipts_canceled(bad)


_ANSWER = {
    "notification_id": 42,
    "status": "answered",
    "action_id": "close",
    "text": "in 5 min",
    "answered_at": "2026-11-01T18:00:00Z",
    "collapse_id": "garage",
    "thread_id": "house",
}


def test_answer_feed_shape() -> None:
    assert_valid_answer_feed({"items": [], "cursor": "57"})
    assert_valid_answer_feed({"items": [_ANSWER, {"notification_id": 7, "status": "answered"}], "cursor": "58"})
    for bad in (
        {"items": []},
        {"items": [], "cursor": ""},
        {"items": [{**_ANSWER, "status": "pending"}], "cursor": "58"},
        {"items": [{**_ANSWER, "notification_id": "42"}], "cursor": "58"},
        {"items": [{**_ANSWER, "answered_at": "now"}], "cursor": "58"},
        {"items": [{**_ANSWER, "title": "Close"}], "cursor": "58"},
    ):
        with pytest.raises(PushWardContractError):
            assert_valid_answer_feed(bad)


def test_retract_request_and_response() -> None:
    assert_valid_retract_request({"collapse_id": "garage-door"})
    assert_valid_retract_request({"collapse_id": "x" * 64})
    for bad in ({}, {"collapse_id": ""}, {"collapse_id": "x" * 65}, {"collapse_id": "a", "org_id": "b"}):
        with pytest.raises(PushWardContractError):
            assert_valid_retract_request(bad)
    assert_valid_retract_response({"devices": 0})
    for bad in ({}, {"devices": -1}, {"devices": True}):
        with pytest.raises(PushWardContractError):
            assert_valid_retract_response(bad)
