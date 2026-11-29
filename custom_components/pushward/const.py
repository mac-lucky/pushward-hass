"""Constants for the PushWard integration."""

import base64
import binascii
import ipaddress
import re
from typing import NamedTuple
from urllib.parse import ParseResult, urlparse

import voluptuous as vol

DOMAIN = "pushward"
SUBENTRY_TYPE_ENTITY = "tracked_entity"
SUBENTRY_TYPE_WIDGET = "tracked_widget"
SUBENTRY_TYPE_TODO = "tracked_todo"

CONF_SERVER_URL = "server_url"
CONF_INTEGRATION_KEY = "integration_key"
# Entry option: the end-to-end encryption key (64 lowercase hex), absent when off.
CONF_E2E_KEY = "e2e_key"

# Per-entity config keys
CONF_ENTITY_ID = "entity_id"
CONF_SLUG = "slug"
CONF_ACTIVITY_NAME = "activity_name"
CONF_ICON = "icon"
CONF_PRIORITY = "priority"
CONF_TEMPLATE = "template"
CONF_START_STATES = "start_states"
CONF_END_STATES = "end_states"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_PROGRESS_ATTRIBUTE = "progress_attribute"
CONF_REMAINING_TIME_ATTR = "remaining_time_attribute"
# Templates the server accepts live_progress on (pushward-server Content.Validate).
# Both derive the window from a remaining-time source, so the config flow must offer
# one for every template listed here.
LIVE_PROGRESS_TEMPLATES = ("generic", "steps")
# Opt-in for the templates above: with a remaining-time source, interpolate the
# progress bar toward 1.0 by end_date and show a counting-down ETA (server field
# live_progress). On steps it fills the current step, not the whole run.
CONF_LIVE_PROGRESS = "live_progress"
# Templates that have an image slot (pushward-server Content.SupportsImage). The
# server REJECTS the trio on every other template rather than ignoring it, so both
# the config flow and the update schemas have to gate on this list or the push 422s.
IMAGE_TEMPLATES = ("generic", "steps", "media")
# Optional artwork shown beside the icon on the templates above.
#
# image_url is fetched BY THE DEVICE, never by the server, and iOS refuses private
# ranges: a LAN or Tailscale host silently renders nothing on the phone. Home
# Assistant, on the other hand, sits inside that network, which is exactly why
# computing image_thumbhash here is worth the round trip. The thumbhash is a ~25 byte
# ThumbHash carried inline in the activity, so it renders whatever the URL does.
CONF_IMAGE_URL = "image_url"
CONF_IMAGE_SHAPE = "image_shape"
CONF_IMAGE_THUMBHASH = "image_thumbhash"
# Frame for the image slot; the server reads an omitted shape as square.
IMAGE_SHAPES = ("poster", "square", "circle")
DEFAULT_IMAGE_SHAPE = "square"
CONF_ACCENT_COLOR = "accent_color"
CONF_TOTAL_STEPS = "total_steps"
CONF_CURRENT_STEP_ATTR = "current_step_attribute"
CONF_SEVERITY = "severity"
CONF_SEVERITY_LABEL = "severity_label"
CONF_COMPACT_LABEL = "compact_label"
CONF_COMPACT_TRAILING_LABEL = "compact_trailing_label"
CONF_COMPACT_TRAILING_ICON = "compact_trailing_icon"
CONF_SUBTITLE_ATTRIBUTE = "subtitle_attribute"
CONF_STATE_LABELS = "state_labels"
CONF_ENDED_TTL = "ended_ttl"
CONF_STALE_TTL = "stale_ttl"
CONF_DISMISSAL_TTL = "dismissal_ttl"
CONF_COMPLETION_MESSAGE = "completion_message"
CONF_URL = "url"
CONF_SECONDARY_URL = "secondary_url"
CONF_URL_FOREGROUND = "url_foreground"
CONF_URL_TITLE = "url_title"
CONF_SECONDARY_URL_FOREGROUND = "secondary_url_foreground"
CONF_SECONDARY_URL_TITLE = "secondary_url_title"
CONF_TAP_ACTION_URL = "tap_action_url"
CONF_TAP_ACTION_FOREGROUND = "tap_action_foreground"
CONF_ICON_ATTRIBUTE = "icon_attribute"
CONF_ACCENT_COLOR_ATTRIBUTE = "accent_color_attribute"
CONF_VALUE_ATTRIBUTE = "value_attribute"
CONF_MIN_VALUE = "min_value"
CONF_MAX_VALUE = "max_value"
CONF_UNIT = "unit"
CONF_SERIES = "series"
# Timeline template: bind SEPARATE entities as named series (each its own line),
# alongside or instead of the CONF_SERIES attribute map. Stored as a list of
# series dicts ({label, entity_id, attribute?}) with the label frozen at config
# time (the server merges series by label); the config flow edits them as a
# comma-separated `[Label=]entity_id[:attribute]` string (mirrors board tiles).
CONF_SERIES_ENTITIES = "series_entities"
# Companion-attribute key inside a stored series-entity / log-column row dict (read a
# named attribute of the row's entity rather than its state). Shared by both editors.
CONF_SERIES_ATTRIBUTE = "attribute"
# Timeline template: label of the series whose value drives the headline number
# and the compact high/low range on iOS. Empty = auto (the tracked entity's own
# series when one exists, else the first configured series entity).
CONF_PRIMARY_SERIES = "primary_series"
CONF_SCALE = "scale"
CONF_DECIMALS = "decimals"
CONF_SMOOTHING = "smoothing"
CONF_THRESHOLDS = "thresholds"
CONF_HISTORY_PERIOD = "history_period"
CONF_SOUND = "sound"
CONF_WARNING_THRESHOLD = "warning_threshold"
CONF_ALARM = "alarm"
CONF_SNOOZE_SECONDS = "snooze_seconds"
CONF_STEP_LABELS = "step_labels"
CONF_STEP_ROWS = "step_rows"
# Steps template: per-step relative width (positive numbers) and per-step color.
# Both are positional and must carry exactly total_steps entries or the server
# 400s; an empty step_colors entry falls back to accent_color.
CONF_STEP_WEIGHTS = "step_weights"
CONF_STEP_COLORS = "step_colors"
# Steps template: a form-only key. The config flow edits every step as one row
# ({label, row, weight, color}) in a single editor and decomposes the rows into the
# four stored keys above; nothing persists under CONF_STEPS_EDITOR.
CONF_STEPS_EDITOR = "steps_editor"
CONF_FIRED_AT_ATTRIBUTE = "fired_at_attribute"
CONF_UNITS = "units"
# Board template: 1-4 tiles, each bound to a separate entity. Stored as a list of
# tile dicts ({label, entity_id, value_attribute?, unit?, icon?}); the config flow
# edits them as a comma-separated string (mirrors widget stat_rows).
CONF_TILES = "tiles"
# Per-tile stored keys inside a board tile dict: a named/hex color and a per-tile
# tap-action URL (wrapped into a foreground TapAction at render time).
CONF_TILE_COLOR = "color"
CONF_TILE_URL_ACTION = "url_action"
# Log template: optional attribute supplying the per-line level (info/warn/error).
CONF_LOG_LEVEL_ATTRIBUTE = "log_level_attribute"
# Log template: optional extra columns composed into each line's text. A freeform
# comma-separated string mirroring the board-tile format — each column is
# `[Label=]source[|unit]`, where source is a bare attribute of the tracked entity
# (`brightness`), another entity's state (`binary_sensor.door`), or another
# entity's attribute (`sensor.temp:temperature`). Stored as a list of column dicts
# ({label?, entity_id?, attribute?, unit?}); the config flow edits them as a string.
CONF_LOG_COLUMNS = "log_columns"
# Media template: emit the transport row (previous / play-pause / next / stop /
# volume) as silent webhooks back into Home Assistant. Off means a display-only
# player card.
CONF_MEDIA_CONTROLS = "media_controls"
# Media template: script entity the heart button runs. There is no favorite concept
# in the media_player domain, so the button only appears once one is configured.
CONF_MEDIA_FAVORITE_SCRIPT = "media_favorite_script"
# Media template: per-subentry secret in the control URLs, generated when the
# subentry is created and preserved across reconfigures. It is what authenticates
# the callback - the endpoint cannot require a Home Assistant token, because the
# request comes from the phone with only what the activity payload carried.
CONF_MEDIA_TOKEN = "media_token"
# Approval template: the question card's answer buttons, producer badge and detail
# rows. There is no config-flow editor for these yet (the update_activity_approval
# action is the way to drive the card); the mapper reads them so a future flow
# editor lands on top without touching it.
CONF_APPROVAL_OPTIONS = "approval_options"
CONF_APPROVAL_DETAILS = "approval_details"
CONF_APPROVAL_SOURCE = "approval_source"
# Checklist template: the rows of the list, read the same way as the approval
# fields above (no config-flow editor, update_activity_checklist drives the card).
CONF_CHECKLIST_ITEMS = "checklist_items"
# Not stored: the manager's entity configs get the owning subentry's id injected at
# load time so a control URL can name the subentry the callback has to look up.
CONF_SUBENTRY_ID = "subentry_id"

# Companion source entities — read a value from a SEPARATE entity instead of an
# attribute of the tracked entity. Empty => use the tracked entity. When set,
# the paired *_attr* key (if any) is read as an attribute of the companion;
# leave the attribute empty to use the companion's own state.
CONF_REMAINING_TIME_ENTITY = "remaining_time_entity"
CONF_PROGRESS_ENTITY = "progress_entity"
CONF_VALUE_ENTITY = "value_entity"
# Gauge template: the target (a thermostat's set point), sent as the one threshold.
CONF_TARGET_ENTITY = "target_entity"
CONF_TARGET_ATTRIBUTE = "target_attribute"
CONF_CURRENT_STEP_ENTITY = "current_step_entity"
CONF_FIRED_AT_ENTITY = "fired_at_entity"
CONF_SUBTITLE_ENTITY = "subtitle_entity"
CONF_BACKGROUND_COLOR = "background_color"
CONF_BACKGROUND_COLOR_ATTRIBUTE = "background_color_attribute"
CONF_TEXT_COLOR = "text_color"
CONF_TEXT_COLOR_ATTRIBUTE = "text_color_attribute"

# Activity content computed on this side into the existing wire fields (state,
# progress, accent_color, icon, subtitle); none of it is a server key.
# State text: a value read like the subtitle source (entity and/or attribute),
# formatted per STATE_TEXT_FORMATS and put into an optional pattern's {value}.
CONF_STATE_TEXT_ENTITY = "state_text_entity"
CONF_STATE_TEXT_ATTRIBUTE = "state_text_attribute"
CONF_STATE_TEXT_FORMAT = "state_text_format"
CONF_STATE_TEXT_PATTERN = "state_text_pattern"
STATE_TEXT_FORMATS = ("auto", "distance_m", "duration_s", "duration_min")
DEFAULT_STATE_TEXT_FORMAT = "auto"
STATE_TEXT_PATTERN_MAX = 64
STATE_TEXT_PLACEHOLDER = "{value}"
# "remaining" reads the progress source as a value falling toward 0 (a distance,
# items left): the bar fills from the largest value seen since the activity started.
CONF_PROGRESS_MODE = "progress_mode"
PROGRESS_MODE_DIRECT = "direct"
PROGRESS_MODE_REMAINING = "remaining"
PROGRESS_MODES = (PROGRESS_MODE_DIRECT, PROGRESS_MODE_REMAINING)
# Accent on a red -> yellow -> green gradient by progress while the activity runs.
CONF_ACCENT_FROM_PROGRESS = "accent_from_progress"
# {state: icon} for the tracked entity, or for CONF_ICON_MAP_ENTITY when set.
CONF_ICON_MAP = "icon_map"
CONF_ICON_MAP_ENTITY = "icon_map_entity"
# Subtitle composed of columns shaped like CONF_LOG_COLUMNS rows, joined like a log line.
CONF_SUBTITLE_COLUMNS = "subtitle_columns"

# Lifecycle conditions on other entities: rows of {entity_id, states}; the activity
# runs only while every row's entity is in one of its states. Stored states are a list.
CONF_RUN_WHILE = "run_while"
CONF_RUN_WHILE_STATES = "states"
RUN_WHILE_MAX = 5
# A start state that matches any state except the end states (and unavailable/unknown).
START_STATE_ANY = "*"
# Calendar subentries saved with this key run on the event's time window instead of
# start/end states; one saved before it existed keeps the state-driven lifecycle.
CONF_CALENDAR_LEAD_MINUTES = "calendar_lead_minutes"
DEFAULT_CALENDAR_LEAD_MINUTES = 30
CALENDAR_LEAD_MINUTES_MAX = 1440
# Subtitle text for the two phases of a calendar window; empty keeps the default subtitle.
CONF_CALENDAR_SUBTITLE_BEFORE = "calendar_subtitle_before"
CONF_CALENDAR_SUBTITLE_DURING = "calendar_subtitle_during"
CALENDAR_SUBTITLE_MAX = 64
# End with a single ENDED push that removes the card at once: no completion frame, no linger.
CONF_REMOVE_ON_END = "remove_on_end"

# Widget-specific config keys
CONF_WIDGET_TEMPLATE = "widget_template"
CONF_WIDGET_NAME = "widget_name"
CONF_WIDGET_TRIGGER_MODE = "widget_trigger_mode"
CONF_WIDGET_POLL_INTERVAL = "widget_poll_interval"
CONF_LABEL = "label"
CONF_LABEL_ATTRIBUTE = "label_attribute"
CONF_STAT_ROWS = "stat_rows"
# Widget progress template: how to read the bound value. The server wants a
# 0.0-1.0 fraction, but plenty of HA sensors report 0-100. Not CONF_SCALE, which
# is the timeline chart's linear/log axis.
CONF_VALUE_SCALE = "value_scale"
# Seconds after the last successful push before iOS renders the widget as stale.
# Setting it also arms the heartbeat in widget_manager (see WIDGET_STALE_AFTER_*).
CONF_WIDGET_STALE_AFTER = "widget_stale_after"
# The look the widget is drawn in (WIDGET_STYLES) and the stat_list row density
# (WIDGET_DENSITIES), each with per-size overrides stored flat as <key>_<size>
# (widget_look_keys). Empty means none is sent, so the pick in the PushWard app
# applies.
CONF_WIDGET_STYLE = "widget_style"
CONF_WIDGET_DENSITY = "widget_density"
# progress and gauge: cut the bar or ring into 2-10 parts. Stored only on those
# two templates, so a move to another one drops it. None = the default look.
CONF_WIDGET_SEGMENTS = "widget_segments"
# status: up to WIDGET_MAX_CHECKS rows ({label?, entity_id}), one mark each.
# Stored only on status.
CONF_STATUS_CHECKS = "status_checks"

# countdown / self-advancing progress: attributes holding the RFC 3339 (or epoch)
# window ends. An empty end-date attribute falls back to the entity's own state,
# and to the per-domain default for timer / calendar entities.
CONF_START_DATE_ATTRIBUTE = "start_date_attribute"
CONF_END_DATE_ATTRIBUTE = "end_date_attribute"
# Text replacing the countdown once end_date passes (server cap 64 runes).
CONF_EXPIRED_TEXT = "expired_text"

# Render the subtitle slot as a self-updating on-device timer. Available on every
# single-entity template; the static subtitle stays as the older-client fallback.
CONF_SUBTITLE_TIMER_ENTITY = "subtitle_timer_entity"
CONF_SUBTITLE_TIMER_ATTRIBUTE = "subtitle_timer_attribute"
CONF_SUBTITLE_TIMER_STYLE = "subtitle_timer_style"

# battery template: up to WIDGET_MAX_BATTERY_DEVICES rows, each bound to a separate
# entity ({name, entity_id, value_attribute?, charging_entity?, icon?, color?}).
CONF_BATTERY_DEVICES = "battery_devices"
# Display name inside a battery-device / flow-node row dict.
CONF_NODE_NAME = "name"
# Per-row binary entity whose "on" state overlays the charging bolt.
CONF_CHARGING_ENTITY = "charging_entity"
# Server-side ordering applied to the devices array before it is stored. Small
# widgets render only the first 2 rows and medium the first 4, so "level_asc"
# is what puts the emptiest devices where they are actually visible. Empty
# keeps the configured row order.
CONF_WIDGET_BATTERY_SORT = "battery_sort"

# schedule template: names of the tracked entity's attributes carrying period
# arrays (Nordpool-style raw_today / raw_tomorrow). Arrays are concatenated in the
# order listed, then sorted by start.
CONF_SCHEDULE_ATTRIBUTES = "schedule_attributes"
# Keys read out of each period dict inside those arrays.
CONF_SCHEDULE_START_KEY = "schedule_start_key"
CONF_SCHEDULE_VALUE_KEY = "schedule_value_key"
DEFAULT_SCHEDULE_START_KEY = "start"
DEFAULT_SCHEDULE_VALUE_KEY = "value"
# Optional band thresholds: <= low_max is "low", >= high_min is "high", the rest
# "medium". Leave both empty to let iOS derive bands from the posted range.
CONF_SCHEDULE_LOW_MAX = "schedule_low_max"
CONF_SCHEDULE_HIGH_MIN = "schedule_high_min"

# flow template: one row per node ({slot, name?, entity_id, value_attribute?,
# total_entity?, level_entity?, icon?, color?}).
CONF_FLOW_NODES = "flow_nodes"
CONF_FLOW_SLOT = "slot"
# Per-row companion entities for a flow node's cumulative total and fill level.
CONF_TOTAL_ENTITY = "total_entity"
CONF_LEVEL_ENTITY = "level_entity"

# heatmap template: how many weeks of daily cells to send, and which daily
# statistic fills a cell (see HEATMAP_AGGREGATES).
CONF_HEATMAP_WEEKS = "heatmap_weeks"
CONF_HEATMAP_AGGREGATE = "heatmap_aggregate"

# Defaults
DEFAULT_SERVER_URL = "https://api.pushward.app"
APP_STORE_URL = "https://apps.apple.com/app/id6759689999"
PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.maclucky.pushward"
# Learn more on the quota repair: the plans, whichever store the phone subscribes through.
PRICING_URL = "https://pushward.app/pricing"
DEFAULT_PRIORITY = 1
DEFAULT_UPDATE_INTERVAL = 5
DEFAULT_TOTAL_STEPS = 1
DEFAULT_SEVERITY = "info"
DEFAULT_MIN_VALUE = 0.0
DEFAULT_MAX_VALUE = 100.0
DEFAULT_SCALE = "linear"
DEFAULT_VALUE_SCALE = "auto"
DEFAULT_DECIMALS = 1
DEFAULT_HISTORY_PERIOD = 0
DEFAULT_TAP_ACTION_FOREGROUND = True
DEFAULT_MEDIA_CONTROLS = True

# Validation ranges
PRIORITY_MIN = 0
PRIORITY_MAX = 10
TOTAL_STEPS_MAX = 64  # server MaxTotalSteps
# Steps template per-step bounds (mirror pushward-server/internal/model/activity.go):
# each step_labels entry is capped at STEP_LABEL_MAX runes and each step_rows entry
# must fall in [STEP_ROW_MIN, STEP_ROW_MAX] or the server 400s the whole steps push.
STEP_LABEL_MAX = 32
STEP_ROW_MIN = 1
STEP_ROW_MAX = 10
UPDATE_INTERVAL_MIN = 1
WARNING_THRESHOLD_MAX = 86400  # 24 h
SNOOZE_SECONDS_MIN = 60
SNOOZE_SECONDS_MAX = 3600
# Countdown clock (mirror pushward-server/internal/model/activity.go). Direction
# "up" counts up from start_date with no end at all, so the fields that only make
# sense against an end are refused on it; goal is the up clock's optional target
# and the server refuses it on a down clock.
COUNTDOWN_DIRECTION_DOWN = "down"
COUNTDOWN_DIRECTION_UP = "up"
COUNTDOWN_DIRECTIONS = (COUNTDOWN_DIRECTION_DOWN, COUNTDOWN_DIRECTION_UP)
COUNTDOWN_DOWN_ONLY_FIELDS = (
    "end_date",
    "duration",
    "warning_threshold",
    "alarm",
    "snooze_seconds",
    "completion_message",
)
# Mirrors the server's dismissal_ttl bound (0 = remove on end, 14400 = the iOS 4h ceiling).
DISMISSAL_TTL_MIN = 0
DISMISSAL_TTL_MAX = 14400
# Mirrors the server's ended_ttl / stale_ttl bounds (services.yaml declares the same).
ACTIVITY_TTL_MIN = 1
ACTIVITY_TTL_MAX = 2592000  # 30 d
# Timeline back-history window (minutes) the UI offers when seeding the sparkline
# on start. Matches the recorder's default 10-day retention (purge_keep_days),
# which is a floor: the nightly purge anchors its cutoff to the last run, so the
# DB always holds at least this many days and a full 10-day window seeds out of
# the box. Real depth is shorter only if the user lowered purge_keep_days or
# excluded the entity, in which case the seed just comes back with fewer points.
HISTORY_PERIOD_MAX = 14400  # 10 d
# Per-series seed points are downsampled to at most this many before sending,
# keeping the full time span. Mirrors the server's own per-series cap of 300 points.
HISTORY_SEED_MAX = 300

# Free-text input length caps.
MAX_TEXT_LEN = 255
MAX_LONG_TEXT_LEN = 1024
MAX_URL_LEN = 2048
MAX_SLUG_LEN = 128
# Optional alert badge-text override; mirrors the server's 40-rune cap. Sized
# from the alert Lock Screen header, the one slot with no lineLimit and no scale
# floor - it clipped near 45 on an iPhone 17, less on a narrower one.
MAX_SEVERITY_LABEL_LEN = 40
# Optional text for the Dynamic Island compact leading ear, shown instead of the
# icon. Mirrors the server's 4-rune cap; the ear is ~52pt wide.
MAX_COMPACT_LABEL_LEN = 4
# Text or icon for the trailing ear, replacing that template's own atom there (the
# step counter, the timer); the label wins when both are set. Mirrors the server's
# 4-rune label cap, and the icon takes the activity icon's 128 (some SF Symbol
# names run past 64).
MAX_COMPACT_TRAILING_LABEL_LEN = 4
MAX_COMPACT_TRAILING_ICON_LEN = 128
# The activity icon's own cap (server icon field).
MAX_ICON_LEN = 128
# Every SF Symbol and mdi name fits this set, and the server refuses anything else,
# which keeps the 128-rune cap a byte bound in the push payload. \Z for the same
# trailing-newline reason as APPROVAL_OPTION_ID_PATTERN.
COMPACT_TRAILING_ICON_PATTERN = r"^[A-Za-z0-9._:-]+\Z"
MAX_TAP_ACTION_TITLE_LEN = 64
MAX_TAP_ACTION_ICON_LEN = 64
MAX_TAP_ACTION_BODY_LEN = 1024  # server maxTapActionBodyRunes
MAX_TAP_ACTION_HEADERS_LEN = 1024  # server maxTapActionHeadersBytes (sum of name+value byte lengths)
# Reply-with-text placeholder / send-button label caps; mirror the server's 64.
MAX_TEXT_INPUT_LABEL_LEN = 64
# Gauge/timeline display-unit cap (mirrors the server's activity unit length).
ACTIVITY_UNIT_MAX = 32
# Image trio caps. The server aliases maxImageURLRunes to its tap-action URL cap, so
# the alias here is the same deliberate one, not two limits that merely coincide.
# A real ThumbHash is 25-27 bytes -> 36 base64 chars; 64 is the server's headroom.
IMAGE_URL_MAX = MAX_URL_LEN
IMAGE_THUMBHASH_MAX = 64

# Tap-action / action-button HTTP routing — mirrors pushward-server action_validation.go.
# method/headers/body are only valid on http(s) URLs; custom-scheme URLs (homeassistant://,
# youtube://, …) are tap targets only.
TAP_ACTION_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD")
# Schemes the server rejects outright for any URL (XSS / local-file vectors).
DANGEROUS_URL_SCHEMES = frozenset({"javascript", "data", "file", "vbscript"})

# Activity wire-format states (must match pushward-server enum).
ACTIVITY_STATE_ONGOING = "ongoing"
ACTIVITY_STATE_ENDED = "ended"
ACTIVITY_STATES = [ACTIVITY_STATE_ONGOING, ACTIVITY_STATE_ENDED]

# Alert severities
SEVERITIES = ["critical", "warning", "info"]

# Notification interruption levels (server enum). services.yaml offers all four; on
# Android, critical needs Do Not Disturb access granted in the PushWard app.
NOTIFICATION_LEVELS = ["passive", "active", "time-sensitive", "critical"]

# GET /notifications/scheduled?status= filter values. "scheduled" (the server
# default) also covers ones being sent right now; canceled ones stay readable for
# 24 hours, sent and failed ones for 7 days.
SCHEDULED_NOTIFICATION_STATUSES = ["scheduled", "sent", "failed", "canceled", "all"]
# Page size and page cap for list_scheduled_notifications (server max limit 100).
SCHEDULED_LIST_PAGE_SIZE = 100
SCHEDULED_LIST_MAX_PAGES = 10

# Recurrence bounds (server model.Recurrence): cron is at most 128 chars, count 1-1000.
RECURRENCE_CRON_MAX_LEN = 128
RECURRENCE_MAX_COUNT = 1000

# Acknowledged notifications (send_notification acknowledge): the push repeats
# until an action without a url is tapped, it expires or it is canceled. Bounds
# mirror the server's request validation.
ACK_REPEAT_SECONDS_MIN = 30
ACK_REPEAT_SECONDS_MAX = 3600
ACK_EXPIRE_SECONDS_MIN = 60
ACK_EXPIRE_SECONDS_MAX = 10800
ACK_ACTION_TITLE_MAX = 64
# The Acknowledge button the server adds when no action can be answered; a
# caller's action may not take its id.
ACK_ACTION_ID = "pw_ack"
NOTIFICATION_ACTIONS_MAX = 10
NOTIFICATION_TAGS_MAX = 10
NOTIFICATION_TAG_MAX_LEN = 64

# get_notification_answer: the server holds one GET /notifications/answers/{id}
# for at most 25s (under the 30s gateway timeout); 20 leaves margin. The service
# keeps asking until the answer lands or its timeout passes, so a person can take
# hours to tap. The server allows 4 concurrent waits per user across every client
# of the account (Hermes, MCP, ...), so one install holds at most 2 (the service
# and the to-do Done watch share them) and reads without waiting when both are
# busy, or for a while after the server says the waits are used up.
ANSWER_LONG_POLL_SECONDS = 20
ANSWER_REQUEST_MARGIN_SECONDS = 10
ANSWER_MAX_CONCURRENT_WAITS = 2
ANSWER_MIN_POLL_INTERVAL = 2  # seconds between polls that came back early
ANSWER_PLAIN_POLL_INTERVAL = 15  # seconds between reads that did not hold a wait
ANSWER_PLAIN_AFTER_WAIT_LIMIT_SECONDS = 60  # plain reads only, after a 429 on a wait
ANSWER_FAILURE_BUDGET = 5  # consecutive transient failures (5xx, connection) before giving up
ANSWER_DEFAULT_TIMEOUT = 300
ANSWER_MAX_TIMEOUT = 86400
ANSWER_STATUS_ANSWERED = "answered"
ANSWER_STATUS_PENDING = "pending"

# The answer stream (GET /notifications/answers): one long-poll per entry, held
# only while something it sent can still be answered, firing
# EVENT_NOTIFICATION_ACTION for each answer. Its waits have their own server
# budget, separate from the per-notification ones above, so it takes no local
# wait slot. "Pending" is an answerable send from the last 7 days that has no
# answer yet; at most ANSWER_STREAM_PENDING_MAX are kept, the oldest dropped.
# Schedules are capped apart, at ANSWER_STREAM_SCHEDULES_MAX (the server keeps 25
# live per account), so they never push out a pending send.
EVENT_NOTIFICATION_ACTION = f"{DOMAIN}_notification_action"
ANSWER_STREAM_WAIT_SECONDS = 25
ANSWER_STREAM_PAGE_LIMIT = 100
ANSWER_STREAM_PENDING_DAYS = 7
ANSWER_STREAM_PENDING_MAX = 200
ANSWER_STREAM_SCHEDULES_MAX = 50
ANSWER_STREAM_BACKOFF_BASE_SECONDS = 2
ANSWER_STREAM_BACKOFF_MAX_SECONDS = 300
# The narrowest spread of the backoff jitter, so installs that lost the same server
# (a replica restarting) do not all come back within the same second.
ANSWER_STREAM_MIN_JITTER_SECONDS = 4
# A wait that came back early with nothing (a replica shutting its waits down) is
# followed by a random pause of up to this long before the next one.
ANSWER_STREAM_EARLY_RETURN_JITTER_SECONDS = 3
# After a 429 on a wait the stream reads without waiting for
# ANSWER_PLAIN_AFTER_WAIT_LIMIT_SECONDS, twice as long after each further 429 on a
# wait, up to this; a wait that goes through resets it.
ANSWER_STREAM_PLAIN_MAX_SECONDS = 600
# A scheduled send has no notification id until it goes out: its schedule is read
# this long after each send comes due (the server's sweep needs a moment), and
# again every ANSWER_STREAM_SCHEDULE_RETRY_SECONDS while it is still being sent.
ANSWER_STREAM_SCHEDULE_FIRST_READ_SECONDS = 10
ANSWER_STREAM_SCHEDULE_RETRY_SECONDS = 60
# An answer read late (the stream was off, or Home Assistant down) fires only when
# it was given within ANSWER_STREAM_FRESH_SECONDS, or within
# ANSWER_STREAM_AWAITED_MAX_AGE_SECONDS to a send still waited for: after a long
# outage a tap from yesterday must not close the garage now.
ANSWER_STREAM_FRESH_SECONDS = 600
ANSWER_STREAM_AWAITED_MAX_AGE_SECONDS = 3600
# The event's `late` is true for an answer given more than this long before it fired.
ANSWER_STREAM_LATE_SECONDS = 120
# The ids of this many of the latest answers are kept, so a schedule read as sent
# after its answer was already read is not waited for.
ANSWER_STREAM_ANSWERED_MAX = 200
CURSOR_INVALID_CODE = "cursor.invalid"

# snooze on send_notification: 1-3 distinct durations in minutes, never with
# acknowledge, and together with the actions at most NOTIFICATION_ACTIONS_MAX
# buttons.
SNOOZE_MAX = 3
SNOOZE_MINUTES_MIN = 1
SNOOZE_MINUTES_MAX = 1440

RETRACT_COLLAPSE_ID_MAX = 64

# Mutes (/app/mutes). "*" mutes everything except critical alerts; any other target
# is a notification source or activity slug, matched exactly.
MUTE_TARGET_ALL = "*"
MUTE_TARGET_MAX = 128
MUTE_LABEL_MAX = 100
MUTE_APPLIES_TO = ["notifications", "activities", "both"]
MUTE_MODES = ["silent", "off"]

# Tracked to-do lists (tracked_todo subentries): each open item with a due date
# gets a PushWard scheduled notification. The entity is CONF_ENTITY_ID.
CONF_TODO_OFFSET_MINUTES = "offset_minutes"
CONF_TODO_ALL_DAY_TIME = "all_day_time"
CONF_TODO_LEVEL = "notification_level"
CONF_TODO_DONE_BUTTON = "done_button"
CONF_TODO_RETRACT = "retract_when_done"
CONF_TODO_MAX_SCHEDULED = "max_scheduled"
DEFAULT_TODO_OFFSET_MINUTES = 0
DEFAULT_TODO_ALL_DAY_TIME = "09:00:00"
DEFAULT_TODO_LEVEL = "active"
DEFAULT_TODO_DONE_BUTTON = True
DEFAULT_TODO_RETRACT = False
DEFAULT_TODO_MAX_SCHEDULED = 10
# Levels the to-do list form offers (critical needs a volume and the entitlement).
TODO_LEVELS = ["passive", "active", "time-sensitive"]
TODO_OFFSET_MAX_MINUTES = 7 * 24 * 60
# Pending schedules are capped at 25 per account, shared with every other client.
TODO_MAX_SCHEDULED_LIMIT = 25
# The server accepts send_at at most 365 days ahead; the margin keeps a reminder
# computed a moment before the request inside it. Later items are picked up by
# the hourly reconcile once they come into range.
TODO_SCHEDULE_HORIZON_DAYS = 365
TODO_SCHEDULE_HORIZON_MARGIN_MINUTES = 60
# A reminder whose time has passed goes out this many seconds from now, as long as
# its item is less than TODO_LATE_GRACE_MINUTES past due (a lead time reaching into
# the past, or an item held back by the cap until the ones before it went out).
TODO_NEAR_DUE_DELAY_SECONDS = 60
# A little longer than the hourly full pass, so an item held back until then is not lost.
TODO_LATE_GRACE_MINUTES = 90
# A list is reconciled again this long after its earliest pending reminder's time,
# to mark it sent (and start watching its Done button) and to fill its slot.
TODO_SEND_RECHECK_SECONDS = 10
TODO_RECONCILE_INTERVAL_MINUTES = 60
TODO_RECONCILE_DEBOUNCE_SECONDS = 2
# Server caps the whole push at 4 KB; the item text is cut well below that.
TODO_TITLE_MAX = 200
TODO_BODY_MAX = 1000
# metadata keys tagging the schedules a tracked list made, so a list can find
# its own schedules on the server (the subentry id, and the item uid).
TODO_METADATA_LIST = "ha_todo_list"
TODO_METADATA_UID = "ha_todo_uid"
TODO_DONE_ACTION_ID = "done"
# Done-button answers: watched for this long after the reminder is sent. For the
# first TODO_WATCH_ACTIVE_MINUTES after a send the watcher keeps a long-poll open
# (one at a time, rotating over every watched reminder); after that it reads
# without waiting every TODO_WATCH_IDLE_SECONDS.
TODO_WATCH_HOURS = 24
TODO_WATCH_ACTIVE_MINUTES = 60
TODO_WATCH_IDLE_SECONDS = 300
TODO_WATCH_ERROR_BACKOFF_SECONDS = 60
# A reminder whose answer the answer stream reads still gets one plain read of
# its own in the last this-many minutes of its watch, in case the stream missed it.
TODO_WATCH_FINAL_READ_MINUTES = 30

# Templates offered by the tracked-entity config flow (each has a mapper).
TEMPLATES = ["generic", "countdown", "alert", "steps", "gauge", "timeline", "board", "log", "media"]
# Templates with an update_activity_<template> action: every template the flow
# offers, plus approval, checklist, code and queue, which are service-only (like
# media once was) until the flow grows an editor for them - a flow-created approval
# config could not name its answer buttons, so every create would 422.
SERVICE_TEMPLATES = (*TEMPLATES, "approval", "checklist", "code", "queue")
# Template names the server accepts as input for another one. The docs call the
# countdown template "Timer"; stored rows and pushes keep saying "countdown".
TEMPLATE_ALIASES = {"timer": "countdown"}

# Media template caps (mirror pushward-server/internal/model/activity.go).
# media_title is the big line of the player card (the activity name is the source
# device, subtitle the artist/show). position_seconds is the playhead sampled at
# position_at (unix seconds; the server stamps now when it is omitted) and the
# device ticks the bar forward from there while playback_state is playing.
MEDIA_TITLE_MAX = 128
MEDIA_DURATION_MAX = 604800  # 7 d
MEDIA_EXTRA_CONTROLS_MAX = 3
# How stale a position_at may be before the server rejects it (12 h). A paused
# player keeps reporting the moment its playhead last moved, so an old anchor is
# normal and has to be dropped here rather than 422 the whole push.
MEDIA_POSITION_MAX_AGE = 43200
PLAYBACK_STATES = ("playing", "paused", "stopped", "buffering")
# Fixed transport slots of `controls`, in wire order. Each is a tap action; an
# http(s) control is always a silent webhook (the server rejects foreground and
# defaults the method to POST). play/pause are the split alternative to play_pause:
# the device picks by playback_state and falls back to play_pause.
MEDIA_CONTROL_SLOTS = (
    "previous",
    "play_pause",
    "play",
    "pause",
    "next",
    "stop",
    "favorite",
    "volume_down",
    "volume_up",
)

# Approval template caps (mirror pushward-server/internal/model/activity.go).
# The question is the activity's `state` text; `options` are the 2-4 answer
# buttons. An option with an http(s) url is always a silent webhook (the server
# rejects foreground and fills an empty method to POST, exactly like the media
# controls); an option WITHOUT a url gets a server-signed answer URL instead: the
# first tap is recorded in the server-owned `answer` field, pushed to every
# device, and the activity ends shortly after. Re-sending `options` starts a new
# round (the stored answer is cleared), and `answer` itself must never be sent.
APPROVAL_OPTIONS_MIN = 2
APPROVAL_OPTIONS_MAX = 4
APPROVAL_OPTION_TITLE_MAX = 24
APPROVAL_OPTION_STYLES = ("primary", "secondary", "destructive")
# Same shape as an activity slug: leading alphanumeric, then [a-zA-Z0-9_-], 64 max.
# \Z, not $: Python's $ also matches before a trailing newline, the server's
# (Go RE2) does not - "approve\n" must fail here the way it fails there.
APPROVAL_OPTION_ID_PATTERN = r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z"
APPROVAL_SOURCE_MAX = 24
APPROVAL_DETAILS_MAX = 2
APPROVAL_DETAIL_LABEL_MAX = 24
APPROVAL_DETAIL_VALUE_MAX = 64

# Checklist template caps (mirror the server's limits).
# `items` replace wholesale on update, like board tiles. An item whose `checked`
# is left out keeps the value the server stored (a tick made on a phone) while the
# activity is ongoing; an update that brings an ended one back to ongoing starts it
# unticked. An explicit true/false sets it. The server fills `progress` and the `state` text
# ("3 of 8") itself for older app builds, and `tick_url` is server-owned.
CHECKLIST_ITEMS_MIN = 1
CHECKLIST_ITEMS_MAX = 8
CHECKLIST_ITEM_LABEL_MAX = 40
# \Z, not $, for the same reason as APPROVAL_OPTION_ID_PATTERN.
CHECKLIST_ITEM_ID_PATTERN = r"^[A-Za-z0-9_-]{1,16}\Z"

# Code template caps (mirror the server's limits). `code` is one line of 1-16
# characters (runes); `qr` is counted in UTF-8 bytes. The server fills `state`
# (the code, or the subtitle else the name when `sensitive`), `progress`,
# `start_date` and `live_progress` for older app builds, and ends the card at
# `end_date` by itself.
CODE_MAX = 16
CODE_QR_MAX_BYTES = 84
# What the server counts as a line break in a code (Go's codeLineBreaks).
CODE_LINE_BREAKS = "\n\r\v\f\x85\u2028\u2029"

# Queue template caps (mirror the server's limits). `rows` replace wholesale on
# update; the server fills `progress` (the mean over the rows) and the `state`
# text ("3 of 7") itself. A row without `status` is active.
QUEUE_ROWS_MIN = 1
QUEUE_ROWS_MAX = 8
QUEUE_ROW_LABEL_MAX = 40
QUEUE_ROW_VALUE_MAX = 16
QUEUE_ROW_STATUSES = ("active", "pending", "done", "failed")
QUEUE_ROW_PROGRESS_STYLES = ("bar", "ring")
QUEUE_ORDERS = ("sender", "status")

# Widget templates (server: pushward-server/internal/model/widget.go)
WIDGET_TEMPLATE_VALUE = "value"
WIDGET_TEMPLATE_PROGRESS = "progress"
WIDGET_TEMPLATE_GAUGE = "gauge"
WIDGET_TEMPLATE_STATUS = "status"
WIDGET_TEMPLATE_STAT_LIST = "stat_list"
WIDGET_TEMPLATE_TREND = "trend"
# NB: the widget "countdown" is a different enum from the activity template of the
# same name (TEMPLATES above). Separate surfaces, separate lists - never merge them.
WIDGET_TEMPLATE_COUNTDOWN = "countdown"
WIDGET_TEMPLATE_BATTERY = "battery"
WIDGET_TEMPLATE_SCHEDULE = "schedule"
WIDGET_TEMPLATE_FLOW = "flow"
WIDGET_TEMPLATE_HEATMAP = "heatmap"
WIDGET_TEMPLATES = [
    WIDGET_TEMPLATE_VALUE,
    WIDGET_TEMPLATE_PROGRESS,
    WIDGET_TEMPLATE_GAUGE,
    WIDGET_TEMPLATE_STATUS,
    WIDGET_TEMPLATE_STAT_LIST,
    WIDGET_TEMPLATE_TREND,
    WIDGET_TEMPLATE_COUNTDOWN,
    WIDGET_TEMPLATE_BATTERY,
    WIDGET_TEMPLATE_SCHEDULE,
    WIDGET_TEMPLATE_FLOW,
    WIDGET_TEMPLATE_HEATMAP,
]

# Widget looks (server widgetStyles), offered on every template, and the stat_list
# row densities (server statListDensities). A value sent here wins over the one
# picked in the app; sending none leaves the choice to the app.
WIDGET_STYLES = ("standard", "bold", "classic")
WIDGET_DENSITIES = ("auto", "compact", "comfortable")
# Keys of style_by_size / density_by_size; lock_screen covers every accessory size.
WIDGET_SIZES = ("small", "medium", "large", "lock_screen")
# Wire field -> (config key, allowed values).
WIDGET_LOOKS: dict[str, tuple[str, tuple[str, ...]]] = {
    "style": (CONF_WIDGET_STYLE, WIDGET_STYLES),
    "density": (CONF_WIDGET_DENSITY, WIDGET_DENSITIES),
}
# The config flow's "not set" choice. Never stored and never sent: an empty
# option key breaks hassfest, so the dropdown needs a real value for it.
WIDGET_LOOK_UNSET = "app"


def widget_looks(template: str | None) -> dict[str, tuple[str, tuple[str, ...]]]:
    """The WIDGET_LOOKS the template takes: density is stat_list only (422 elsewhere)."""
    return {f: v for f, v in WIDGET_LOOKS.items() if f != "density" or template == WIDGET_TEMPLATE_STAT_LIST}


def widget_look_keys(conf: str) -> tuple[str, ...]:
    """conf itself (every size) followed by its per-size config keys."""
    return (conf, *(f"{conf}_{size}" for size in WIDGET_SIZES))


# Templates built from per-row entities instead of one anchoring entity. They
# have no state to read attribute overrides or a subtitle-timer date from, no
# registry icon, and their subscription set comes from the rows. Config flow,
# mapper and manager all branch on this one list.
WIDGET_GROUP_TEMPLATES = (
    WIDGET_TEMPLATE_STAT_LIST,
    WIDGET_TEMPLATE_BATTERY,
    WIDGET_TEMPLATE_FLOW,
)

# Widget trigger modes
WIDGET_TRIGGER_EVENT = "event"
WIDGET_TRIGGER_POLL = "poll"
WIDGET_TRIGGER_MODES = [WIDGET_TRIGGER_EVENT, WIDGET_TRIGGER_POLL]

# Widget poll interval bounds (seconds)
WIDGET_POLL_INTERVAL_MIN = 10
WIDGET_POLL_INTERVAL_MAX = 3600
DEFAULT_WIDGET_POLL_INTERVAL = 60

# Server caps for widget content fields (mirrors widget.go validation).
WIDGET_MAX_STAT_ROWS = 6
WIDGET_STAT_LABEL_MAX = 32
WIDGET_STAT_VALUE_MAX = 32
WIDGET_STAT_UNIT_MAX = 16
WIDGET_UNIT_MAX = 32
WIDGET_LABEL_MAX = 256
WIDGET_SUBTITLE_MAX = 256
WIDGET_NAME_MAX = 256

# Collection caps for the 1.6 templates (mirror widget.go maxTrendPoints,
# maxBatteryDevices, maxSchedulePeriods, maxFlowInputs and the element field tags).
WIDGET_MIN_TREND_POINTS = 2
WIDGET_MAX_TREND_POINTS = 48
WIDGET_MAX_BATTERY_DEVICES = 8
WIDGET_MAX_SCHEDULE_PERIODS = 48
WIDGET_MAX_FLOW_INPUTS = 3
WIDGET_EXPIRED_TEXT_MAX = 64
# Shared by battery devices and flow nodes (server validateNodeChrome).
WIDGET_NODE_NAME_MAX = 32
WIDGET_NODE_ICON_MAX = 128
# status checks and progress/gauge segments (server maxWidgetChecks,
# maxWidgetCheckLabelRunes, min/maxWidgetSegments).
WIDGET_MAX_CHECKS = 20
WIDGET_CHECK_LABEL_MAX = 32
WIDGET_SEGMENTS_MIN = 2
WIDGET_SEGMENTS_MAX = 10

# Battery device ordering. HA stores the fused dropdown value because a selector
# cannot express a key list; widget_mapper assembles the wire shape, an array of
# sort keys (mirror widget.go DeviceSortKey). "" means "keep the configured row
# order", maps to no keys, and is never sent.
WIDGET_BATTERY_SORT_KEYS = {
    "level_asc": [{"field": "level", "direction": "asc"}],
    "level_desc": [{"field": "level", "direction": "desc"}],
}
WIDGET_BATTERY_SORTS = ["", *WIDGET_BATTERY_SORT_KEYS]

# device_sort bounds and vocabulary, for the contract assertions (server
# maxDeviceSortKeys / validDeviceSortFields / validDeviceSortDirections). The
# empty direction is accepted and read as ascending.
WIDGET_MAX_DEVICE_SORT_KEYS = 2
WIDGET_DEVICE_SORT_FIELDS = ["level", "name"]
WIDGET_DEVICE_SORT_DIRECTIONS = ["", "asc", "desc"]

# stale_after bounds (server WidgetStaleAfterMin / WidgetStaleAfterMax). Absent
# means the widget is never demoted to stale.
WIDGET_STALE_AFTER_MIN = 60
WIDGET_STALE_AFTER_MAX = 604800

# Widget date bounds. The floor is absolute (2000-01-01 UTC) exactly as the server
# has it, so an aged start_date never becomes un-patchable. The horizon is the
# server's 366 days minus a day: the server resolves "now" when the request lands,
# so a date computed here at 366d would 422 on any wire delay.
WIDGET_DATE_FLOOR_TS = 946684800
WIDGET_DATE_HORIZON_DAYS = 365

# Self-updating timer styles (server validTimerStyles). "" is a valid wire value
# meaning "timer", but never send it: an empty option key breaks hassfest, so the
# config flow only ever offers the two real styles.
TIMER_STYLE_TIMER = "timer"
TIMER_STYLE_RELATIVE = "relative"
TIMER_STYLES = [TIMER_STYLE_TIMER, TIMER_STYLE_RELATIVE]
DEFAULT_SUBTITLE_TIMER_STYLE = TIMER_STYLE_TIMER

# Optional schedule period band (server validScheduleLevels). Empty = let the
# client derive the band from the posted range.
SCHEDULE_LEVELS = ("low", "medium", "high")

# Flow slots (server WidgetFlow). Inputs is a list (up to WIDGET_MAX_FLOW_INPUTS);
# the other three are single nodes.
FLOW_SLOT_INPUT = "input"
FLOW_SLOT_OUTPUT = "output"
FLOW_SLOT_STORAGE = "storage"
FLOW_SLOT_EXCHANGE = "exchange"
FLOW_SLOTS = [FLOW_SLOT_INPUT, FLOW_SLOT_OUTPUT, FLOW_SLOT_STORAGE, FLOW_SLOT_EXCHANGE]

# In-memory sparkline buffer for the trend template, persisted alongside the diff
# cache. Sampled far denser than the 48 points the server takes so the downsample
# keeps the full window rather than the last few minutes; same size as the
# activity timeline buffer.
WIDGET_TREND_BUFFER_MAX = 300
# Default recorder seed window for a new trend widget (minutes).
DEFAULT_WIDGET_TREND_PERIOD = 1440

# heatmap cells: one per local day, oldest first, within the server's limits of
# 7 to 154 cells, so the flow offers whole weeks from 1 to 22.
WIDGET_MIN_HEATMAP_CELLS = 7
WIDGET_MAX_HEATMAP_CELLS = 154
WIDGET_HEATMAP_WEEKS_MAX = WIDGET_MAX_HEATMAP_CELLS // 7
DEFAULT_HEATMAP_WEEKS = WIDGET_HEATMAP_WEEKS_MAX
# The daily recorder statistic a cell holds: `change` for a total such as energy
# or steps (needs a sum statistic), `mean`/`max`/`min` for a measurement.
HEATMAP_AGGREGATE_CHANGE = "change"
HEATMAP_AGGREGATE_MEAN = "mean"
HEATMAP_AGGREGATES = [HEATMAP_AGGREGATE_CHANGE, HEATMAP_AGGREGATE_MEAN, "max", "min"]
# Minute of every hour the statistics are read again: a few minutes past the hour,
# so the hour that just ended is compiled. The 00:05 read starts the new day's cell.
# Long-term statistics only move at that compile, so a state change never reads
# them; only setup, a manual refresh and the first send after local midnight do.
WIDGET_HEATMAP_REFRESH_MINUTE = 5

# Widget severities (mirrors server validWidgetSeverities)
WIDGET_SEVERITIES = ["", "info", "warning", "critical", "success"]

# How the progress widget reads its bound value. Client-side only -- the server
# always receives the 0.0-1.0 fraction it expects.
VALUE_SCALE_AUTO = "auto"
VALUE_SCALE_FRACTION = "fraction"
VALUE_SCALE_PERCENT = "percent"
VALUE_SCALES = [VALUE_SCALE_AUTO, VALUE_SCALE_FRACTION, VALUE_SCALE_PERCENT]

# How far past 1.0 a value can land and still read as a fraction. A ratio like
# elapsed/total overshoots by rounding noise right as it completes, and reading
# that as a percent would drop a finished bar to nearly empty.
FRACTION_OVERSHOOT_TOLERANCE = 0.05

# Widget trend annotations (mirrors server validWidgetTrends)
WIDGET_TREND_UP = "up"
WIDGET_TREND_DOWN = "down"
WIDGET_TREND_FLAT = "flat"

# Named colors the server accepts (mirrors server-side ValidateColor's
# validNamedColors; must stay in sync with
# pushward-server/internal/model/activity.go). Used for the is_valid_color check in
# content_mapper and as the option set for the named-color dropdowns in the config
# flow (tile color and timeline threshold color).
NAMED_COLORS = (
    "red",
    "orange",
    "yellow",
    "green",
    "blue",
    "purple",
    "pink",
    "indigo",
    "teal",
    "cyan",
    "mint",
    "brown",
)

# Board template caps (mirror pushward-server/internal/model/activity.go).
# A board carries 1-BOARD_MAX_TILES tiles (RFC-7396 atomic replace). Per tile:
# label (required, ≤32), value (string, required, ≤16 — a string so "Open"/"On"/
# numbers all render), unit (≤8), icon (≤128, SF Symbol or mdi:), color (named or
# hex, ValidateColor), trend (up/down/flat), url_action (per-tile TapAction).
BOARD_MAX_TILES = 4
BOARD_TILE_LABEL_MAX = 32
BOARD_TILE_VALUE_MAX = 16
BOARD_TILE_UNIT_MAX = 8
BOARD_TILE_ICON_MAX = 128
# Per-tile trend arrows reuse the widget trend vocabulary (same wire values).
BOARD_TRENDS = (WIDGET_TREND_UP, WIDGET_TREND_DOWN, WIDGET_TREND_FLAT)

# Log template caps (mirror pushward-server/internal/model/activity.go).
# A log carries 1-LOG_MAX_LINES lines (newest-first, atomic replace). Per line:
# text (required, ≤512), at (optional unix timestamp int), level (optional —
# info/warn/error; NB: a different set from the alert template's `severity`).
# `log_backlog` is SERVER-OWNED and must never be sent by this integration.
LOG_MAX_LINES = 20
LOG_LINE_TEXT_MAX = 512
LOG_LEVELS = ("info", "warn", "error")
# Log column composition (client-side only — composed into the single `text`
# string; no server contract change). At most LOG_MAX_COLUMNS columns per line,
# each rendered value capped at LOG_COLUMN_VALUE_MAX and label at LOG_COLUMN_LABEL_MAX.
LOG_MAX_COLUMNS = 6
LOG_COLUMN_VALUE_MAX = 64
LOG_COLUMN_LABEL_MAX = 32

# Timeline template caps (mirror pushward-server/internal/model/activity.go).
# A timeline carries 1-TIMELINE_MAX_SERIES named series, merged by label per
# RFC 7396; each label (a value-map key) is capped at TIMELINE_SERIES_LABEL_MAX runes.
TIMELINE_MAX_SERIES = 10
TIMELINE_SERIES_LABEL_MAX = 32
# Timeline sparkline thresholds: at most THRESHOLDS_MAX reference lines, each with a
# numeric value, an optional color (ValidateColor), and an optional label capped at
# THRESHOLD_LABEL_MAX runes.
THRESHOLDS_MAX = 5
THRESHOLD_LABEL_MAX = 12
# A gauge takes fewer: one in-range threshold is drawn as the target, two or more
# as zone marks.
GAUGE_THRESHOLDS_MAX = 4

# Timeline scales
SCALES = ["linear", "logarithmic"]

# Must stay in sync with server UpdateActivityRequest.sound.
SOUNDS = ("default", "chime", "alert", "success", "warning", "bell", "ding", "buzz", "notification")

# Usage/quota coordinator poll interval (seconds). Usage moves slowly and
# /auth/me is per-IP rate-limited, so poll conservatively.
USAGE_UPDATE_INTERVAL = 900  # 15 min

# /auth/me period-reset timestamp keys. Notifications reset daily on premium
# (the daily key) and monthly on free (the monthly key, used as the fallback).
QUOTA_RESET_KEY = "quota_resets_at"
QUOTA_DAILY_RESET_KEY = "quota_resets_day_at"


class MeteredResource(NamedTuple):
    """A metered account resource tracked for usage-limit repair issues."""

    # The server's quota `kind` (the /auth/me counter name without `_used`); also
    # what a `quota.exceeded` 429 names and what the quota gate is keyed on.
    kind: str
    translation_key: str
    # Preferred /auth/me reset key, falling back to QUOTA_RESET_KEY when absent; None for a
    # month-to-date counter, which resets at the start of the month after quota_period_month.
    reset_key: str | None

    @property
    def used_key(self) -> str:
        return f"{self.kind}_used"

    @property
    def limit_key(self) -> str:
        return f"{self.kind}_limit"


QUOTA_KIND_NOTIFICATIONS = "notifications"
QUOTA_KIND_LIVE_ACTIVITY_UPDATES = "live_activity_updates"
QUOTA_KIND_WIDGET_UPDATES = "widget_updates"
QUOTA_KIND_EMAILS = "emails"


# Metered resources checked for usage-limit repair issues. Mirrors the metered
# keys in USAGE_SENSORS (sensor.py); the drift-guard test keeps the pair in sync.
# Each resource carries its own translation key so the issue text — including
# pluralization — is fully localizable, rather than injecting an English resource
# name as a placeholder (which would arrive untranslated in every locale).
USAGE_LIMIT_RESOURCES = (
    MeteredResource(QUOTA_KIND_NOTIFICATIONS, "usage_limit_notifications", QUOTA_DAILY_RESET_KEY),
    MeteredResource(QUOTA_KIND_LIVE_ACTIVITY_UPDATES, "usage_limit_live_activity", None),
    MeteredResource(QUOTA_KIND_WIDGET_UPDATES, "usage_limit_widgets", None),
    MeteredResource(QUOTA_KIND_EMAILS, "usage_limit_emails", None),
)


def usage_limit_issue_id(entry_id: str, used_key: str) -> str:
    """Stable repair-issue id for a per-entry, per-resource usage limit."""
    return f"usage_limit_{entry_id}_{used_key}"


# API retry
# 6 backoff sleeps between 7 attempts add up to 30.5-61s, long enough to ride out a short server outage
MAX_RETRIES = 7
RETRY_BASE_DELAY = 1  # seconds
RETRY_MAX_DELAY = 30  # seconds
MAX_CONCURRENT_REQUESTS = 5  # max simultaneous API request+retry loops, per lane (background, service)

# Quota gate pause after a `quota.exceeded` 429: until the server's reset_at,
# floored (a reset_at in the past must still pause), with a fallback for a missing
# or implausible reset_at and jitter so installs do not all wake at the same second.
QUOTA_BLOCK_MIN_SECONDS = 60
QUOTA_BLOCK_FALLBACK_SECONDS = 3600
QUOTA_BLOCK_PLAUSIBLE_MAX_SECONDS = 32 * 24 * 3600
QUOTA_RELEASE_JITTER_SECONDS = 60

END_DELAY_SECONDS = 5

# Domain-based defaults for entity configuration
DOMAIN_DEFAULTS: dict[str, dict] = {
    "binary_sensor": {
        "icon": "mdi:toggle-switch-variant",
        "start_states": ["on"],
        "end_states": ["off"],
    },
    "switch": {
        "icon": "mdi:toggle-switch-variant",
        "start_states": ["on"],
        "end_states": ["off"],
    },
    # A thermostat's state is its mode (heat, cool, auto, eco, ...): heating and idle are
    # only the hvac_action attribute, so any mode but off starts it.
    "climate": {
        "icon": "mdi:thermostat",
        "start_states": [START_STATE_ANY],
        "end_states": ["off"],
    },
    "vacuum": {
        "icon": "mdi:robot-vacuum",
        "start_states": ["cleaning"],
        "end_states": ["docked", "idle"],
    },
    "media_player": {
        "icon": "mdi:cast",
        # paused is deliberately in neither list: while the card is up a pause is an
        # update (it keeps showing what is loaded), and while it is down a pause
        # starts nothing.
        "start_states": ["playing", "buffering"],
        "end_states": ["off", "idle", "standby"],
    },
    "lock": {
        "icon": "mdi:lock",
        "start_states": ["unlocked"],
        "end_states": ["locked"],
    },
    "cover": {
        "icon": "mdi:window-open",
        "start_states": ["opening", "closing"],
        "end_states": ["open", "closed"],
    },
    "timer": {
        "icon": "mdi:timer-outline",
        "start_states": ["active"],
        "end_states": ["idle", "paused"],
    },
    "sensor": {
        "icon": "mdi:eye",
        "start_states": [],
        "end_states": [],
    },
    "light": {
        "icon": "mdi:lightbulb",
        "start_states": ["on"],
        "end_states": ["off"],
    },
    "fan": {
        "icon": "mdi:fan",
        "start_states": ["on"],
        "end_states": ["off"],
    },
    "weather": {
        "icon": "mdi:weather-cloudy",
        "start_states": [],
        "end_states": [],
    },
    "update": {
        "icon": "mdi:package-up",
        "start_states": ["on"],
        "end_states": ["off"],
    },
    "water_heater": {
        "icon": "mdi:water-boiler",
        "start_states": [START_STATE_ANY],
        "end_states": ["off"],
    },
    # Away from home: a zone name or not_home both start it, coming home ends it.
    "device_tracker": {
        "icon": "mdi:map-marker-account",
        "start_states": [START_STATE_ANY],
        "end_states": ["home"],
    },
    "person": {
        "icon": "mdi:account-arrow-right",
        "start_states": [START_STATE_ANY],
        "end_states": ["home"],
    },
    # Driven by the event's time window, not by states.
    "calendar": {
        "icon": "mdi:calendar",
        "start_states": [],
        "end_states": [],
    },
}

# Device class → MDI icon mapping (mirrors HA frontend icon tables).
# Modern HA integrations use frontend-only icon translations, so
# state.attributes["icon"] and entity_registry.original_icon are empty.
# This table lets us resolve a sensible icon from the backend.
DEVICE_CLASS_ICONS: dict[str, str] = {
    # binary_sensor device classes (using "on" state icon)
    "binary_sensor.battery": "mdi:battery-alert",
    "binary_sensor.battery_charging": "mdi:battery-charging",
    "binary_sensor.carbon_monoxide": "mdi:smoke-detector-alert",
    "binary_sensor.cold": "mdi:snowflake",
    "binary_sensor.connectivity": "mdi:check-network",
    "binary_sensor.door": "mdi:door-open",
    "binary_sensor.garage_door": "mdi:garage-open",
    "binary_sensor.gas": "mdi:fire-alert",
    "binary_sensor.heat": "mdi:fire",
    "binary_sensor.light": "mdi:brightness-7",
    "binary_sensor.lock": "mdi:lock-open",
    "binary_sensor.moisture": "mdi:water",
    "binary_sensor.motion": "mdi:motion-sensor",
    "binary_sensor.moving": "mdi:motion-sensor",
    "binary_sensor.occupancy": "mdi:home",
    "binary_sensor.opening": "mdi:square-rounded-outline",
    "binary_sensor.plug": "mdi:power-plug",
    "binary_sensor.power": "mdi:power",
    "binary_sensor.presence": "mdi:home",
    "binary_sensor.problem": "mdi:alert-circle",
    "binary_sensor.running": "mdi:play",
    "binary_sensor.safety": "mdi:alert-circle",
    "binary_sensor.smoke": "mdi:smoke-detector-variant-alert",
    "binary_sensor.sound": "mdi:ear-hearing",
    "binary_sensor.tamper": "mdi:alert-circle",
    "binary_sensor.update": "mdi:package-up",
    "binary_sensor.vibration": "mdi:vibrate",
    "binary_sensor.window": "mdi:window-open",
    # sensor device classes
    "sensor.apparent_power": "mdi:flash",
    "sensor.aqi": "mdi:air-filter",
    "sensor.atmospheric_pressure": "mdi:thermometer-lines",
    "sensor.battery": "mdi:battery",
    "sensor.carbon_dioxide": "mdi:molecule-co2",
    "sensor.carbon_monoxide": "mdi:molecule-co",
    "sensor.current": "mdi:current-ac",
    "sensor.data_rate": "mdi:transmission-tower",
    "sensor.data_size": "mdi:database",
    "sensor.date": "mdi:calendar",
    "sensor.distance": "mdi:arrow-left-right",
    "sensor.duration": "mdi:progress-clock",
    "sensor.energy": "mdi:lightning-bolt",
    "sensor.energy_storage": "mdi:battery-plus",
    "sensor.frequency": "mdi:sine-wave",
    "sensor.gas": "mdi:meter-gas",
    "sensor.humidity": "mdi:water-percent",
    "sensor.illuminance": "mdi:brightness-5",
    "sensor.irradiance": "mdi:sun-wireless",
    "sensor.moisture": "mdi:water-percent",
    "sensor.monetary": "mdi:cash",
    "sensor.ph": "mdi:ph",
    "sensor.pm1": "mdi:dots-hexagon",
    "sensor.pm10": "mdi:dots-hexagon",
    "sensor.pm25": "mdi:dots-hexagon",
    "sensor.power": "mdi:flash",
    "sensor.power_factor": "mdi:angle-acute",
    "sensor.precipitation": "mdi:weather-rainy",
    "sensor.precipitation_intensity": "mdi:weather-pouring",
    "sensor.pressure": "mdi:gauge",
    "sensor.reactive_power": "mdi:flash",
    "sensor.signal_strength": "mdi:wifi",
    "sensor.sound_pressure": "mdi:ear-hearing",
    "sensor.speed": "mdi:speedometer",
    "sensor.temperature": "mdi:thermometer",
    "sensor.timestamp": "mdi:clock",
    "sensor.volatile_organic_compounds": "mdi:molecule-co2",
    "sensor.voltage": "mdi:sine-wave",
    "sensor.volume": "mdi:car-coolant-level",
    "sensor.volume_flow_rate": "mdi:waves-arrow-right",
    "sensor.volume_storage": "mdi:storage-tank",
    "sensor.water": "mdi:water",
    "sensor.weight": "mdi:weight",
    "sensor.wind_direction": "mdi:compass-rose",
    "sensor.wind_speed": "mdi:weather-windy",
    # cover device classes
    "cover.awning": "mdi:awning-outline",
    "cover.blind": "mdi:blinds-open",
    "cover.curtain": "mdi:curtains",
    "cover.damper": "mdi:circle",
    "cover.door": "mdi:door-open",
    "cover.garage": "mdi:garage-open",
    "cover.gate": "mdi:gate-open",
    "cover.shade": "mdi:roller-shade",
    "cover.shutter": "mdi:window-shutter-open",
    "cover.window": "mdi:window-open",
    # switch device classes
    "switch.outlet": "mdi:power-plug",
    "switch.switch": "mdi:toggle-switch-variant",
    # button device classes
    "button.identify": "mdi:crosshairs-question",
    "button.restart": "mdi:restart",
    "button.update": "mdi:package-up",
    # update device classes
    "update.firmware": "mdi:chip",
}


def _parse_url(value: str, field: str) -> ParseResult:
    """``urlparse``, with its ValueError turned into a ``vol.Invalid``.

    urlparse raises rather than returns on a bracketed host that is not an IP
    (``https://[camera]/snap.jpg``). Every caller of these validators catches
    ``vol.Invalid`` only, so a bare ValueError escapes: on the push path it kills the
    whole task, and in the config flow it shows as "unknown error".
    """
    try:
        return urlparse(value)
    except ValueError as err:
        raise vol.Invalid(f"{field} could not be parsed as a URL") from err


def url_host(value: str) -> str:
    """The host of a URL for a log line, or "?" when it cannot be parsed.

    Logging a whole URL is not an option: a camera snapshot URL routinely carries
    credentials in its userinfo, and these lines reach the Home Assistant log.
    ``hostname`` drops the userinfo, and the parse failure is swallowed because a log
    line must never be the thing that raises.
    """
    try:
        return urlparse(value).hostname or "?"
    except ValueError:
        return "?"


def validate_url(value: str) -> str:
    """Validate URL uses http or https scheme."""
    parsed = _parse_url(value, "URL")
    if parsed.scheme not in ("http", "https"):
        raise vol.Invalid("URL must use http:// or https:// scheme")
    if not parsed.netloc:
        raise vol.Invalid("URL must include a host")
    return value


def validate_tap_action_url(value: str) -> str:
    """Validate a tap-action / action-button URL the way the server does.

    Unlike ``validate_url`` (http/https only), the server accepts any scheme except
    javascript/data/file/vbscript: custom schemes like ``homeassistant://`` or
    ``youtube://`` open the matching app. http(s) URLs still require a host.
    Mirrors pushward-server ValidateActionURL.
    """
    if not isinstance(value, str) or not value:
        raise vol.Invalid("URL must be a non-empty string")
    if len(value) > MAX_URL_LEN:
        raise vol.Invalid(f"URL must be at most {MAX_URL_LEN} characters")
    parsed = _parse_url(value, "URL")
    scheme = parsed.scheme.lower()
    if not scheme:
        raise vol.Invalid("URL must include a scheme (e.g. https:// or homeassistant://)")
    if scheme in DANGEROUS_URL_SCHEMES:
        raise vol.Invalid(f"URL scheme '{scheme}' is not allowed")
    if scheme in ("http", "https") and not parsed.netloc:
        raise vol.Invalid("http(s) URL must include a host")
    return value


# Characters a URL may never carry anywhere. urlparse keeps a raw space or control
# byte and hands back something that looks parsed, while the server's Go net/url
# refuses it - so without this the value passes here and 422s on the wire.
_URL_FORBIDDEN_RE = re.compile(r"[\x00-\x20\x7f]")

# What a host may contain: dot-separated labels of letters, digits and hyphens (an
# IPv4 literal is a subset of that). Deliberately narrower than urlparse, which
# returns '^', '|', '\' and raw percent-escapes as a perfectly good hostname.
_URL_HOST_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_URL_HOST_RE = re.compile(rf"^{_URL_HOST_LABEL}(?:\.{_URL_HOST_LABEL})*\.?$")


def _validate_url_host(parsed: ParseResult, field: str) -> None:
    """Refuse a host or port the server would reject but urlparse accepts intact."""
    if "@" in parsed.netloc:
        # Checked on the netloc, not on ``parsed.username``: an empty userinfo
        # ("https://@host/") parses to username == "", which is falsy, so the field
        # would report no credentials while the server still refuses the URL.
        raise vol.Invalid(f"{field} must not contain userinfo")
    try:
        # A non-numeric port raises on attribute access rather than parsing to None.
        _ = parsed.port
    except ValueError as err:
        raise vol.Invalid(f"{field} must have a numeric port") from err
    if parsed.netloc.startswith("["):
        # A bracketed literal already passed urlparse's own IPv6 check.
        return
    if not _URL_HOST_RE.match(parsed.hostname or ""):
        raise vol.Invalid(f"{field} host contains characters the server rejects")


def validate_image_url(value: str) -> str:
    """Validate an activity image URL the way the server does (ValidateWebURL https-only).

    Stricter than ``validate_url``: the device downloads this URL and never
    re-validates it, and activities are shareable, so plain http and embedded
    credentials are both refused. Mirrors pushward-server validateImage.

    The host and whitespace rules are stricter than urlparse alone because the two
    parsers disagree: a URL with an inner space, a control byte, a percent-escape or
    a '^' in the host, or a non-numeric port all survive urlparse and are then
    rejected by the server, turning a form the user could have fixed into a 422 on
    every push.
    """
    if not isinstance(value, str):
        raise vol.Invalid("image_url must be a string")
    if len(value) > IMAGE_URL_MAX:
        raise vol.Invalid(f"image_url must be at most {IMAGE_URL_MAX} characters")
    if _URL_FORBIDDEN_RE.search(value):
        raise vol.Invalid("image_url must not contain whitespace or control characters")
    parsed = _parse_url(value, "image_url")
    if parsed.scheme != "https" or not parsed.netloc:
        raise vol.Invalid("image_url must be an https URL with a host")
    _validate_url_host(parsed, "image_url")
    return value


def is_valid_image_url(value: object) -> bool:
    """Return True if ``value`` is an image URL the server would accept.

    The boolean twin of ``validate_image_url``, for the mapping path, which drops a
    bad value rather than raising - matching how ``is_valid_color`` reads there.
    """
    if not isinstance(value, str):
        return False
    try:
        validate_image_url(value)
    except vol.Invalid:
        return False
    return True


# Printable ASCII without the space, as the server matches tags.
_NOTIFICATION_TAG_RE = re.compile(rf"[\x21-\x7e]{{1,{NOTIFICATION_TAG_MAX_LEN}}}")


def validate_notification_tag(value: str) -> str:
    """A send_notification / cancel_notifications tag: 1-64 printable ASCII characters, no spaces."""
    if not isinstance(value, str) or not _NOTIFICATION_TAG_RE.fullmatch(value):
        raise vol.Invalid(
            f"a tag is 1-{NOTIFICATION_TAG_MAX_LEN} printable ASCII characters without spaces, got {value!r}"
        )
    return value


# Names that only resolve inside a home or a cluster. PushWard cannot reach them
# and refuses them as callback hosts, like a host without any dot.
_LOCAL_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".svc", ".cluster.local", ".home.arpa")


def validate_callback_url(value: str) -> str:
    """Validate a send_notification callback_url the way the server does.

    PushWard itself POSTs to it when the notification is acknowledged or expires,
    so it must be an https URL on the public internet: no credentials, no private
    or reserved IP address, no localhost or local-only name. A Home Assistant URL
    on the LAN fails here; a Home Assistant Cloud webhook URL works.
    """
    if not isinstance(value, str) or not value:
        raise vol.Invalid("callback_url must be a non-empty string")
    if len(value) > MAX_URL_LEN:
        raise vol.Invalid(f"callback_url must be at most {MAX_URL_LEN} characters")
    if _URL_FORBIDDEN_RE.search(value):
        raise vol.Invalid("callback_url must not contain whitespace or control characters")
    parsed = _parse_url(value, "callback_url")
    if parsed.scheme != "https" or not parsed.netloc:
        raise vol.Invalid("callback_url must be an https URL with a host")
    _validate_url_host(parsed, "callback_url")
    host = (parsed.hostname or "").lower().removesuffix(".")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise vol.Invalid("callback_url must not point at a private or reserved address")
        return value
    if host == "localhost" or "." not in host or host.endswith(_LOCAL_HOST_SUFFIXES):
        raise vol.Invalid("callback_url must point at a public host, not a local one")
    return value


# Padded standard-alphabet base64: the only form Swift's Data(base64Encoded:) accepts.
# Python's b64decode tolerates trailing data after the padding, so the shape is pinned
# by the pattern first and only then handed to the decoder.
_THUMBHASH_B64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")


def validate_thumbhash(value: str) -> str:
    """Validate an image_thumbhash: padded standard-alphabet base64 within the cap.

    A hash the device cannot decode fails silently on iOS (blank placeholder, no
    error anywhere), so the same strictness as pushward-server validateImage applies
    here rather than letting a malformed hash reach a phone.
    """
    if not isinstance(value, str):
        raise vol.Invalid("image_thumbhash must be a string")
    if len(value) > IMAGE_THUMBHASH_MAX:
        raise vol.Invalid(f"image_thumbhash must be at most {IMAGE_THUMBHASH_MAX} characters")
    if len(value) % 4 or not _THUMBHASH_B64_RE.match(value):
        raise vol.Invalid("image_thumbhash must be padded standard-alphabet base64")
    try:
        base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as err:
        raise vol.Invalid("image_thumbhash must be padded standard-alphabet base64") from err
    return value


def is_valid_thumbhash(value: object) -> bool:
    """Return True if ``value`` is a thumbhash the server and iOS would both accept."""
    if not isinstance(value, str):
        return False
    try:
        validate_thumbhash(value)
    except vol.Invalid:
        return False
    return True


# RFC 7230 token: the only characters allowed in an HTTP header field-name.
_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")


def validate_action_headers(value: dict) -> dict:
    """Validate action HTTP headers the way the server does (action_validation.go).

    Rejects non-token header names, CR/LF/NUL in values, and a combined name+value
    size over ``MAX_TAP_ACTION_HEADERS_LEN`` bytes — so the caller gets a clear HA
    error instead of a server 400. The byte cap mirrors the server's Go ``len()``,
    hence ``encode("utf-8")``.
    """
    total = 0
    for name, val in value.items():
        if not _HEADER_NAME_RE.match(name):
            raise vol.Invalid(f"header name {name!r} is not a valid HTTP token (RFC 7230)")
        if any(ch in val for ch in "\r\n\x00"):
            raise vol.Invalid(f"header {name!r} value contains a CR, LF, or NUL character")
        total += len(name.encode("utf-8")) + len(val.encode("utf-8"))
    if total > MAX_TAP_ACTION_HEADERS_LEN:
        raise vol.Invalid(f"headers total size must not exceed {MAX_TAP_ACTION_HEADERS_LEN} bytes")
    return value


# Server ParseDuration: plain integer seconds, or h/m/s unit groups in that order.
_DURATION_RE = re.compile(r"\d+|(?:\d+h)?(?:\d+m)?(?:\d+s)?")


def _seconds_or_duration(value: object, field: str) -> object:
    if isinstance(value, bool):
        raise vol.Invalid(f"{field} must be seconds or a duration string")
    if isinstance(value, (int, float)):
        seconds = int(value)
        if seconds < 1:
            raise vol.Invalid(f"{field} must be at least 1 second")
        return seconds
    if not isinstance(value, str):
        raise vol.Invalid(f"{field} must be an integer or a duration string")
    text = value.strip()
    if not _DURATION_RE.fullmatch(text) or not any(ch in "123456789" for ch in text):
        raise vol.Invalid(f'invalid {field}; use seconds (90) or units like "1h30m"')
    return value


def validate_duration(value: object) -> object:
    """Validate a countdown duration: int seconds (>=1) or a Go-style string ("60s", "1h30m").

    Mirrors pushward-server ParseDuration + ResolveDuration (which rejects a
    non-positive result), so "0", "-5", "abc", and "1x" fail here instead of as a
    server 400. Integer/float input is coerced to int; string input passes through
    for the server to expand.
    """
    return _seconds_or_duration(value, "duration")


def validate_goal(value: object) -> object:
    """Validate a count-up goal: the same forms as duration and the same 1-second floor."""
    return _seconds_or_duration(value, "goal")


_SLUG_RE = re.compile(rf"^[a-zA-Z0-9][a-zA-Z0-9_-]{{0,{MAX_SLUG_LEN - 1}}}$")


def validate_slug(value: str) -> str:
    """Validate slug matches server pattern: must start with an alphanumeric, contain only
    alphanumerics, hyphens, or underscores, and be at most MAX_SLUG_LEN chars."""
    if not isinstance(value, str) or not _SLUG_RE.match(value):
        raise vol.Invalid(
            "Slug must start with a letter or digit, contain only letters, digits, hyphens, "
            f"or underscores, and be at most {MAX_SLUG_LEN} characters"
        )
    return value


def normalize_slug(raw: str) -> str:
    """Normalize a raw string into a slug that satisfies the server pattern.

    The server requires the slug to start with an alphanumeric, contain only
    alphanumerics / hyphens / underscores, and be at most MAX_SLUG_LEN chars.
    """
    slug = raw.lower().replace(".", "-").replace(" ", "-")
    slug = re.sub(r"[^a-z0-9_-]", "", slug)
    slug = re.sub(r"-+", "-", slug).strip("-_")
    return slug[:MAX_SLUG_LEN]
