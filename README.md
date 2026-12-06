[![HACS](https://img.shields.io/badge/HACS-Default-41BDF5.svg?style=for-the-badge)](https://hacs.xyz)
[![Website](https://img.shields.io/badge/pushward.app-5B4FE5?style=for-the-badge&logo=safari&logoColor=white)](https://pushward.app)
[![App Store](https://img.shields.io/badge/App_Store-Download-0D96F6?style=for-the-badge&logo=apple&logoColor=white)](https://apps.apple.com/app/id6759689999?ppid=f26fd7df-e877-400a-9d75-318637ff5493)
[![Google Play](https://img.shields.io/badge/Google_Play-Download-34A853?style=for-the-badge&logo=googleplay&logoColor=white)](https://play.google.com/store/apps/details?id=com.maclucky.pushward)

# PushWard for Home Assistant

[![CI](https://github.com/mac-lucky/pushward-hass/actions/workflows/ci.yml/badge.svg)](https://github.com/mac-lucky/pushward-hass/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/mac-lucky/pushward-hass?sort=semver)](https://github.com/mac-lucky/pushward-hass/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Mirror Home Assistant entities onto your phone via [PushWard](https://pushward.app), as **Live Activities** (Dynamic Island + Lock Screen; Live Updates on Android) and **Home/Lock Screen widgets**, plus account usage sensors and services to send push notifications, transactional email, and activity/widget updates from your automations.

> **New to PushWard?** Learn more at **[pushward.app](https://pushward.app)**. The app is on the **[App Store](https://apps.apple.com/app/id6759689999?ppid=f26fd7df-e877-400a-9d75-318637ff5493)** and **[Google Play](https://play.google.com/store/apps/details?id=com.maclucky.pushward)**; you control everything from this integration and your automations.

## What it looks like

The entity you track shows up on the phone as a Live Activity, a Home/Lock Screen widget, or both.

<p align="center">
  <img src="assets/lockscreen-live-activities.jpg" alt="Two Live Activities on the iPhone Lock Screen: a Bambu Lab print timeline and a SABnzbd download" width="240">
  <img src="assets/homescreen-widgets.jpg" alt="PushWard widgets on the iPhone Home Screen showing pages, deploys, errors, incident, and on-call" width="240">
  <img src="assets/activities-list.jpg" alt="The PushWard iOS app listing active Live Activities" width="240">
</p>

<p align="center"><em>Lock Screen Live Activities &nbsp;|&nbsp; Home Screen widgets &nbsp;|&nbsp; the in-app activity list. More examples at <a href="https://pushward.app">pushward.app</a>.</em></p>

In Home Assistant, the [PushWard panel](#pushward-panel) in the sidebar lists everything you track, each with a live preview of what the phone shows.

<p align="center">
  <img src="assets/ha-panel-tracked.jpg" alt="The PushWard panel in Home Assistant listing tracked entities, widgets and a to-do list, each with a live preview" width="720">
</p>

## Contents

[What it looks like](#what-it-looks-like) | [How it works](#how-it-works) | [Features](#features) | [Android](#android) | [Prerequisites](#prerequisites) | [Installation](#installation) | [Agent skill](#agent-skill) | [Configuration](#configuration) | [Account sensors](#account-sensors) | [Notify entity](#notify-entity) | [Pause switch](#pause-switch) | [Blueprints](#blueprints) | [Services](#services) | [Domain Defaults](#domain-defaults) | [Contributing](#contributing) | [Support](#support) | [Translations](#translations) | [Development](#development) | [CI/CD & Releases](#cicd--releases) | [Server compatibility](#server-compatibility) | [Troubleshooting](#troubleshooting) | [Requirements & License](#requirements--license)

## How it works

The integration watches HA entity state changes and surfaces them on your phone two independent ways, while polling your account's own usage counters for sensors:

```mermaid
flowchart LR
    HA["HA entity state change"]
    AUTO["Automations"]
    AM["ActivityManager"]
    WM["WidgetManager"]
    SVC["pushward.* services"]
    API["PushWard API (api.pushward.app)"]
    APNS["APNs / FCM"]
    PHONE["Phone: Live Activity, widget, push, email"]
    SENS["Account usage and quota sensors"]

    HA --> AM
    HA --> WM
    AUTO --> SVC
    AM --> API
    WM --> API
    SVC --> API
    API --> APNS
    APNS --> PHONE
    API -.->|"GET /auth/me every 15 min"| SENS
```

- **Live Activities**: when an entity enters a configured *start* state (e.g. the washer turns on), a Live Activity appears; on an *end* state it dismisses with a two-phase completion animation. Each tracked entity is a `tracked_entity` subentry.
- **Widgets**: an entity (or several, for `stat_list`) is bound to a server-rendered Home/Lock Screen widget that re-renders on state change or on a poll interval. Each widget is a `tracked_widget` subentry.
- **To-do reminders**: every open item with a due date on a tracked to-do list gets a push at its due time, sent by PushWard even while Home Assistant is down. Each list is a `tracked_todo` subentry.

The surfaces are independent (separate config, managers, and caches) and share only the API client and icon/color resolution.

## Features

- **Track any HA entity** as a PushWard Live Activity (Dynamic Island + Lock Screen)
- **13 activity templates**: generic, countdown, alert, steps, gauge, timeline, board, log, media, approval, checklist, code, queue
- **11 widget templates**: value, progress, gauge, status, stat_list, trend, countdown, battery, schedule, flow, heatmap,
  each with an optional [style](#style) that overrides the one picked in the app
- **Two widget trigger modes**: `event` (state-change) or `poll` (10-3600 s interval), plus an optional
  staleness heartbeat that keeps a rarely-changing widget from greying out
- **To-do reminders**: a push for every dated item on a to-do list, with a Done button that completes the item
- **Acknowledged notifications** that repeat until someone answers, with tags to cancel them and an optional signed callback
- **Answers as events**: a `pushward_notification_action` event for every tapped button or typed reply, shaped like the Companion app's, plus `clear_notification` and snooze buttons
- **End-to-end encryption** of notification text with a key only your devices hold
- **Account usage sensors**: notifications, Live Activity updates, widget updates, and emails consumed vs. plan limits, plus subscription tier
- **Template auto-suggestion** picks the best activity template from entity domain and device class
- **14 domain defaults**: pre-filled start/end states and a default icon per HA domain
- **Companion source entities**: read remaining time, progress, value, etc. from a *separate* entity
- **Two-phase end** shows a completion state (green checkmark) before dismissing
- **Live-progress ETA** fills the progress bar smoothly and counts down to a finish time (generic + steps)
- **Activity artwork** beside the icon (generic + steps + media), with an inline ThumbHash computed
  here so a picture that only Home Assistant can reach still renders on the phone
- **Tracked media players** as a player card: cover art read off the entity, a scrubber that ticks
  on the device, and transport buttons that call back into Home Assistant
- **Throttled updates** with content deduplication
- **6-level icon fallback**: attribute -> config -> entity -> registry -> device class -> domain default
- **Color support**: RGB, HSV, XY, Kelvin, named colors
- **TTL controls**: auto-delete after end, auto-end on stale activity, auto-dismiss from the Lock Screen
- **Services** for the whole surface: create/update/end/delete activities (with a per-template update action), pause and resume timers, send notifications, send email, refresh/delete widgets, generate a ThumbHash, mute and unmute
- **Notify entity** per account, for `notify.send_message` and notify groups
- **Pause switch** per account: one toggle (or automation) that silences everything but critical alerts on every phone
- **[Blueprints](#blueprints)** to import: a washer countdown, an EV charging gauge, 3D print progress, and a door-left-open alert with Close and Ignore buttons

## Android

The PushWard app is on [Google Play](https://play.google.com/store/apps/details?id=com.maclucky.pushward) for Android 12 and later. Nothing in this integration is set per platform: an activity, widget or notification reaches every phone on the account, and each app draws what its system allows. What stays different on Android:

- Activities are Live Updates. Android 16 promotes them to the top of the shade and the lock screen, and 16 QPR2 adds a status-bar chip. Android 14 and 15 show an ongoing notification, 12 and 13 a plain one that updates in place.
- There is no Dynamic Island, so the compact trailing slot (`compact_trailing_label`, `compact_trailing_icon`) has no equivalent. `compact_label` becomes the chip's text. It is still capped at 4 characters, though the chip fits 7 when it shows the template's own text.
- On activities, `background_color` and `text_color` don't apply, because Android does not colorize promoted notifications. Widgets do use them.
- The notification shade shows at most 3 action buttons. The notification's detail screen in the app lists all of them.
- An approval activity shows at most 3 of its up to 4 options as buttons.
- A checklist activity gets a button for each of the next 3 unticked items at most; the body lists them all.
- A code activity's QR code is not drawn in the shade; the app shows it.
- A queue activity lists 4 rows in the expanded notification, then "+N more".
- A notification `media` of type video or audio is not shown in the shade. Images are.
- `level: critical` needs Do Not Disturb access, granted in the app, and `volume` is ignored.
- The PushWard widget is a home-screen widget on Android; there is no lock-screen widget.

pushward.app compares the two per template: <https://pushward.app/docs/live-activities/ios-vs-android>.

## Prerequisites

- **Home Assistant 2025.7.0** or newer
- A **PushWard account** with an **integration key** (`hlk_` prefix), created in the PushWard app under **Settings > Integration Keys** (recommended scope `ha-*`)
  - The key needs the **`widgets`** permission to publish widgets
  - The key needs the **`emails`** capability *and* a verified recipient to use `send_email`
  - The key needs **Account** set to **Full management** for the [pause switch](#pause-switch) and the `mute`/`unmute` actions
- The **[PushWard app](https://pushward.app)** installed on the phone that will display the Live Activities / widgets

## Installation

### HACS (recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mac-lucky&repository=pushward-hass&category=integration)

PushWard is in the **default HACS store** - no custom repository needed. The button above opens it
directly in HACS; then download and restart. Or do it manually:

1. Open **HACS** in Home Assistant
2. Search for **PushWard**
3. Open it and click **Download**
4. **Restart Home Assistant**

### Manual

Copy the `custom_components/pushward` directory into your Home Assistant `config/custom_components/` folder and restart Home Assistant.

## Agent skill

```sh
npx skills add mac-lucky/pushward-hass --skill pushward-home-assistant
```

This installs a skill for Claude Code, Codex, Cursor and other agents that read `SKILL.md` files. It teaches them which PushWard item fits "show the washer on my Lock Screen", "count down to my next calendar event" or "a widget with the room temperatures", which fields to fill in the PushWard panel, and how to create the same items through the [ha-mcp](https://github.com/homeassistant-ai/ha-mcp) server when it is connected. The agent never needs your integration key: you paste it into Home Assistant yourself.

## Configuration

Setup is UI-driven (config flow). The **only** value you enter is your integration key; the server URL is fixed to `https://api.pushward.app` and is not user-editable.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=pushward)

1. Go to **Settings > Devices & Services > Add Integration**
2. Search for **PushWard**
3. Paste your **integration key** (validated against `GET /auth/me`; the entry is named after your account, e.g. `PushWard (Anna)`)

Once the entry exists, add tracked entities and widgets through the integration's **Configure** / **Add tracked entity** / **Add tracked widget** subentry flows. The key can be replaced later via **Reconfigure** (a key of another account moves the entry to that account, as long as no other entry has it), and the integration auto-prompts for reauth if the key becomes invalid. Reauth only takes a key of the same account.

| Setting | Required | Default | Description |
|---------|:--------:|---------|-------------|
| Integration key | Yes | - | PushWard key (`hlk_` prefix). Stored on the config entry; validated on setup. |
| Server URL | No | `https://api.pushward.app` | Fixed by the integration; not shown in the UI. |
| Encryption key | No | - | Set under **Configure**; turns on [end-to-end encryption](#end-to-end-encryption) of notification text. |

Every field label and its help text is shown live in the Home Assistant config-flow UI, so the tables below are a reference, not something you need to read before setting up.

### More than one account

Each PushWard account gets its own entry. On a Family plan every member has their own account, so to reach someone else's phone they create an integration key in their PushWard app and you add the integration a second time with that key. A key for an account that already has an entry is refused.

- Tracked entities, widgets and to-do lists belong to one entry and only push to that account. Add the same entity under both entries if both of you should get it.
- Actions reach every account unless you pick one, see [Choosing the account](#choosing-the-account).
- Each entry has its own [account sensors](#account-sensors) and its own quota.

If all you want is to share Live Activities, the app can do it without a second entry. **Settings > Sharing > Create Pattern Share** with a pattern like `ha-*` gives a code the other person redeems once under **Join with Code**. The code expires after 7 days at most; the share doesn't. Every current and future activity whose slug matches reaches them, including the ones your automations end and create again, and the [panel's](#pushward-panel) test activities. Notifications are not shared this way.

### PushWard panel

Once an account is set up, admin users get a **PushWard** item in the sidebar. It lists the tracked entities, widgets and to-do lists of every account, each with a preview of what the phone shows, redrawn when the entities it reads change. From there you can add, edit and delete them, with the preview following the form as you type. The forms are the config flow's own, so the fields, checks and translations are the same.

**Send to phone** pushes the previewed item to your phone as a test. Tests reuse fixed slugs (`ha-preview` for activities, `ha-preview-widget` for widgets), so a new test replaces the last one sent from the same account, and **End on phone** ends the activity or removes the widget again. `ha-preview` matches a `ha-*` pattern share, so whoever you share with gets your test activities too, and End ends them on their phone as well. Pattern shares cover activities only, so test widgets are not shared. **Open in playground** loads the item into the playground from pushward.app, which sends through this integration's key.

<p align="center">
  <img src="assets/ha-panel-editor.jpg" alt="Editing a tracked heat pump in the PushWard panel: the gauge preview follows the form as the value attribute changes" width="420">
  <img src="assets/ha-panel-playground.jpg" alt="A tracked media player opened in the playground tab of the PushWard panel" width="420">
</p>

<p align="center"><em>Editing with the live preview &nbsp;|&nbsp; a tracked item opened in the playground</em></p>

Everything still works from **Settings > Devices & Services > PushWard** as before; the panel only saves the trip there. Users who are not admins don't see it.

### Add a tracked entity (Live Activity)

A two-step flow. **Step 1** picks the entity and a template (a better template is auto-suggested from the entity's domain/device class):

| Template | Use case |
|----------|----------|
| `generic` | Flexible: progress bar, subtitle, icon |
| `countdown` | Timer with remaining time and end date |
| `alert` | Severity-based notification (critical/warning/info) |
| `steps` | Multi-step process (e.g. build stages) |
| `gauge` | Numeric value with a range (e.g. temperature, battery) |
| `timeline` | Sparkline chart, up to 10 named series from attributes or separate entities |
| `board` | 1-4 tiles, each showing a value from a **separate** entity |
| `log` | Newest-first list of log lines (up to 20), one per state change |
| `media` | Player card for a `media_player`: cover art, a ticking scrubber, transport buttons |

**Step 2** configures the details (fields vary by template).

<details>
<summary><b>All Step 2 fields</b></summary>

| Field | Description |
|-------|-------------|
| Slug | Unique ID, max 128 chars (auto-generated from entity if blank) |
| Activity Name | Display name on the phone |
| Icon / Icon Attribute | Static MDI/SF Symbol, or an entity attribute for a dynamic icon |
| Priority | 0-10 (default: 1) |
| Start / End States | States that trigger start or end. `*` as a start state matches any state that is not an end state |
| Run Only While | Rows of an entity and its comma-separated states; the activity runs only while every row matches, max 5 |
| Lead Time | Calendar entities only: minutes before the next timed event that the activity opens (0-1440, default 30) |
| Subtitle Before / During the Event | Calendar entities only: subtitle while counting down to the start, and while the event runs (max 64 chars each); empty shows the calendar name |
| Update Interval | Min seconds between updates (default: 5) |
| Progress Entity / Attribute | 0-100 progress, optionally from a separate entity |
| Progress Mode | `direct` (default) reads the progress source as 0-100; `remaining` reads a value falling toward 0 and fills the bar from the largest value seen this run (generic/steps templates) |
| Live Progress ETA | Fill the progress bar smoothly and count down an ETA to the finish time, using the remaining-time source (generic/steps templates; on steps it fills the current step) |
| Image URL / Shape / ThumbHash | Artwork beside the icon (generic/steps/media templates) - see [Activity images](#activity-images). On a media player, leave it empty and the cover art fills in |
| Remaining Time Entity / Attribute | Seconds remaining (countdown), with smart time parsing |
| Total Steps / Current Step Entity / Attribute | Steps tracking, optionally from a separate entity |
| Step Details | One row per step: label, row height (1-10), relative width, and color (steps template) |
| Severity | critical, warning, or info (alert template) |
| Value Entity / Attribute | Numeric value (gauge/timeline), optionally from a separate entity |
| Min / Max Value | Gauge range bounds (default: 0-100) |
| Target Entity / Attribute, Thresholds | Gauge marks: a target such as a thermostat's set point, and up to 4 threshold rows. See [Gauge targets](#gauge-targets) |
| Unit | Display unit (e.g. °C, %) |
| Series | Rows mapping a tracked-entity attribute to a series label (multi-series timeline) |
| Series Entities | Rows binding a separate entity as a timeline line (entity, optional attribute and label), max 10 total |
| Primary Series | Label of the series shown as the headline value and used for the compact high/low range; empty = the tracked entity's own series (or the first configured one) |
| Per-Series Units | Rows mapping a series label to its unit (timeline template) |
| Scale / Decimal Places / Smooth Lines / Thresholds | Timeline sparkline options (Thresholds is a row table: value, optional color, optional label) |
| Back-History Period | Minutes of history to seed the sparkline on start (0-14400, up to 10 days; numeric sensors pull from the recorder, bounded by its retention). Points are downsampled evenly to keep the full span. |
| Board Tiles | Rows binding a separate entity to a tile (label, entity, attribute, unit, icon, color, URL), max 4 (board template) |
| Log Columns | Rows adding extra values to each log line (label, entity, attribute, unit), max 6 (log template) |
| Log Level Attribute | Attribute supplying each line's `info`/`warn`/`error` level (log template) |
| Transport Buttons | Show previous/play-pause/next/stop/volume on the card, filtered to what the player supports (media template) |
| Favorite Script | Script the heart button runs; hidden when empty (media template) |
| Subtitle Entity / Attribute | Subtitle text, optionally from a separate entity |
| Subtitle Columns | Rows composing the subtitle from values (label, entity, attribute, unit, like Log Columns), max 6; when any resolves they replace the subtitle |
| State Text Entity / Attribute | A value shown instead of the state label, optionally from a separate entity; the label comes back while it is unavailable |
| State Text Format | `auto`, `distance_m` (`850 m`, `3.2 km`), `duration_s` or `duration_min` (`45 s`, `15 min`, `1 h 5 min`) |
| State Text Pattern | Text around the value, `{value}` marks where it goes (e.g. `{value} from home`), max 64 chars |
| State Labels | Rows giving custom display text per state (a state and its label, e.g. `on` shows `Running`) |
| Icon Per State / Icon State Entity | Rows giving an icon per state of the tracked entity, or of the entity you pick; a match beats every other icon setting |
| Island Label | Up to 4 characters that replace the template's default in the compact view. On iPhone it is the Dynamic Island's leading ear, in place of the icon, the steps ring, or the timeline high/low stack (the minimal presentation ignores it); on Android 16 QPR2 and later it is the status-bar chip text |
| Island Trailing Label | Up to 4 characters for the compact trailing ear, in place of what that template shows there (the step counter, the timer). Wins over Island Trailing Icon when both are set. Needs PushWard 1.19.1 or later |
| Island Trailing Icon | SF Symbol or `mdi:` icon for the same ear, tinted with the accent color. Needs PushWard 1.19.1 or later; the minimal presentation ignores both trailing fields |
| Completion Message | Text shown at end (default: "Complete") |
| Accent / Background / Text Color (+ Attribute) | Static hex / named color, or an entity attribute |
| Accent From Progress | Accent goes red -> yellow -> green as progress goes 0 -> 0.5 -> 1, over the accent settings above; the completion frame stays green (generic/steps/gauge templates) |
| URL / Secondary URL | Deep-link URLs, http/https (steps/alert templates) |
| Remove Right Away When It Ends | Skip the completion frame and take the card off the Lock Screen as soon as the activity ends (overrides Dismissal TTL) |
| Ended TTL / Stale TTL / Dismissal TTL | Auto-delete-after-end / auto-end-after-idle (1-2592000 s) / auto-dismiss the ended activity from the Lock Screen (0-14400 s) |

Board tiles, stat rows, series entities, thresholds, log columns, subtitle columns, state labels, icons per state, the timeline series and per-series units maps, and the per-step details are all edited as row tables in the UI (add a row per entry). Stored configs and non-form callers keep working: the older comma-separated string forms for these fields are still accepted on input.

</details>

#### Wildcard start, run-while conditions, calendars

`*` in Start States matches any state that is not an end state, so a `device_tracker` or `person` (whose defaults are `*` and `home`) keeps the activity up while it is away, whatever zone it is in. `unavailable` and `unknown` never start an activity.

Run Only While adds conditions on other entities. Each row is an entity and the states it has to be in, comma-separated (`device_tracker.me`, `home`). The activity starts only when the tracked entity is in a start state and every row matches. When a row stops matching it ends with the usual completion frame, and it starts again once the row matches while the tracked entity is still in a start state. A condition entity that is unavailable counts as not matching.

A `calendar` entity ignores Start/End States and follows its next timed event instead: Lead Time minutes before the event (30 by default) the activity opens and counts down to the start, from the start it counts down to the end, and it ends with the event. All-day events are skipped. The event title is the state text unless a State Text source resolves, and on the countdown template the start and end dates are pinned to the event so the bar fills across each phase. Subtitle Before the Event and Subtitle During the Event replace the calendar name for each phase (for example `In progress` while it runs); a Subtitle source or Subtitle Columns still win over both. A calendar subentry saved before Lead Time existed keeps its start/end states until it is reconfigured and saved.

#### Ending

When an activity ends it first shows a completion frame (green, with the Completion Message) for 5 seconds, then ends, and the ended card stays on the Lock Screen for a while (Dismissal TTL sets how long). Turn on **Remove Right Away When It Ends** (Advanced) to skip all of that: one push ends the activity and takes the card off the phone at once.

#### Gauge targets

A gauge can show where the value should be. Set **Target Attribute** (or a **Target Entity**, read like the value
source below) and while it holds a number the card shows it as the target next to the value, `19.5 °C -> 21 °C`,
with a mark on the arc. **Thresholds** takes up to 4 rows of a value, an optional color and an optional label: one
inside the range is drawn as the target too, two or more as zone marks only. A target that has a value replaces the
rows, so the arrow stays. A thermostat in heat/cool mode has two set points instead of one, so its
`target_temp_low` and `target_temp_high` go out as two zone marks, the comfort band. When the target has no value
(a thermostat that is off), or lies outside Min..Max where the apps would not draw it, the rows go out instead, and
with no rows the card is the plain gauge again. The target's label follows Home Assistant's language.

Pick a `climate` or `water_heater` entity and the flow suggests `gauge`, already set to `current_temperature`, the
`temperature` set point as the target and the device's own min/max range. Its start state is `*` and its end state
`off`: a thermostat's state is its mode (`heat`, `eco`), so the card stays up in any mode but off. A thermostat
tracked on another template keeps working as before.

The marks need PushWard 1.34.0 on iPhone, iPad, watch and Mac, or 1.8.0 on Android; older builds draw the gauge
without them.

#### Reading values from separate entities

By default every value (remaining time, progress, subtitle, state text, gauge value, current step, fired-at) is read from the **tracked entity**, its state or one of its attributes. Many appliances expose these as **separate entities** (e.g. an LG washer has one sensor for the program state and another for remaining time). For each value you can set an optional **source entity**:

- **Source entity empty** -> read from the tracked entity (default).
- **Source entity set, attribute empty** -> read that entity's **state**.
- **Source entity set, attribute set** -> read that **attribute** of the source entity.

**Smart time parsing**: the remaining-time source accepts a `timestamp`/finish-time sensor (anchors the end date directly, no drift), a numeric state with a time unit (`s`/`min`/`h`/`d`, with or without the `duration` device class), an `H:MM:SS`/`MM:SS` string, or a plain number of seconds.

<details>
<summary><b>Computed text, progress, color and icon</b></summary>

Some options build what the card shows out of other entities, which used to take a template sensor or a script. They all end up in the fields the app already knows (state, subtitle, icon, accent color, progress).

State Text reads a value the way the subtitle source does and shows it instead of the state label. Numbers in metres, seconds or minutes get a format, and a pattern puts the result where `{value}` is (a plain replace, no templating).

Progress Mode `remaining` is for values that drop toward 0. Progress is 1 minus the value divided by the largest value seen since the activity started, so the bar starts empty wherever the trip starts. Each new run starts its own maximum, and while the value is missing the bar keeps its last position. Accent From Progress then colors the accent from that bar.

Icon Per State maps the states of one entity, a direction-of-travel sensor for example, to icons. Subtitle Columns joins a few values with ` · `; a column without a label is just the value.

Example, someone on the way home, tracked through their phone's `device_tracker` (Start States `*`, End States `home`). The distance sensor reports miles but has a `distance (meters)` attribute, the travel time sensor reports minutes with no device class:

| Field | Value |
|-------|-------|
| State Text Entity / Attribute | `sensor.trip_distance` / `distance (meters)` |
| State Text Format / Pattern | `distance_m` / `{value} from home` |
| Progress Entity / Attribute | `sensor.trip_distance` / `distance (meters)` |
| Progress Mode | `remaining` |
| Accent From Progress | on |
| Remaining Time Entity | `sensor.trip_travel_time` |
| Icon State Entity | `sensor.trip_direction` |
| Icon Per State | `Towards` -> `mdi:home-import-outline`, `AwayFrom` -> `mdi:map-marker-distance` |
| Subtitle Columns | `ETA` / `sensor.trip_travel_time` / unit `min`, then `sensor.trip_direction` with no label |

Halfway home that shows `750 m from home`, a half-full yellow bar, the home icon, `8:00` left (it moves with each update, it does not tick on its own) and `ETA: 8min · Towards` (column units are glued on with no space, as in Log Columns). When they get home the usual completion frame runs and the activity ends.

</details>

<details>
<summary><b>Multi-entity timeline series</b></summary>

A **timeline** can plot up to **10 named series** on one chart, each its own line, color, and unit. There are two ways to supply them, and they combine:

- **Series** is a row table, one row per attribute of the tracked entity, mapping the attribute to a series label.
- **Series Entities** is a row table that binds *separate* entities as lines, so values from unrelated sensors share one chart (a PM2.5 sensor per room, solar arrays, etc.). Each row takes an **entity** (required; its state, or an **attribute** you name) and an optional **label**. Left off, the label defaults to the entity's friendly name (with the attribute name appended for attribute sources so two attributes of one entity stay distinct). Labels are frozen when you save (the server merges series by label), truncated to 32 chars, and de-duplicated with a numeric suffix.

Each series entity is tracked as a companion, so a change to any one re-samples the chart while the anchor entity owns start/end. Units auto-default from each state-sourced entity's `unit_of_measurement`; the **Per-Series Units** table (a series label and its unit per row) overrides them. Numeric attributes in the 0-255 range (e.g. `brightness`) are rescaled to 0-100. The 10-line cap covers Series and Series Entities combined; the server and the app already render multi-series timelines, so this is a Home Assistant configuration option only.

</details>

<details>
<summary><b>Timeline sparkline backfill</b></summary>

**Back-History Period** seeds the sparkline when the activity starts. What can be seeded depends on where each series reads its value:

- **State-sourced series** (a plain numeric sensor, a value entity, or a series entity read as a state) backfill from Home Assistant's recorder in one batched query, so they fill in immediately on start.
- **Attribute-based series** (Series attribute maps, a value attribute, or a series entity read as an attribute) cannot use the recorder: Home Assistant 2024.8 [removed most attributes from the recorder](https://github.com/home-assistant/core/issues/123028). These fill only from samples the integration collects live while it runs.

For attribute-based history the integration keeps its own in-memory ring buffer (max 300 samples per entity), populated from live state changes and persisted to `.storage/pushward.history.<entry_id>` so it survives restarts. That buffer is empty right after install and fills as the tracked attribute changes, at state-change resolution (no polling). Recorder points and buffered points are merged by timestamp into the same series, so a numeric sensor gets both its recorded past and any live samples. If your value lives in an attribute and you want recorder backfill, expose it as a template sensor's state.

</details>

<details>
<summary><b>Board tiles (multi-entity)</b></summary>

A **board** shows a compact grid of **1-4 tiles**, each reading a *separate* entity. The **anchor entity** (step 1) still owns the activity lifecycle through its start/end states; the tiles supply the displayed values, and a change to any tile entity refreshes the board while it is active. Add one row per tile in the **Board Tiles** table:

- **Label** (required, max 32 chars) and **Entity** (required) are the minimum.
- **Attribute** (optional) reads that attribute instead of the entity state.
- **Unit** (optional, max 8 chars), **Icon** (optional; an SF Symbol like `cpu.fill` or an MDI icon like `mdi:thermometer`), **Color** (optional named or hex), and **URL** (optional per-tile tap target) follow.

Each tile **value** is rendered as text (so `Open`, `On`, and numbers all work) and capped at 16 chars. Tiles whose entity is unavailable are skipped.

</details>

<details>
<summary><b>Log lines</b></summary>

A **log** shows a newest-first list of up to **20 lines**. The integration appends one line on every state change of the tracked entity (the line **text** is the formatted state, honoring State Labels), accumulating a rolling buffer that is injected into each push and persisted across restarts in `.storage/pushward.history.<entry_id>`. Set the optional **Log Level Attribute** to an attribute holding `info`, `warn`, or `error` to tag each line's severity. (The server also keeps a longer scrollable backlog server-side; the integration never sends it.)

Consecutive lines with identical text are collapsed, so attribute-only churn (a light's brightness settling while its state stays `on`) would otherwise show only a bare `On`. Use the **Log Columns** table to append extra values to each line so it carries *what* changed: attributes of the tracked entity and/or values from other entities. Add one row per column (max 6), each with an optional **Label** and **Unit** plus a source:

- **Entity** empty, **Attribute** set reads that attribute of the tracked entity (`brightness`).
- **Entity** set, **Attribute** empty reads that entity's state (`binary_sensor.door`).
- **Entity** and **Attribute** both set reads that attribute of the other entity.

**Label** (optional) renders the column as `Label: value`; **Unit** (optional) is appended to the value as a literal suffix (no conversion).

Each line's text is the state label followed by ` · ` and each resolved column. Values are raw Home Assistant values (e.g. `brightness` is 0-255). Columns whose source is missing or unavailable are skipped; if every column resolves empty (e.g. the lamp is off so `brightness` is absent) the line falls back to just the state label. Other-entity columns are tracked as companions, so a change in any one appends a new composed line while the tracked entity still owns start/end.

Example for a lamp: a `K`-suffixed column reading `color_temp_kelvin` plus a bare `brightness` column render lines like `On · 4000K · 153`, and a brightness change now produces a distinct line instead of collapsing into the previous `On`.

</details>

<details>
<summary><b>Tracked media players</b></summary>

Pick a `media_player` in step 1 and the **media** template is suggested for it. The card shows the
track title, the artist under it, the cover art, a scrubber the phone ticks forward on its own, and
a row of transport buttons.

Everything on it is read from the player's own attributes, so there is nothing to map:

- **Title**: `media_title`, else `media_series_title`, else `media_channel`, else `source`.
- **Subtitle**: `media_artist`, else `media_album_name`, else `app_name`. Setting a Subtitle Entity or Attribute overrides that chain.
- **Scrubber**: `media_position` paired with `media_position_updated_at`, plus `media_duration`. The position is sent *with* the moment it was read, and the app advances it from there while the state is playing - so the bar keeps moving between pushes. A player that reports a position but not the timestamp gets no scrubber rather than a wrong one, and a stale anchor (a player paused since yesterday) is dropped for the same reason.
- **Volume**: `volume_level`.
- **Playback state**: `playing`, `paused` and `buffering` map straight through; anything else reads as stopped.

Start/end states default to **playing, buffering** and **off, idle, standby**. `paused` is
deliberately in neither: while the card is up, pausing updates it rather than dismissing it, and
while it is down, pausing starts nothing.

**Cover art** comes from the player itself. `entity_picture` on a media player is usually a signed
proxy path, which the phone can neither reach nor authenticate, so the integration reads the image
bytes straight off the entity and sends a [ThumbHash](https://evanw.github.io/thumbhash/) inline
with the activity. The picture path carries a per-track cache key, so a whole album costs one
decode per track rather than one per push. Set an Image URL by hand and that picture wins instead.

**Transport buttons** call back into Home Assistant. Each button carries a URL like
`https://<your external URL>/api/pushward/media/<subentry>/next?token=<secret>`; pressing it POSTs
silently (no app opens) and the integration runs `media_player.media_next_track` on the player. Only
the buttons the player advertises through `supported_features` are sent, so a card never shows a
button that would fail on press. `play_pause` needs both the play and pause capabilities, which is
what Home Assistant's own `media_play_pause` service requires.

Two things worth knowing before you leave the buttons on:

- The callback **cannot** use your Home Assistant login: the request comes from the phone with only
  what the notification carried. The per-player token in the URL is the whole credential, so anyone
  who gets hold of that URL can drive that player - and run the favorite script, if you configured
  one. Turn **Transport Buttons** off
  for a display-only card; the endpoint then stops answering for that player too, and the next
  update removes the buttons from cards already on a Lock Screen.
- It needs an **https** URL Home Assistant knows about (Settings > System > Network) - the external
  URL normally, though an https internal URL works for phones on the same network or a VPN. Without
  one the buttons are simply left off and a warning is logged once; a plain-http URL counts as none,
  because iOS refuses cleartext requests from the extension that fires these buttons.

The **Favorite Script** option adds a heart button that runs a script you name - media players have
no favorite of their own, so what "favorite" means is up to that script (starring the track in
Spotify, adding it to a playlist, whatever the app supports).

</details>

### Add a tracked widget

A two-step flow mirroring entities. **Step 1** picks the entity, a widget template, and an optional slug override:

| Template | Use case |
|----------|----------|
| `value` | A single numeric value |
| `progress` | A value rendered as a progress bar, or a start/end window that advances on its own |
| `gauge` | A value within a min/max range |
| `status` | A label/icon status (optionally severity-colored), optionally with one mark per entity from a list |
| `stat_list` | Up to 6 rows, each bound to a **separate** entity |
| `trend` | A sparkline of the last 2-48 samples plus the current value |
| `countdown` | Counts down to a date, then shows your expired text |
| `battery` | Up to 8 device rings, each bound to a **separate** entity |
| `schedule` | Up to 48 periods on a timeline (hourly tariffs, delivery windows, shifts) |
| `flow` | What comes in, what buffers it, what is traded, what consumes it |
| `heatmap` | One cell per day for up to 22 weeks, filled from the recorder's daily statistics |

`countdown` here is the widget template, unrelated to the activity template of the same name.

**`trend`, `countdown`, `battery`, `schedule` and `flow` need the PushWard iOS app 1.6.0 or newer,
and `heatmap` 1.30.0 (Android 1.4.0).** The original five (`value`, `progress`, `status`,
`gauge`, `stat_list`) work on every build. iPhone, iPad, watch and Mac builds older than 1.6.0
simply don't see a widget of any other template: PushWard leaves it out of their widget list, and
the rest of the list works as before. Builds from 1.6.0 up to the release that draws a template show
an "update the app" placeholder in its place, and the Android app shows the same placeholder for any
template it doesn't know yet. Update every device on the account to see the new widget, especially
if the account is shared with a device you have not opened in a while.

**Step 2** configures the widget (publishing widgets requires the `widgets` key permission).

<details>
<summary><b>All widget Step 2 fields</b></summary>

| Field | Description |
|-------|-------------|
| Widget Name | Display name |
| Value Attribute | Source attribute (value/progress/gauge); blank = entity state |
| Unit | Display unit (value/progress/gauge/heatmap; heatmap defaults to the entity's unit) |
| Min / Max Value | Gauge range bounds (default: 0-100); optional on trend and heatmap |
| Severity | "", info, warning, critical, success (status template) |
| Checks | Entities shown as one mark each, with an optional label, max 20 (status). See [Status checks](#status-checks) |
| Stat Rows | Rows binding a separate entity to a stat (label, entity, attribute, unit, timer, progress entity), max 6 (stat_list) |
| Trend History | Minutes of recorder history to seed the sparkline on start; 0 skips the seed (trend) |
| Start / End Date Attribute | Attributes holding the window ends (countdown, progress) |
| Expired Text | Shown once the end date passes, max 64 chars (countdown) |
| Devices | Rows binding a separate entity to a battery ring, max 8 (battery) |
| Period Attributes / Start Key / Value Key | Where to read the period arrays and their keys (schedule) |
| Low Band Maximum / High Band Minimum | Optional band thresholds; leave both empty to let the app derive them (schedule) |
| Flow Nodes | Rows binding a separate entity to a slot, max 3 inputs (flow) |
| Weeks | How many weeks of days the grid holds, 1-22, default 22 (heatmap) |
| Daily Value | Which daily statistic fills a cell: change, mean, max or min (heatmap) |
| Style | Not set (default), Standard, Bold or Classic, for every size and per size; plus Row Density on stat_list and Segments on progress and gauge. See [Style](#style) |
| Label / Label Attribute | Static label or an entity attribute |
| Subtitle Attribute | Subtitle text from an attribute |
| Timer Entity / Attribute / Style | Render the subtitle as a live countdown or count-up |
| Icon / Icon Attribute | Static MDI/SF Symbol or an entity attribute |
| Accent / Background / Text Color (+ Attribute) | Colors, static or from an attribute |
| Tap Action URL / Foreground | Deep link opened when the widget is tapped |
| Trigger Mode | `event` (state-change) or `poll` |
| Poll Interval | Seconds between re-evaluations in poll mode (10-3600, default 60) |
| Stale After | Seconds before the widget greys out; blank = never (60-604800) |

</details>

#### Style

Every template can be drawn in three styles: **Standard** (the default), **Bold**, a different take on the
same data, and **Classic**, the layout from before the redesign.

The collapsed **Style** section sets the style for every size, and below it one per size: Small, Medium and
Large for the Home Screen, and Lock Screen for every Lock Screen widget (iPhone only; Android has none). A
size left on **Not set** uses the style above it. On `stat_list` the same section has **Row Density** (Auto,
Compact or Comfortable), again for every size and per size.

Leave a field on Not set and nothing is sent for it, so whatever is picked for that widget in the PushWard
app applies (Standard and Auto if nothing is). Anything set here overrides the in-app choice for that size,
and the app shows it as locked. Setting a field back to Not set clears it on the server at the next push.
Moving a widget off `stat_list` drops its Row Density. Home Assistant sends the whole widget again on every start
and reload, so a style or density another client set on the same widget is replaced by what is set here.

On `progress` and `gauge` the section also has **Segments**: 2 to 10 cuts the bar, or the gauge ring, into that
many equal parts. Empty is the default look (a gauge's four quarters). It is only sent while set, and moving the
widget to another template drops it. The apps draw it from 1.34.0 (Android 1.8.0); older builds ignore it and keep
drawing the plain bar or ring.

#### Status checks

A `status` widget can carry a row of marks, one per entity: give it **Checks**, up to 20 rows of an entity and an
optional label (blank uses the entity's friendly name, cut to 32 characters). The mark's severity comes from the
entity's state: a binary sensor that is `on` is a warning, or critical for the `problem`, `safety`, `smoke`, `gas`,
`carbon_monoxide`, `moisture` and `tamper` device classes; `off` is success. The `connectivity` class is the other
way round (a ping sensor that answers is `on`): `on` is success, `off` a warning. A `cover` (most garage doors) is
success while `closed` and a warning otherwise, and a `lock` is success while `locked`, critical when `jammed` and a
warning otherwise (`unlocked`, `open`, `opening`). An entity that is unavailable or unknown is a warning, so a door
sensor with a flat battery doesn't read as closed. Any other domain is info.

While Home Assistant starts, a status widget with checks sends nothing; it goes out once Home Assistant has
started. For the first 5 minutes after that, a check whose entity is not there yet (no state, or only the
`restored` placeholder Home Assistant shows until the entity's integration adds it) is left out of the marks and the
count, so a restart or an integration that loads a little late never reads as "3 of 3 need attention". After the 5
minutes it is a warning like any unavailable entity, so an integration that failed to load, such as a dead Zigbee
coordinator, shows up: the widget sends once more when the window ends, and only if that changed anything.

The rows keep their order, and a change of any one entity sends the whole list again. Each change of a listed
entity that changes the widget is one widget update, and the free plan has a monthly widget update limit (the
[account sensors](#account-sensors) show yours and what is left). In the default `event` Trigger Mode the
integration only skips a render identical to the last one, so a few door contacts in daily use can spend a free
month in a day or two; `poll` mode sends at most one update per Poll Interval. Leave Label and Severity
empty and the widget fills them from the checks: the worst check's severity and a count such as
"2 of 7 need attention" (or "All 7 OK"), in Home Assistant's language. Set either one and yours is sent instead.
The form for seven door and window contacts:

```yaml
Entity:    binary_sensor.front_door
Template:  status
Checks:
  - entity: binary_sensor.front_door
  - entity: binary_sensor.back_door
  - entity: binary_sensor.garage_door
    label: Garage
  - entity: binary_sensor.kitchen_window
  - entity: binary_sensor.living_room_window
  - entity: binary_sensor.bedroom_window
  - entity: binary_sensor.bathroom_window
Stale After: 3600
```

Start a status widget on a group helper or an old-style `group.*` entity and Checks comes filled with its binary
sensors, covers and locks: the first 20, labels blank so each shows its name. Other members, such as switches,
lights or people, always count as info, so they are left out, and a group with none of the three gets no checks.
A group with any of them also gets `status` suggested. The list is filled only when a widget becomes a status
widget (added, or switched to status from another template); after that they are ordinary rows, and reconfiguring
an existing status widget never changes its checks, even when it has none.

The marks need PushWard 1.34.0 on iPhone, iPad, watch and Mac, or 1.8.0 on Android. Older builds keep drawing
the plain status widget, which is why the label and severity are still sent. Set **Stale After** too: a widget
whose sensors stop reporting then greys out instead of showing their last state. Its heartbeat costs widget updates
of its own, see [Staleness and the heartbeat](#staleness-and-the-heartbeat).

#### Battery rings

Each row binds one entity: **Name**, **Entity**, and optionally an **Attribute** (blank reads the state),
a **Charging entity** (a binary sensor; `on` overlays the bolt), an **Icon** and a **Color**. Leave the name
blank to fall back to the entity's friendly name. The level is clamped to 0-100, and a row whose entity is
unavailable or non-numeric is skipped rather than failing the whole widget, so one flat sensor doesn't take
the board down with it.

#### Flow slots and signs

A flow row's **Slot** decides where it renders: up to three `input` rows, plus one each of `output`,
`storage` and `exchange`. `Rate` comes from the row's entity (or its attribute); `Total entity` supplies a
cumulative total for the day and `Level entity` a 0-100 fill for a storage node.

The sign convention is yours to choose, but the app's rendering assumes the energy one: **exchange is positive
inbound** (importing) and negative outbound (exporting), and **storage is positive while filling** and
negative while draining. Nothing in the template is energy-specific though - water, data and money use the
same four slots.

#### Schedule periods

**Period Attributes** is a comma-separated list of attributes on the tracked entity, each holding a list of
period dicts. They are concatenated in the order given, sorted by start, and de-duplicated (a later array
wins on a repeated start, which is what a tomorrow array overlapping today's tail wants). Nordpool is the
usual source:

```yaml
Period Attributes: raw_today, raw_tomorrow
Period Start Key:  start
Period Value Key:  value
```

Set **Low Band Maximum** and **High Band Minimum** to colour the bands yourself; leave both empty and the app
derives them from the range you posted. Past 48 periods the oldest are dropped first, keeping the period
covering now plus everything after it.

#### Trend history

A trend widget needs at least two points before it can render, so a brand-new one defers its first push until
a second sample arrives. Set **Trend History** to seed it from the recorder instead: entities with a
`state_class` read pre-aggregated statistics, the rest read raw states. The buffer keeps up to 300 samples,
downsampled to the 48 the wire allows, and persists across restarts so a reload doesn't flatten the chart.

#### Heatmap days

A `heatmap` widget reads its cells from the recorder's long-term statistics (the daily period), so the
entity needs statistics: a sensor with a `state_class`. The flow refuses one without. Each cell is one
local day, oldest first, ending today; a day the recorder has nothing for is sent as `null`, which the
app draws as an empty cell rather than a zero.

**Daily Value** picks the statistic. `change` is how much a total grew that day, for `total_increasing`
sensors such as energy, water or steps; `mean`, `max` and `min` are for measurements such as temperature.
The flow preselects `change` when the entity has a sum statistic and `mean` otherwise, and refuses a value
the entity's statistics don't carry. The headline number is today's cell, the label and unit default to
the entity's own, and Min / Max Value pin the color scale (leave them empty to scale from 0 to the
largest day).

Statistics are compiled once an hour, so today's cell holds the hours compiled so far and trails the live
state by about an hour at most. The widget reads them when it starts, on a manual refresh and five minutes
past every hour (after that hour is compiled; the 00:05 read starts the new local day). A state change
does not read the recorder, since the statistics cannot have moved before the next compile; the one
exception is the first change after local midnight, which starts the new day's cell. An update is only
sent when a daily value actually moved. If the entity's history goes away, the widget stops sending
and logs one warning instead of pushing an empty grid.

The live state does not matter: the widget keeps sending while the entity is unavailable (an
inverter's energy sensor at night) and after it is removed, as long as its statistics have a number.
Home Assistant keeps the entity's name and unit on an unavailable state, so the label and unit stay
the same; once the entity has no state at all, only the configured Label and Unit are sent.

#### Self-advancing progress

Give a `progress` widget a **Start Date Attribute** and an **End Date Attribute** and the bar advances on the
device between pushes, with no quota cost. Send a value as well when you have one - older app builds only
read the value.

#### Timers

**Timer Entity / Attribute / Style** renders the subtitle as a live countdown (future date) or count-up (past
date), re-rendered on the device itself rather than by a push. `timer` ticks like `01:23:45`; `relative` shows coarse
units like `2 min`. Stat rows get the same treatment per row: set a row's **Timer** and, when its value parses
as a date, it renders as a timer while the plain string stays as the fallback.

#### Staleness and the heartbeat

**Stale After** tells the app how long after the last update the widget should render as stale. Because that
clock keeps running even when nothing in HA changes, setting it also arms a heartbeat: every `stale_after / 2`
seconds (minimum 30) the integration re-sends the current content. Identical content is a no-op server-side
that re-stamps `updated_at` without pushing to the device.

**Each heartbeat still spends one widget update from your quota**, so keep the value at 3600 or above unless
you genuinely need a tighter freshness window - 3600 costs about 1,440 widget updates a month per widget.
Leave the field blank and the widget is never marked stale and no heartbeat runs.

A stat row's **Progress entity** draws a bar under that row: its state is read as a 0-100 percent when the entity's
unit is `%` or the number is above 1, and as a 0.0-1.0 fraction otherwise. A row whose progress entity is
unavailable or not a number shows no bar. The bar needs PushWard 1.33.0 (Android 1.7.0); older builds show the row
without it.

How many `stat_list` rows are visible depends on the widget size. By default a medium or large Home Screen widget shows all 6 rows; the small widget shows 4 and the Lock Screen rectangular shows 3, packing in up to 6 when every value is very short (for example a single status glyph). You can change Row Density per widget in the PushWard app, or here under [Style](#style): Compact packs two columns to show up to 6 rows on any size (labels may truncate on the small placements), and Comfortable keeps a single column with larger rows. To see all 6 rows with full labels, use a medium or large widget, or set Compact.

### Add a tracked to-do list

**Settings > Devices & Services > PushWard > Add tracked to-do list** picks a to-do list (any `todo` entity, such as a Local To-do list). Every open item on it with a due date gets a PushWard scheduled notification: the item's title is the push title, its description (or the list name) the body.

| Option | Default | What it does |
|--------|---------|--------------|
| To-do list | | The `todo` entity to follow. Each list can be tracked once |
| Remind before due | 0 min | Send the reminder this long before the due time (up to 7 days) |
| Time for date-only items | 09:00 | An item with a due date but no time is reminded at this time on that day |
| Notification level | active | passive, active or time-sensitive |
| Done button | on | Adds a Done button to the reminder; tapping it completes the item in Home Assistant |
| Take back reminders when done | off | Removes a reminder that already went out from your devices once its item is completed or removed |
| Most reminders scheduled at once | 10 | Only the soonest items are scheduled; the rest follow as those go out (the account holds at most 25 pending scheduled notifications across everything) |

How it stays in step:

- Adding or editing an item (title, description, due date) schedules or replaces its reminder right away; completing or deleting it cancels the reminder. PushWard sends the push at its time, so it arrives even if Home Assistant is offline then.
- An item due more than 365 days out is scheduled once it comes within range. An item whose reminder time has already passed gets its reminder within a minute, unless it is more than 90 minutes past due; then it gets none.
- If you stop a reminder in the PushWard app, the item stays open and gets no new reminder until you change its due date or time. Renaming an item whose reminder already went out does not send it again either.
- After a reminder goes out, the item stays open for you to tick off. With the Done button, a tap within 24 hours completes it. The tap reaches Home Assistant through the same long-poll as the [`pushward_notification_action` event](#the-pushward_notification_action-event); a reminder it does not track (one made by an older version, or any while that long-poll has stopped on an error) is watched on its own, a long-lived request at a time for the first hour, then a quick check every 5 minutes.
- With **Take back reminders when done** on, a reminder that already went out is taken back once its item is completed (in Home Assistant or with the Done button) or deleted, the way [`pushward.clear_notification`](#pushwardclear_notification) does it. That is best effort: the Apple Watch keeps the reminder, and so does PushWard on iPhone, iPad or Mac before 1.20. Home Assistant forgets a sent reminder 90 minutes after the item's due time, or 24 hours after the send with the Done button on if that is later, so an item completed after that keeps its reminder. Moving an item to a later due time does not take back the reminder that went out for the earlier one, so if you complete the item before its new reminder goes out, the earlier one stays. An item completed around its reminder time is taken back only once PushWard reports that reminder sent, so the retract almost always reaches your devices after the reminder (PushWard reports it sent just before it pushes it). If PushWard has not sent it yet, Home Assistant cancels it and looks again 10 seconds later, taking it back only if it went out in the meantime; each look counts as one of the 3 tries below. Unticking an item whose reminder was taken back, or canceled this way, sends the reminder again within a minute, unless the item is more than 90 minutes past due. PushWard allows 10 retracts a minute per account, 5 at once, and Home Assistant keeps under that across all its lists; it stops at the first retract that fails and tries each reminder up to 3 times. The rest wait for the next sync, at the latest an hour later.
- The pairing between items and reminders is kept in Home Assistant's storage, not in the item, so notes synced to other apps stay clean. Removing the list (or the integration) cancels its pending reminders.

### End-to-end encryption

With an encryption key set, Home Assistant seals the title, subtitle, body and URL of every notification it sends, and PushWard only stores and forwards an envelope it cannot open. Your devices decrypt it with the same key.

1. In the PushWard app (1.17 or later), open **Settings > End-to-End Encryption**, create a key and copy it.
2. In Home Assistant, open **Settings > Devices & Services > PushWard > Configure** and paste it. The form shows its Key ID, which should match the one in the app.

The form never shows the stored key: leaving the field empty keeps the key in use, pasting another one replaces it, and **Remove the encryption key** turns encryption off. An `hlk_` integration key pasted here is refused.

An organization's integration key encrypts the same way, with the organization's key in place of your own. The organization's admin creates that key (for example with `pushward e2e generate`; **Create Key** in the app makes a personal key instead) and hands it out, and members add it in PushWard 1.18 or later under **Settings > End-to-End Encryption > Organization Keys** by scanning its QR code or pasting it. Members without it see a locked notification on 1.17 or later, older builds the placeholder text. If PushWard turns encryption for organizations off, it answers every encrypted send from an organization's key with `422 notification.encryption_unavailable`: the action fails, and to-do reminders refused that way raise a repair issue. Remove the encryption key, or use a personal integration key until it is back on; either change sends the refused reminders again. If you wait instead, reminders refused meanwhile are not resent on their own once it is back on: reload the entry or edit the items to send them. More in <https://pushward.app/docs/notifications/encryption#organizations>.

Only those four fields are encrypted. Level, sound, volume, thread and collapse ids, source, media and icon URLs, metadata, actions, typed replies and the acknowledged-alert settings (`tags`, `callback_url` and the button's `action_title`) stay readable to PushWard, which needs them to deliver the push, and Live Activities and widgets are not encrypted at all. PushWard and Apple also still see when a notification was sent and to which account.

Some side effects:

- `send_notification` and to-do reminders are sealed whether they go out now or are scheduled. Notifications scheduled before you set or change the key go out the way they were queued.
- The server cannot check sealed text, so the integration does it first: an empty title or body, a blocked URL scheme, or text too long to encrypt fails the action call instead of reaching PushWard. The envelope fits about 2.2 KB of text (title, subtitle, body and URL together), well under the plain-text limits, so a long body that worked before may need trimming. Text in scripts like Hindi or Chinese takes three bytes a character, so it runs out sooner. To-do reminders are cut to fit instead, the description first and then the title.
- A device without the key, or with an app older than 1.17, shows "Encrypted notification" in place of the text.
- The key is stored on the config entry next to the integration key. Diagnostics leave it out and show only the Key ID.

The envelope format and test vectors are described at <https://pushward.app/docs/notifications/encryption>.

## Account sensors

Each config entry registers **5 sensors** under one service device named after the entry, fed by a coordinator that polls `GET /auth/me` every **15 minutes**. They report your account's own consumption against its plan limits (these sensors stay *unavailable* on older servers that don't return usage to integration keys):

| Sensor | State | Attributes |
|--------|-------|------------|
| Notifications used | Count this period (`TOTAL_INCREASING`) | `limit`, `remaining`, `percent_used`, `period`, `resets_at`, plus `used_this_month`, `daily_resets_at` on premium |
| Live Activity updates used | Count this period | `limit`, `remaining`, `percent_used`, `period`, `resets_at` |
| Widget updates used | Count this period | `limit`, `remaining`, `percent_used`, `period`, `resets_at` |
| Emails used | Count this period | `limit`, `remaining`, `percent_used`, `period`, `resets_at` |
| Subscription tier | `free` or `premium` (ENUM) | - |

On premium, uncapped resources report `limit: unlimited`, and the notifications counter switches to a daily cap (hence `used_this_month` / `daily_resets_at`).

## Notify entity

Each entry also gets a notify entity on the same device, named after the entry: `notify.pushward_push_notification` for an entry titled PushWard. It takes `notify.send_message`:

```yaml
- action: notify.send_message
  target:
    entity_id: notify.pushward_push_notification
  data:
    title: Washer
    message: The washer is done.
```

It can also be a member of a notify group with other notify entities. The Companion app's `notify.mobile_app_*` is a legacy notify service, not an entity, so it cannot sit in the same group.

The message goes out like a `pushward.send_notification` with only a title and body, so an [encryption key](#end-to-end-encryption) seals it (a message too long for the sealed envelope is shortened to fit) and a used-up notification quota refuses it. PushWard needs a title and `notify.send_message` doesn't always carry one; without it the title is your Home Assistant's name from **Settings > System > General** ("Home" unless you changed it), so the phone shows which home sent it. For levels, links, buttons or scheduling use `pushward.send_notification`.

## Pause switch

Each entry also gets a switch on the same device, `switch.pushward_pause_notifications` for an entry titled PushWard. On mutes everything except critical alerts on every device of the account, silently and until you turn it off: notifications still land in the app's list but make no sound, banner or screen wake, no new Live Activity starts and running ones update without sound. Turning it on while everything is already paused (in the app, with an end time or with notifications off) keeps that pause as it is; a pause of only notifications or only Live Activities gets the full pause added beside it. Off removes that mute again, also one set in the PushWard app or by `pushward.mute` with target `*`. A mute with an end time turns the switch off when it ends. The daily quiet hours you can set in the app are a separate schedule; they neither turn the switch on nor go away when you turn it off.

The state is read from PushWard at setup, after each change and every 15 minutes, so a mute set in the app can take up to 15 minutes to show. The key needs **Account** set to **Full management** in the app (**Settings > Integration Keys**) to turn the switch on and off; at **Read** the switch shows its state but a toggle fails with an error. Without the Account permission the switch stays unavailable, the log says why once per start and everything else keeps working. Once you grant it the switch comes back within half an hour, or at once when you reload the entry. A switch you disable reads nothing from PushWard.

```yaml
- alias: Quiet while everyone is away
  triggers:
    - trigger: state
      entity_id: zone.home
      to: "0"
  actions:
    - action: switch.turn_on
      target:
        entity_id: switch.pushward_pause_notifications
```

## Blueprints

Four automation blueprints for jobs around the house. Import one, pick your entities in the form and the automation is ready; none of them needs a tracked entity.

- Washer, dryer or dishwasher: a countdown driven by a smart plug's power reading (or the appliance's own remaining time), then a "Washer is done" notification. [![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmac-lucky%2Fpushward-hass%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpushward%2Fwasher_countdown.yaml)
- EV charging: a battery gauge with your target marked, ending with a notification at the target or wherever charging stopped. [![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmac-lucky%2Fpushward-hass%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpushward%2Fev_charging.yaml)
- 3D print: progress and time left while it prints, then a notification saying it finished or failed. The defaults fit Bambu Lab; the description has the values for OctoPrint and PrusaLink. [![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmac-lucky%2Fpushward-hass%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpushward%2Fprint_progress.yaml)
- Door or garage left open: a notification with Close and Ignore buttons, taken back again if the door closes before anyone answers. [![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmac-lucky%2Fpushward-hass%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpushward%2Fdoor_with_buttons.yaml)

The first three are Live Activities on iPhone and Live Updates on Android. They need a key that can send Live Activities and notifications, and a slug inside the key's scope: the defaults (`ha-washer`, `ha-ev-charging`, `ha-print`) fit the suggested `ha-*`. Every activity update counts toward your Live Activity updates, 250 a month on the free plan. The washer sends three per cycle, more when its remaining time sensor changes its mind (a later finish only once it is 10 minutes off) or the cycle runs past the expected length (one about every 8 minutes past it). At three times the expected length, or three hours past it (or past the finish its remaining time sensor first reported) if that is later, it lets the cycle go with a notification saying why, so a plug that stops reporting can't spend them all. The EV and print ones send one every 5 points unless you change that in the form, and the print one lets a printer go after 6 hours without printing (offline, idle). Once those run out the activities stop, but the notifications at the end still go out: they count toward your notifications instead. The door one needs version 0.55.0 or later of the integration.

Blueprints import from `main`, so a fix reaches you when you re-import (**Settings > Automations & scenes > Blueprints**, the three-dot menu, **Re-import blueprint**). Your automations keep their inputs.

## Services

All services live in the `pushward` domain. There are 29 in total: the sixteen described below plus a per-template `update_activity_<template>` for each of the 13 activity templates (and the deprecated `update_activity` alias).

### Choosing the account

Every action except `generate_thumbhash` takes an optional `config_entry_id` (**Account** in the UI): one entry id, or a list of them in YAML. With a single PushWard entry you never need it. With [more than one](#more-than-one-account), leaving it out does this:

| Action | Without `config_entry_id` |
|--------|---------------------------|
| `create_activity`, `update_activity_<template>`, `end_activity`, `delete_activity`, `widget_refresh`, `delete_widget` | every account |
| `send_notification` | every account; name one to read the response |
| `cancel_notifications` | a `tag` is canceled on every account; a `notification_id` needs one |
| `clear_notification`, `mute`, `unmute` | every account |
| `get_notification_answer`, `list_scheduled_notifications`, `cancel_scheduled_notification`, `send_email` | fails until you name one |

Notification ids belong to the account that sent them, hence the single-account rows. `send_email` goes to the address you give it, so sending it from every account would only deliver copies. When one account fails (quota, missing permission) the others still get the call, and the action raises the first error once they are done.

### Links into Home Assistant

A tap or button `url` that starts with a single `/`, like `/lovelace/kitchen` or `/api/webhook/close-valve`, is a path on your Home Assistant. Before the call goes out it becomes a full URL on Home Assistant's external URL (**Settings > System > Network**, Internet), or on the Home Assistant Cloud URL when no external URL is set. The internal URL is never used, since the phone may be away from home when someone taps. Without either, the action fails and says so. Full URLs (`https://...`, `homeassistant://...`) are sent as they are.

That covers `url` and the action `url`s of `send_notification`, and `url`, `secondary_url`, `tap_action`, `url_action`, `secondary_url_action`, board tiles' `url_action`, media `controls` and approval `options` on the activity update actions. `media`, `icon_url`, `image_url` and `callback_url` still take full URLs only. To open a dashboard in the Companion app rather than the browser, keep using `homeassistant://navigate/lovelace/kitchen`.

Silent buttons need https. Media controls, approval options, and every action object or notification button without `foreground: true` are requests the phone sends in the background; iOS refuses cleartext for them and Android drops the button. With an `http://` external URL such a path goes out on the Cloud URL instead, and without Home Assistant Cloud the action fails. Plain `url` / `secondary_url` strings and `foreground: true` actions open in the browser, so they may stay on http. A dashboard path on an action without `foreground: true` is fetched in the background, not opened.

A path to a webhook makes a silent button. Give it `method: POST` (media controls and approval options already default to POST), because a webhook trigger only takes POST and PUT unless you change `allowed_methods`. The request arrives through the external or Cloud URL, so the trigger needs **Only accessible from the local network** turned off. With the default `local_only: true` Home Assistant answers 200, logs "Received remote request for local webhook", and the automation never runs.

```yaml
- action: pushward.send_notification
  data:
    title: Water leak
    body: Kitchen sensor is wet
    actions:
      - id: close
        title: Close valve
        url: /api/webhook/close-valve
        method: POST

# the automation behind it
- triggers:
    - trigger: webhook
      webhook_id: close-valve
      allowed_methods: [POST]
      local_only: false
  actions:
    - action: valve.close_valve
      target:
        entity_id: valve.main_water
```

### `pushward.create_activity`

Create a new activity.

| Field | Required | Description |
|-------|:--------:|-------------|
| `slug` | Yes | Unique activity identifier |
| `name` | Yes | Display name on the phone |
| `priority` | No | 0-10 (default: 1) |
| `ended_ttl` | No | Seconds after end before auto-delete (1-2592000) |
| `stale_ttl` | No | Seconds of inactivity before auto-end (1-2592000) |
| `dismissal_ttl` | No | Seconds after end before the ended activity auto-dismisses from the Lock Screen (0-14400) |

### `pushward.update_activity_<template>`

Push a content update to an existing activity. There is **one action per template**:
`update_activity_generic`, `update_activity_countdown`, `update_activity_steps`,
`update_activity_alert`, `update_activity_gauge`, `update_activity_timeline`,
`update_activity_board`, `update_activity_log`, `update_activity_media`,
`update_activity_approval`, `update_activity_checklist`, `update_activity_code`,
`update_activity_queue`, so the UI shows only
the fields that template supports (Home Assistant cannot hide service fields based on another field's value, so a single
action with collapsed sections would always surface every template's fields). The template is
implied by the action name; you no longer pass a `template` field.

**Common fields** accepted by every `update_activity_*` action:

| Field | Required | Description |
|-------|:--------:|-------------|
| `slug` | Yes | Activity identifier |
| `state` | Yes | `ongoing` or `ended` |
| `state_text` | No | Display text |
| `subtitle` | No | Subtitle text |
| `compact_label` | No | Up to 4 characters that replace the template's default in the compact view. On iPhone it is the Dynamic Island's leading ear, in place of the icon, the steps ring, or the timeline high/low stack (the minimal presentation ignores it); on Android 16 QPR2 and later it is the status-bar chip text |
| `compact_trailing_label` | No | Up to 4 characters for the compact trailing ear, in place of what that template shows there (the step counter, the timer, a value). Wins over `compact_trailing_icon` |
| `compact_trailing_icon` | No | SF Symbol or `mdi:` icon for the trailing ear, tinted with `accent_color`. The name may use letters, digits, '.', '-', '_' and ':' (max 128 chars) |
| `icon` | No | SF Symbol or MDI icon |
| `progress` | No | 0.0-1.0 |
| `completion_message` | No | End display message |
| `accent_color` / `background_color` / `text_color` | No | Hex or named color |
| `remaining_time` | No | Seconds remaining |
| `sound` | No | default, chime, alert, success, warning, bell, ding, buzz, notification |
| `priority` | No | Per-update priority override (0-10) |
| `ended_ttl` | No | Seconds after end before auto-delete (1-2592000) |
| `stale_ttl` | No | Seconds of inactivity before auto-end (1-2592000) |
| `dismissal_ttl` | No | Seconds after end before auto-dismiss from the Lock Screen (0-14400) |
| `url` / `secondary_url` | No | Tap-target URLs (http(s) **or** a custom scheme like `homeassistant://`) |
| `tap_action` | No | Whole-activity tap target / silent webhook as an object; see [Action objects](#action-objects) |
| `url_action` / `secondary_url_action` | No | Primary / secondary button as an object (adds `title`, `icon`); see [Action objects](#action-objects) |

> **Action objects** <a id="action-objects"></a>: `tap_action`, `url_action`, and
> `secondary_url_action` take `{ url, foreground, method, headers, body }` (the button forms
> also accept `title` and `icon`). `url` is required and may use any scheme except
> `javascript`/`data`/`file`/`vbscript`; `method`/`headers`/`body` turn the action into a
> silent HTTP webhook and are only valid on an `http(s)` URL. The legacy `url`/`secondary_url`
> strings remain as a shorthand for a plain tap target.

> **The trailing ear.** `compact_trailing_label` and `compact_trailing_icon` work on every
> template, and `""` puts the template's own content back. They need PushWard 1.19.1 or later
> on the phone; older builds ignore them. A Steps card following a plane overhead, with the
> aircraft type on the left and the kind of flight on the right instead of `2/2`:
>
> ```yaml
> - action: pushward.update_activity_steps
>   data:
>     slug: overhead-flight
>     state: ongoing
>     state_text: Airborne
>     total_steps: 2
>     current_step: 2
>     compact_label: "A359"
>     compact_trailing_icon: "mdi:airplane-takeoff"
> ```

**Template-specific fields** added by the matching action:

| Action | Extra fields |
|--------|--------------|
| `update_activity_generic` | `live_progress`, `image_url`, `image_shape`, `image_thumbhash` |
| `update_activity_countdown` | `end_date`, `duration`, `start_date`, `warning_threshold`, `alarm`, `snooze_seconds`, `direction`, `goal`, `show_ruler`, `paused` |
| `update_activity_steps` | `total_steps` (max 64), `current_step`, `step_labels`, `step_rows`, `step_weights`, `step_colors`, `duration`, `live_progress`, `image_url`, `image_shape`, `image_thumbhash` |
| `update_activity_alert` | `severity`, `fired_at` |
| `update_activity_gauge` | `value`, `min_value`, `max_value`, `unit`, `thresholds` (up to 4) |
| `update_activity_timeline` | `value`, `unit`, `units`, `scale`, `decimals`, `smoothing`, `thresholds`, `history` |
| `update_activity_board` | `tiles` |
| `update_activity_log` | `lines` |
| `update_activity_media` | `media_title` (max 128), `playback_state`, `position_seconds`, `duration_seconds`, `position_at`, `volume`, `favorite`, `controls`, `image_url`, `image_shape`, `image_thumbhash` |
| `update_activity_approval` | `options` (2-4 answer buttons), `source` (max 24), `details` (up to 2 label/value rows), `on_expire`, `end_date` |
| `update_activity_checklist` | `items` (1-8 rows, each `{ id, label, checked? }`), `auto_end` |
| `update_activity_code` | `code` (required, 1-16 characters), `qr` (max 84 bytes), `end_date`, `sensitive` |
| `update_activity_queue` | `rows` (1-8, each `{ label, status?, progress?, value? }`), `row_progress`, `order`, `auto_end`, `url_action`, `secondary_url_action` |

> **`board` / `log` / `media` / `approval` use a lean schema.** They render no progress bar and no
> whole-activity button slots, so `update_activity_board`, `update_activity_log`,
> `update_activity_media` and `update_activity_approval` accept only the labels (`state_text`,
> `subtitle`, `compact_label`, `compact_trailing_label`, `compact_trailing_icon`, `icon`), appearance
> (`completion_message`, the colors, `sound`, `priority`, the TTLs
> `ended_ttl`/`stale_ttl`/`dismissal_ttl`), the whole-activity `tap_action`, and their template
> fields (`tiles` / `lines` / the media fields / the approval fields), **not** `progress`,
> `remaining_time`, `url`, `secondary_url`, `url_action`, or `secondary_url_action` (board tap
> targets are per-tile via each tile's `url_action`; media buttons live in `controls`; approval
> buttons live in `options`). `tiles` is a list of 1-4 objects
> `{ label, value, unit?, icon?, color?, trend?, url_action? }` (`value` is a string max 16
> chars). `lines` is a list of 1-20 newest-first objects `{ text, at?, level? }` where `level`
> is `info`/`warn`/`error`. `update_activity_checklist`, `update_activity_code` and
> `update_activity_queue` are lean too and also leave out `state_text`: the server writes the
> state text itself (the tick count, the code, the done count). `update_activity_queue` is the
> one lean action that takes `url_action` and `secondary_url_action`.

> `duration` (integer seconds or a string like `"30m"` / `"1h30m"`) is the set-and-forget
> alternative to `end_date`: the server re-anchors `start_date = now` and
> `end_date = now + duration`, which is what lets the app animate the countdown's progress bar.
> Send `end_date` directly for mid-flight updates that must preserve the original timer;
> **if both are sent, `duration` wins** (it overwrites start/end). `timeline`'s `history`
> is a one-time seed (`{ series: [{ timestamp, value }] }`); the server owns the series
> after the first update.

> **Counting up and pausing.** `countdown` (also called Timer) runs either way.
> `direction: up` counts from `start_date` instead of toward an end: leave `start_date` out
> to start now, or give a past timestamp ("asleep since 18:19"). An up timer has no end, so the
> action refuses `end_date`, `duration`, `warning_threshold`, `alarm`, `snooze_seconds` and a
> `completion_message` next to it; leave the message out of `end_activity` for it as well, the
> server refuses that too. `goal` (seconds, or a string like `"2h"`; up only) fills the ruler
> toward a target, and past it the clock turns orange and keeps counting as overtime. The goal
> stays on the slug, so a restarted timer still has yesterday's target: send `goal: null` to
> remove it (an empty string does not work, the server reads it as an empty duration).
> `show_ruler: false` hides the bar in either direction. `paused: true` freezes the clock and
> `paused: false` starts it again. Counting up, the paused time is left out of the count, so
> the start time on the card stays right; counting down, the end moves on by the length of the
> pause. Sending the state the timer is already in changes nothing, so an automation can send
> `paused` on every update; [`pause_timer`](#pushwardpause_timer) sends nothing else. Both
> need PushWard 1.19.0 or newer on the phone: older builds show an up timer as finished and
> keep counting down through a pause.
>
> ```yaml
> - action: pushward.update_activity_countdown
>   data:
>     slug: kid-nap
>     state: ongoing
>     state_text: Asleep
>     direction: up
>     goal: 2h
> ```

> `live_progress` (generic + steps) fills the progress bar smoothly and counts down an ETA to
> the finish time using the remaining-time source; on steps it fills the current step rather
> than the whole run. It needs a remaining-time entity or attribute to anchor the ETA.

> **`media`** is a remote player card: `media_title` is the big line (the activity name is the
> source device, `subtitle` the artist or show), `playback_state` is `playing` / `paused` /
> `stopped` / `buffering`, and the scrubber ticks on the phone from `position_seconds` as
> sampled at `position_at` (unix seconds, defaults to now) while playing. Leave
> `duration_seconds` (max 604800) out for a live stream. `volume` (0.0-1.0) draws a level bar
> and `favorite` fills the heart. `controls` is an object keyed by slot: `previous`,
> `play_pause`, `play`, `pause`, `next`, `stop`, `favorite`, `volume_down`, `volume_up`, plus
> `extra` (a list of up to 3 custom buttons, each with an `icon`). Every slot is an
> [action object](#action-objects) with no `foreground` key at all: an `http(s)` control is
> always a silent webhook (`POST` when no `method` is given), and a custom-scheme URL opens
> that app. A slot set to `null` removes that button again (`controls: null` removes them all;
> the server merges the object). Send `play` and `pause` separately or one `play_pause`
> toggle; the phone picks by `playback_state`. The phone needs PushWard 1.9.0 or newer to
> render the card (older builds show a generic card).
>
> ```yaml
> - action: pushward.update_activity_media
>   data:
>     slug: living-room-player
>     state: ongoing
>     media_title: Snooze
>     subtitle: SZA
>     playback_state: playing
>     position_seconds: 47.5
>     duration_seconds: 214
>     image_url: https://example.com/cover.jpg
>     controls:
>       previous: { url: "https://ha.example.com/api/webhook/pw-prev" }
>       play_pause: { url: "https://ha.example.com/api/webhook/pw-toggle" }
>       next: { url: "https://ha.example.com/api/webhook/pw-next" }
> ```
>
> The webhook triggers behind these buttons need `local_only: false`, see
> [Links into Home Assistant](#links-into-home-assistant).

> **`approval`** is a question card driven entirely by this action (the config flow does not
> offer the template): the question rides `state_text`, `source` (max 24) names
> the producer in the card header, and `details` adds up to 2 `{ label, value }` rows (label
> max 24, value max 64; `[]` clears them). `options` is a list of 2-4 answer buttons
> `{ id, title, style?, icon?, url?, method?, headers?, body? }`: `id` (slug shape, max 64) and
> `title` (max 24) are required, `style` is `primary` / `secondary` / `destructive` (default:
> first primary, rest secondary), and `icon` is required once there are 3 or more buttons (they
> render icon-only then). An option with an `http(s)` `url` is always a silent webhook, exactly
> like a media control (`POST` when no `method` is given, no `foreground`); a custom-scheme
> `url` opens that app. An option **without** a `url` is server-recorded: the server signs an
> answer URL into the button, the first tap lands in the read-only `answer` field
> (`{ option, at, by }`), is pushed to every device, and the activity ends shortly after (a card that walks through
> several questions with `step`/`step_count`, which this action does not send, stays up until
> its last step). The
> recorded answer shows on the card, but this integration never reads an activity back, so to
> react from Home Assistant give each option a `url` pointing at a webhook trigger instead, as
> in the example below. `end_date` is a hard deadline: if nobody has answered by then, the
> server records an expired answer (`by: "expired"`) and ends the card, whatever `on_expire`
> says. `on_expire` only picks the option that answer names. `none` records no option, same as
> leaving `on_expire` out, so it is for dropping a default set earlier, not for switching the
> deadline off. `on_expire` needs `end_date` (already stored or sent along). Recording is all
> the sweep does: it never fires the option's webhook, so an automation behind a `url` option
> runs only on a real tap. This action can move a stored `end_date` but can't remove it; to
> drop the deadline, `delete_activity` and create the card again without one. Options
> and details replace wholesale on update, and a changed `options` set starts a new round (the
> stored answer is cleared; an identical set keeps it) - so a plain update leaves them out.
>
> ```yaml
> - action: pushward.update_activity_approval
>   data:
>     slug: gate-request
>     state: ongoing
>     state_text: Open the gate?
>     source: Home Assistant
>     details:
>       - label: Requested by
>         value: Front gate keypad
>     on_expire: deny
>     end_date: "{{ (now().timestamp() + 600) | int }}"
>     options:
>       - id: approve
>         title: Approve
>         style: primary
>         url: https://ha.example.com/api/webhook/approve-gate
>       - id: deny
>         title: Deny
>         style: destructive
>         url: https://ha.example.com/api/webhook/deny-gate
> ```
>
> Each tapped option POSTs to its webhook from the phone, outside your LAN, so the matching
> automation must allow remote requests:
>
> ```yaml
> - triggers:
>     - trigger: webhook
>       webhook_id: approve-gate
>       allowed_methods: [POST]
>       local_only: false
>   actions:
>     - action: cover.open_cover
>       target:
>         entity_id: cover.front_gate
> ```

> **`checklist`** is a short list people tick off from the Lock Screen, the Dynamic Island, the
> watch, the Mac or the Android notification, driven entirely by this action (the config flow does
> not offer the template). `items` is a list of 1-8 rows `{ id, label, checked? }`: `id` is 1-16
> letters, digits, `-` or `_` and unique in the list, `label` is at most 40 characters. The list
> replaces the stored one on every call, like board tiles. While the list is ongoing, leave `checked`
> out of a row to keep whatever tick the server already has for that id, so re-sending the list
> doesn't undo a tick made on the phone; `true`/`false` sets it. Once every row is ticked the server
> ends the activity a few seconds later.
>
> `auto_end: false` turns that off: a fully ticked list stays up and reads "All done" until you call
> `pushward.end_activity` (or its `stale_ttl` runs out). Leave `auto_end` out of a later call and the
> server keeps what it has; `true` puts the default back, and on a list that is already all ticked it
> ends a few seconds later.
>
> An ended list works differently: a call with `state: ongoing` starts a new run, and every row sent
> without `checked` starts unticked. An automation that re-sends the list on a repeating schedule
> therefore brings it back, all unticked, on every device once someone ticks the last row. Send the
> list once per run instead (a morning trigger, say), or keep the ticks in Home Assistant as described
> below and send `checked` for every row, `true` for the ones that are done.
>
> Home Assistant does not learn about ticks. This integration never reads an activity back, so a
> tick on the phone changes the card and nothing in Home Assistant, and there is no event or entity
> for it. If an automation needs to know, keep the list in Home Assistant instead (a to-do list, or a
> few `input_boolean` helpers) and send the rows' state from there; reading ticks back may come later
> by syncing a to-do entity. The list needs PushWard 1.30.0 on iPhone, iPad, watch and Mac, or 1.4.0
> on Android; older builds show a generic card with the count ("2 of 3").
>
> ```yaml
> - action: pushward.update_activity_checklist
>   data:
>     slug: morning-routine
>     state: ongoing
>     subtitle: Before 9:00
>     icon: checklist
>     items:
>       - id: meds
>         label: Take vitamins
>       - id: plants
>         label: Water the plants
>       - id: bins
>         label: Bins out
>         checked: true
> ```

> **`code`** shows one line of code to type or read out: a parcel locker pickup code, a gate code
> for guests, a device login code. `code` is required on every call, 1-16 characters with no line
> break, drawn exactly as sent (spaces and dashes too); a template that renders a number is fine,
> it goes out as text. Quote a code typed straight into YAML, though: unquoted, `012345` is read
> as an octal number and sent as `5349`. `qr` is an optional payload the Lock Screen draws as a QR code next to it,
> at most 84 bytes. With `end_date` the card counts down, and the server ends the activity itself
> once it passes, so nothing has to call `end_activity`. A new code drops the stored `qr` and
> `end_date` unless the same call sends them, so send them with every code that has them. Resending
> the same code keeps both; send `qr: null` or `end_date: null` to take one off an unchanged code. The card has no buttons; `tap_action` still works.
>
> `sensitive: true` keeps the code off the Lock Screen (six dots instead), the Dynamic Island, the
> watch, the Android lock screen (the whole card is hidden while the phone is locked) and status bar
> chip, and every alert, which reads the subtitle instead (or the activity name). The PushWard app
> and the Mac show it. Leave `sensitive` out of a later call and the code stays hidden; only an
> explicit `false` shows it again. A card made anew (after the last one ended and was removed, or
> another template used the slug) starts unhidden, so send `sensitive: true` on every call for a
> private code.
>
> A parcel waiting in a locker. Sensor and attribute names depend on the InPost integration you
> run, so the ones below are placeholders: look yours up in **Developer Tools > States**.
>
> ```yaml
> - action: pushward.create_activity
>   data:
>     slug: inpost-pickup
>     name: InPost
> - action: pushward.update_activity_code
>   data:
>     slug: inpost-pickup
>     state: ongoing
>     code: "{{ state_attr('sensor.inpost_parcel', 'open_code') }}"
>     end_date: "{{ as_timestamp(state_attr('sensor.inpost_parcel', 'expiry_date')) | int }}"
>     subtitle: "{{ state_attr('sensor.inpost_parcel', 'pickup_point') }}"
>     icon: shippingbox.fill
>     accent_color: yellow
> ```
>
> **`queue`** is a short list of things running side by side, each row with its own status
> (`active`, `pending`, `done` or `failed`; `active` when left out), an optional `progress`
> (0-1) and a short `value` (at most 16 characters). Rows replace the stored ones on every call,
> like board tiles, so send all of them each time. `row_progress: ring` draws a ring beside each
> row instead of a bar under it and fits one more row on the Lock Screen; `order: status` puts
> failed rows first, then active, pending and done. The server fills the progress bar and the
> "3 of 5" count itself. Once every row is `done` it ends the activity a few seconds later, unless
> `auto_end` is `false`; a failed row never counts as done.
>
> An ended queue works like an ended checklist: a call with `state: ongoing` starts a new run, with a new
> start alert on every device. An automation that keeps re-sending the rows (on every state change of the
> washer, say) therefore brings back a queue the server just ended. Stop sending once every row is done, or
> send `auto_end: false` and end the activity yourself.
>
> ```yaml
> - action: pushward.update_activity_queue
>   data:
>     slug: laundry
>     state: ongoing
>     subtitle: Laundry day
>     icon: washer
>     rows:
>       - label: Washer
>         status: "{{ 'done' if is_state('sensor.washer_state', 'idle') else 'active' }}"
>         progress: "{{ states('sensor.washer_progress') | float(0) / 100 }}"
>         value: "{{ states('sensor.washer_remaining') }} min"
>       - label: Dryer
>         status: pending
>       - label: Dishwasher
>         status: done
>     url_action:
>       url: /api/webhook/pause-washer
>       title: Pause
>       method: POST
> ```
>
> `code` and `queue` need PushWard 1.34.0 on iPhone, iPad, watch and Mac, or 1.8.0 on Android.
> Older builds show a generic card: the code (when it is sensitive, the subtitle, else the activity
> name), with a countdown only when `end_date` is set, or the done count with a progress bar.

> **Gauge thresholds.** `update_activity_gauge` takes up to 4 `thresholds`, each
> `{ value, color?, label? }` (label at most 12 characters). A single threshold inside
> `min_value`..`max_value` is the target: the card shows it next to the value (`19.5 °C -> 21 °C`),
> so don't repeat it in `state_text`. Two or more are drawn as zone marks only, and one outside
> the range is accepted and not drawn. The same app releases draw them; older builds ignore them.
>
> ```yaml
> - action: pushward.update_activity_gauge
>   data:
>     slug: living-room
>     state: ongoing
>     value: "{{ states('sensor.living_room_temperature') | float }}"
>     min_value: 15
>     max_value: 28
>     unit: "°C"
>     thresholds:
>       - value: 21
>         label: Target
> ```

#### Activity images

`generic`, `steps` and `media` can show a picture beside the icon (on `media` it is the cover
art). The server rejects the image fields on every other template, so the per-template actions
only expose them on those three.

| Field | Description |
|-------|-------------|
| `image_url` | `https` URL, max 2048 chars, no embedded credentials |
| `image_shape` | `poster`, `square` (default) or `circle` |
| `image_thumbhash` | Padded standard-alphabet base64, max 64 chars |

**The phone fetches `image_url` itself, and Home Assistant does not proxy it.** iOS refuses
private ranges, so a LAN or Tailscale address loads nothing on the device even though it works
fine from your Home Assistant box. That is what `image_thumbhash` is for: a ~25 byte
[ThumbHash](https://evanw.github.io/thumbhash/) travelling inside the activity payload, drawn
as a blurred placeholder with no network access at all. For a local image it is the only tier
that ever appears on the phone.

You rarely have to compute it. Whenever an activity carries `image_url` and no
`image_thumbhash`, the integration downloads the image (5 s timeout, 2 MB cap), hashes it, and
attaches the result, caching it per URL so repeated updates cost nothing. If the download
fails, the activity goes out without a hash rather than failing, and the failure is remembered
for ten minutes so a broken URL costs one request instead of one per push while an image host
that comes back still recovers on its own.

A cached hash is kept for 30 minutes. If the picture behind a URL changes -- a camera snapshot
rewritten in place, say -- the blurred placeholder can therefore lag the real image by up to
that long before the integration reads it again. Reloading the integration clears the cache
immediately, and `pushward.generate_thumbhash` always fetches afresh.

That automatic path follows `image_url`, which the server pins to `https`. For an image the
server never sees at all -- a plain-http LAN camera, or a file on disk -- use the
`pushward.generate_thumbhash` action below and paste the result into `image_thumbhash`.

Switching an activity to another template clears any inherited image fields server-side, so
no explicit cleanup is needed.

`step_labels`, `step_rows`, `step_weights`, and `step_colors` are **ordered lists** (one entry
per step, length must equal `total_steps`), e.g. `step_labels: ["Build", "Test", "Deploy"]`,
`step_rows: [1, 1, 2]`.

> **`pushward.update_activity` is deprecated.** The original single action (with a `template`
> field and collapsed sections) still works for backward compatibility but logs a deprecation
> warning and will be removed in a future release. Switch automations to the template-specific
> action above.

### `pushward.generate_thumbhash`

Compute the blurred inline preview for an image and return it. Pass exactly one source. This
is a [response action](https://www.home-assistant.io/docs/scripts/service-calls/#use-templates-to-handle-response-data),
so call it with `response_variable`.

| Field | Required | Description |
|-------|:--------:|-------------|
| `image_url` | One of | `http` or `https` URL. Anything Home Assistant can reach, including a LAN camera the phone cannot see |
| `image_path` | One of | Local file path instead of a URL. Its directory must be in `allowlist_external_dirs` |

Returns `{"thumbhash": "..."}`.

```yaml
actions:
  - action: pushward.generate_thumbhash
    data:
      image_url: "http://192.168.1.50/snapshot.jpg"
    response_variable: preview
  - action: pushward.update_activity_generic
    data:
      slug: front-door
      state: ongoing
      state_text: Motion detected
      image_thumbhash: "{{ preview.thumbhash }}"
```

Unlike the automatic path, this reports why it failed instead of staying quiet -- you asked
for a hash, so an unreachable image is an error.

### `pushward.end_activity`

End an activity with an optional completion message.

| Field | Required | Description |
|-------|:--------:|-------------|
| `slug` | Yes | Activity identifier |
| `completion_message` | No | End display message |

### `pushward.delete_activity`

Delete an activity immediately (no completion animation).

| Field | Required | Description |
|-------|:--------:|-------------|
| `slug` | Yes | Activity identifier |

### `pushward.pause_timer`

Pause a countdown, or start it again with `paused: false`. Only the switch is sent and the
template stays what it is. An ended timer ignores it, so the time it stopped at stays put.

On any other template the server refuses it and the action fails with its message. A timer
that the 5-activity limit has moved off the phone fails too, with
`invalid activity state: "preempted"`: send `update_activity_countdown` with `state: ongoing`
to ask for it back, with `paused` in the same call if you want it paused. The phone needs
PushWard 1.19.0 or newer to show the pause.

| Field | Required | Description |
|-------|:--------:|-------------|
| `slug` | Yes | Activity identifier |
| `paused` | No | `true` (default) pauses, `false` resumes |

```yaml
- action: pushward.pause_timer
  data:
    slug: kid-nap
    paused: false
```

### `pushward.send_notification`

Send a push notification.

| Field | Required | Description |
|-------|:--------:|-------------|
| `title` | Yes | Notification title |
| `body` | Yes | Notification body text |
| `subtitle` | No | Subtitle below the title |
| `level` | No | Interruption level: passive, active, time-sensitive, critical (on Android, critical needs Do Not Disturb access) |
| `volume` | No | Alert volume 0.0-1.0, applied only when `level` is critical. Ignored on Android |
| `thread_id` | No | Groups notifications on the device |
| `collapse_id` | No | Dedup key, replaces same-key notification (max 64 chars) |
| `source` / `source_display_name` | No | Grouping ID + label in the PushWard inbox |
| `activity_slug` | No | Link the notification to an existing Live Activity |
| `url` | No | Deep-link URL opened on tap. A path like `/lovelace/kitchen` opens on your external URL, see [Links into Home Assistant](#links-into-home-assistant) |
| `open_url_on_tap` | No | `true` makes a tap open `url` instead of the notification, when the link opens without asking on that phone (a Trusted Site, or Confirm Before Opening Links off). Other links still open the notification first. Needs `url`; app versions without it open the notification |
| `media` | No | Object `{ url, type }`, type is image, video, or audio. Android shows only images in the shade |
| `icon_url` | No | Custom icon URL |
| `metadata` | No | Arbitrary key-value pairs for custom app handling |
| `actions` | No | List of action buttons `{ id, title, url, foreground, destructive, authentication_required, icon }`. `url` may use a custom scheme or be a Home Assistant path, and `method`/`headers`/`body` make the button a silent HTTP webhook (http(s) only). Android shows the first 3 buttons in the shade. Without a `url` (and without `foreground`) PushWard records the tap itself, see [Answers](#answers). A silent action can also set `text_input: true` (with optional `text_input_placeholder`, `text_input_button_title`) to prompt for a typed reply: recorded by PushWard when the action has no `url`, otherwise delivered to your webhook as JSON `{ "text": ... }` or via the `{{input}}` body placeholder |
| `push` | No | Send as a push (default: true); when false, inbox-only |
| `send_at` | No | Send later instead of now, at most 365 days ahead. A time without a UTC offset is read in Home Assistant's time zone |
| `recurrence` | No | Repeat on a schedule: `{ cron, timezone, until, count }`, see below |
| `acknowledge` | No | Re-send the push until someone acknowledges it: `true`, or `{ repeat_seconds, expire_seconds, action_title }`, see [Acknowledged notifications](#acknowledged-notifications) |
| `tags` | No | Up to 10 labels for canceling acknowledged notifications as a group. Needs `acknowledge` |
| `callback_url` | No | Public https URL that gets the receipt when the notification is acknowledged or expires. Needs `acknowledge` |
| `snooze` | No | Up to 3 snooze buttons, in minutes (1-1440 each, all different), e.g. `[15, 60]`. See [Snooze](#snooze) |

With `send_at`, PushWard holds the notification and sends it at that time; it counts toward your notification quota when it is sent, not when you schedule it. Up to 25 can be waiting at once. Ask for a response to get the id you need to cancel it:

```yaml
- action: pushward.send_notification
  data:
    title: "Bins go out tonight"
    body: "Collection is at 7:00 tomorrow."
    send_at: "{{ today_at('18:00') }}"
  response_variable: scheduled
- action: pushward.cancel_scheduled_notification
  data:
    scheduled_notification_id: "{{ scheduled.scheduled_notification_id }}"
```

`recurrence` repeats the notification. `cron` is a 5-field expression (minute hour day-of-month month day-of-week) or `@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly`, read in `timezone` (defaults to Home Assistant's time zone; wall-clock times hold across DST changes). End the series with `until` (a date and time) or `count` (1-1000 sends), not both, or leave both out to repeat until you cancel it. Sends must be at least 15 minutes apart. With `recurrence`, `send_at` is optional and marks where the series starts. A series keeps one id and takes one of the 25 slots; each send counts toward your quota when it happens. Canceling it stops the whole series, even while a send is in progress. A canceled notification shows as canceled in the PushWard app for 24 hours:

```yaml
- action: pushward.send_notification
  data:
    title: "Standup in 10 minutes"
    body: "Room 2 or the usual call."
    recurrence:
      cron: "50 8 * * 1-5"
  response_variable: standup
```

`pushward.list_scheduled_notifications` returns them (`status`: scheduled by default, or sent, failed, canceled, all) as `scheduled_notifications`, soonest first for `scheduled` and latest first for the other statuses; it covers the ones this integration's key scheduled. Repeating ones also carry `recurrence`, `occurrence` (sends so far) and `last_sent_at`. Scheduling while your notification quota is already used up fails right away. Without `send_at` or `recurrence`, a requested response carries the created `notification_id` and `answerable`.

#### Answers

Give a notification actions without a `url` and PushWard records which one was tapped, and the typed reply of a `text_input` action. The response of `send_notification` says `answerable: true` when it will. Every answer then fires a [`pushward_notification_action` event](#the-pushward_notification_action-event), and `pushward.get_notification_answer` can wait for one notification's answer:

| Field | Required | Description |
|-------|:--------:|-------------|
| `notification_id` | Yes | `notification_id` from the `send_notification` response (or from a sent scheduled notification) |
| `timeout` | No | Seconds to wait, default 300, up to 86400 (24 h). `0` reads the current answer without waiting |

It returns `answered`, `status` (`answered` or `pending`), `action_id`, `text` and `answered_at`; when nobody answers in time, `answered` is false and `reason` says so. Answers are kept for 30 days, so an automation can also read one later with `timeout: 0` instead of waiting.

```yaml
- action: pushward.send_notification
  data:
    title: "Garage door is open"
    body: "Close it?"
    actions:
      - id: close
        title: Close
      - id: leave
        title: Leave it
  response_variable: sent
- action: pushward.get_notification_answer
  data:
    notification_id: "{{ sent.notification_id }}"
    timeout: 3600
  response_variable: answer
- if: "{{ answer.action_id == 'close' }}"
  then:
    - action: cover.close_cover
      target:
        entity_id: cover.garage_door
```

#### The `pushward_notification_action` event

Each answer to a notification this integration's key sent fires `pushward_notification_action` on the event bus: a tapped action without a `url`, a typed reply, an Acknowledge tap, a to-do reminder's Done. It works like the Companion app's `mobile_app_notification_action`, so automations that wait for that event port over by changing the event type and the send action:

| Event data | Companion app counterpart | Description |
|------------|---------------------------|-------------|
| `action` | `action` | The `id` of the tapped action (`pw_ack` for the Acknowledge button PushWard adds) |
| `reply_text` | `reply_text` | What was typed into a `text_input` action, else null |
| `action_id` | | Same as `action`, under PushWard's own name |
| `notification_id` | | The `notification_id` from the `send_notification` response |
| `collapse_id` | `tag` | The `collapse_id` it was sent with, else null |
| `thread_id` | `group` | The `thread_id` it was sent with, else null |
| `answered_at` | | When it was answered (RFC 3339) |
| `late` | | `true` when it was answered more than 2 minutes before the event fired, because Home Assistant read it after a restart or an outage |
| `config_entry_id` | | The PushWard entry whose key sent it |

The event carries no action title, nor the notification's title and body; with end-to-end encryption on, PushWard never has them in the clear.

The Companion app pattern, with a per-run action id so two runs of the same script don't answer each other:

```yaml
- variables:
    action_close: "{{ 'CLOSE_' ~ context.id }}"
- action: pushward.send_notification
  data:
    title: "Garage door is open"
    body: "Close it?"
    actions:
      - id: "{{ action_close }}"
        title: Close
- wait_for_trigger:
    - trigger: event
      event_type: pushward_notification_action
      event_data:
        action: "{{ action_close }}"
  timeout: "00:30:00"
  continue_on_timeout: false
- action: cover.close_cover
  target:
    entity_id: cover.garage_door
```

Matching on `notification_id: "{{ sent.notification_id }}"` from a `response_variable` works too. A text reply arrives in `{{ wait.trigger.event.data.reply_text }}`.

Home Assistant reads answers with a long-poll per PushWard entry, and only while something can still be answered: a notification sent in the last 7 days with no answer yet (a scheduled one counts from when it goes out). With nothing like that, no connection is held. The stream's position is kept in `.storage`, so an answer given while Home Assistant was restarting fires once it is back, as long as that notification is still waited for and the answer is less than an hour old. An answer read late to anything else (more than 7 days after the send, or while nothing was waiting) fires only if it was given in the last 10 minutes. Older answers are skipped, so a tap from yesterday never runs an automation at a random moment. For an automation that must only act on a tap as it happens, add a condition on `late`:

```yaml
- condition: template
  value_template: "{{ not wait.trigger.event.data.late }}"
```

`get_notification_answer` reads answers on its own and is not affected.

#### Snooze

`snooze` adds snooze buttons after your actions, one per duration: `snooze: [15, 60]` gives 15-minute and 1-hour buttons. A tap hides the notification and shows it again on that device when the time is up; nothing is sent to PushWard or Home Assistant, so a snooze is not an answer. 1-3 durations, each 1-1440 minutes and all different. It does not work with `acknowledge` (an acknowledged notification repeats anyway), and actions plus snooze buttons are at most 10. Scheduled and repeating sends keep it. Apple devices need PushWard 1.20 or later for the snooze buttons (older versions show none), and the Apple Watch gets none.

#### Acknowledged notifications

For alerts that must not be missed (a leak, an alarm, a door left open), `acknowledge` makes PushWard re-send the push until someone answers it. Any tap on an action without a `url` that does not open the app (`foreground` off) counts; when the notification has no such action, PushWard adds an Acknowledge button for it. The first answer stops the repeats and clears the notification from your other devices (app 1.17 or later).

`acknowledge: true` uses the defaults. An object sets any of:

| Key | Default | Range |
|-----|---------|-------|
| `repeat_seconds` | 60 | 30-3600, seconds between repeats (at most 50 are sent) |
| `expire_seconds` | 3600 | 60-10800, after this the repeats stop and the notification counts as expired |
| `action_title` | Acknowledge | 1-64 characters, the label of the button PushWard adds |

It needs `push` and a level other than passive, and at most 25 acknowledged notifications can be repeating at once, counted across everything that sends with your account, not just Home Assistant. Repeats do not count toward your notification quota. A new acknowledged notification with the same `collapse_id` replaces an earlier one that is still repeating; one sent now without a `collapse_id` gets a random one, so a send retried after a lost response does not repeat twice. It also works with `send_at` and `recurrence`; the repeats start when the notification goes out.

With a response requested, `send_notification` returns the `receipt` next to `notification_id`: `status` (`active`, `acknowledged`, `expired` or `canceled`), `repeats_sent`, `expires_at`, `tags`, and once answered `acknowledged_at`, `action_id` and, when the app reports it, the device it was answered on. `pushward.get_notification_answer` waits for the answer as usual.

When PushWard refuses the acknowledge itself, most often because 25 are already repeating, a notification sent now still goes out, once and without repeats (its `tags` and `callback_url` are dropped too), and Home Assistant logs a warning. Its response has no `receipt` then, but `acknowledge_refused` with the reason: `receipt_limit`, `receipts_disabled`, `answer_url` or `encrypted_too_large`. Scheduled sends are unchanged: a refusal when scheduling still fails the call. An occurrence that comes due while 25 are repeating, or while acknowledged alerts are switched off on the server, goes out once without repeats.

`callback_url` makes PushWard POST the receipt to a public https URL once the notification is acknowledged or expires, signed the [Standard Webhooks](https://www.standardwebhooks.com/) way with a secret derived from your integration key (`pushward receipt secret` in the PushWard CLI prints it). Addresses on your LAN (private IPs, `.local`, `homeassistant:8123`) are refused because PushWard cannot reach them; for a Home Assistant webhook trigger, use its Home Assistant Cloud URL.

```yaml
- action: pushward.send_notification
  data:
    title: "Water leak"
    body: "Sensor under the kitchen sink"
    level: time-sensitive
    acknowledge:
      repeat_seconds: 120
      expire_seconds: 3600
      action_title: "On it"
    tags: [leak]
  response_variable: sent
```

`pushward.cancel_notifications` stops the repeats, either for one notification or for every active one with a tag. It reaches only notifications sent with this integration's key, and no callback is sent for them. Give one of:

| Field | Description |
|-------|-------------|
| `tag` | Cancel every active acknowledged notification sent with this tag. The response is `{ canceled: <count> }` |
| `notification_id` | Cancel one, by the `notification_id` from `send_notification`. The response is its `receipt`; one that already finished comes back unchanged |

```yaml
- alias: Leak cleared, stop nagging
  triggers:
    - trigger: state
      entity_id: binary_sensor.kitchen_leak
      to: "off"
  actions:
    - action: pushward.cancel_notifications
      data:
        tag: leak
```

### `pushward.clear_notification`

Take back the notifications sent with a `collapse_id`, like the Companion app's `clear_notification`. Every device the account's notifications reach gets a silent push and removes them from the notification shade or Notification Center; in the PushWard app they are marked read, not deleted. Acknowledged notifications of the account or organization with that `collapse_id` also stop repeating, whichever integration key sent them; with an organization key limited to some groups or tags, only the ones that key sent.

| Field | Required | Description |
|-------|:--------:|-------------|
| `collapse_id` | Yes | The `collapse_id` the notifications were sent with, up to 64 characters |

The optional response is `{ devices: <count> }`, the number of devices the retraction was sent to. It is best effort: iOS does not deliver silent pushes to an app that was force-quit, Low Power Mode can hold them back, Apple devices need PushWard 1.20 or later, and the Apple Watch is skipped. PushWard allows 10 a minute per account or organization, counted across all of its keys, with at most 5 in a quick burst.

```yaml
- alias: Garage closed, take the alert back
  triggers:
    - trigger: state
      entity_id: cover.garage_door
      to: closed
  actions:
    - action: pushward.clear_notification
      data:
        collapse_id: garage-door
```

### `pushward.mute`

Mute a notification source, an activity, or `*` for everything except critical alerts, on every device of the account. A muted notification still lands in the PushWard app's list. While an activity is muted no new Live Activity for it starts, and running ones update without sound. Muting the same `target` and `applies_to` again replaces the earlier mute instead of adding one. A mute on one source silences its critical alerts too; only `*` lets them through. Needs **Account** at **Full management** on the key.

| Field | Required | Description |
|-------|:--------:|-------------|
| `target` | Yes | A notification `source` or activity slug, matched exactly, or `*` |
| `applies_to` | No | `both` (default), `notifications` or `activities` |
| `mode` | No | `silent` (default): no sound, banner or screen wake. `off`: no push at all. Quote it in YAML (`"off"`) |
| `duration` | No | How long, e.g. `{ hours: 8 }` or `"08:00:00"`. Not together with `until` |
| `until` | No | When it ends. A time without a UTC offset is read in Home Assistant's time zone |
| `label` | No | The name the app shows for the target, up to 100 characters |

Without `duration` or `until` the mute lasts until you unmute it. An account holds at most 100.

```yaml
- alias: Washer quiet at night
  triggers:
    - trigger: time
      at: "22:00:00"
  actions:
    - action: pushward.mute
      data:
        target: ha-washer
        label: Washer
        duration:
          hours: 9
```

### `pushward.unmute`

Remove the mutes of a `target` (only the one for `applies_to` when given). Daily quiet-hours schedules set in the app stay, and nothing to remove is not an error. Needs **Account** at **Full management**.

| Field | Required | Description |
|-------|:--------:|-------------|
| `target` | Yes | The muted target, or `*` |
| `applies_to` | No | Only the mute for `notifications`, `activities` or `both` |

### `pushward.send_email`

Send a transactional email. Requires the key's **`emails`** capability; the recipient must already be added and confirmed in the PushWard app (the integration cannot verify recipients itself).

| Field | Required | Description |
|-------|:--------:|-------------|
| `to` | Yes | Recipient email (a verified address on your account) |
| `subject` | Yes | Subject line |
| `body` | No | Plain-text body (provide `body`, `html_body`, or both) |
| `html_body` | No | HTML body (provide `body`, `html_body`, or both) |

### `pushward.widget_refresh`

Force-refresh a tracked widget, bypassing the diff cache so it re-renders even when the value is unchanged. Provide **exactly one** of `slug` or `entity_id`.

| Field | Required | Description |
|-------|:--------:|-------------|
| `slug` | No\* | Widget slug identifier |
| `entity_id` | No\* | HA entity bound to the widget |

\* Exactly one of `slug` or `entity_id` is required.

### `pushward.delete_widget`

Delete a widget on the server (`DELETE /widgets/{slug}`). Provide **exactly one** of `slug` or `entity_id`. Removing a tracked-widget subentry (or the whole integration) already deletes its server-side widget automatically; use this to clean up a widget published manually or one whose subentry is gone.

| Field | Required | Description |
|-------|:--------:|-------------|
| `slug` | No\* | Widget slug identifier |
| `entity_id` | No\* | HA entity bound to the widget |

\* Exactly one of `slug` or `entity_id` is required. If a tracked-widget subentry still drives the slug, it will be re-created on the next restart/sync; remove the subentry to delete it permanently.

### Example automation

```yaml
automation:
  - alias: Notify when the front door opens
    triggers:
      - trigger: state
        entity_id: binary_sensor.front_door
        to: "on"
    actions:
      - action: pushward.send_notification
        data:
          title: Front Door
          body: The front door was opened.
          level: time-sensitive
          thread_id: home-security
```

## Domain Defaults

When adding an entity, start/end states are pre-filled from the entity's domain. The defaults
apply at add time only - a player tracked before 0.43.0 still carries the old media_player set
(which ended the card on `paused`); open the subentry's reconfigure to pick up the new one.

<details>
<summary><b>Per-domain start/end states and default icon</b></summary>

| Domain | Start States | End States | Default Icon |
|--------|-------------|------------|--------------|
| binary_sensor | on | off | mdi:toggle-switch-variant |
| switch | on | off | mdi:toggle-switch-variant |
| light | on | off | mdi:lightbulb |
| fan | on | off | mdi:fan |
| climate | `*` (any mode but off) | off | mdi:thermostat |
| vacuum | cleaning | docked, idle | mdi:robot-vacuum |
| media_player | playing, buffering | off, idle, standby | mdi:cast |
| lock | unlocked | locked | mdi:lock |
| cover | opening, closing | open, closed | mdi:window-open |
| timer | active | idle, paused | mdi:timer-outline |
| update | on | off | mdi:package-up |
| water_heater | `*` (any mode but off) | off | mdi:water-boiler |
| device_tracker | `*` (any state but the end states) | home | mdi:map-marker-account |
| person | `*` (any state but the end states) | home | mdi:account-arrow-right |
| calendar | *(not used: the event window drives it)* | *(not used)* | mdi:calendar |
| sensor | *(user-defined)* | *(user-defined)* | mdi:eye |
| weather | *(user-defined)* | *(user-defined)* | mdi:weather-cloudy |

</details>

## Contributing

PRs welcome. Before opening one, run the same checks CI does:

```bash
uv sync
uv run pytest tests/ -v
uv run ruff check . && uv run ruff format .
```

CI also runs HACS validation and hassfest. UI strings live in `translations/<lang>.json` (English is the source of truth in `en.json`); `scripts/i18n_missing_keys.py` reports keys present in `en.json` but missing from the other locales, which is the quickest way to see what a translation still needs. Adding a new locale is zero-code: drop in a new `translations/<tag>.json`.

## Support

- Bugs and feature requests: [open a GitHub issue](https://github.com/mac-lucky/pushward-hass/issues).
- Account, billing, or app questions: email via [pushward.app/support](https://pushward.app/support).

## Translations

The integration ships UI translations for **23 languages in addition to English** (24 locale files total). **All non-English translations are LLM-generated and have not been reviewed by native speakers**, so they may contain awkward phrasing or errors. To report or fix one, [open an issue](https://github.com/mac-lucky/pushward-hass/issues) or edit the relevant `custom_components/pushward/translations/<lang>.json` (see [`custom_components/pushward/translations/README.md`](custom_components/pushward/translations/README.md)). To force English regardless of your HA language, switch your HA user profile language to English (**Settings > user profile > Language**).

## Development

The toolchain is [`uv`](https://docs.astral.sh/uv/) + [`ruff`](https://docs.astral.sh/ruff/), matching CI:

```bash
uv sync                                                            # Install deps (CI uses --frozen)
uv run pytest tests/ -v                                            # Run tests
uv run pytest tests/ -v --cov=custom_components/pushward --cov-report=term-missing  # With coverage
uv run pytest tests/test_api.py -v -k "test_name"                 # Single test
uv run ruff check . && uv run ruff format .                       # Lint + format
```

Requires Python **3.13.2+**. CI also runs **HACS validation** and **hassfest** on every push and PR.

## CI/CD & Releases

- **CI** (`.github/workflows/ci.yml`): HACS validation, hassfest, ruff lint+format, and pytest with coverage on every push/PR.
- **Releases**: the integration version lives in `custom_components/pushward/manifest.json` (currently **0.47.0**). Bump it and push a matching **`v*`** git tag; CI builds the changelog and creates the GitHub release automatically. **Do not create releases manually.** HACS only sees GitHub releases, and `hide_default_branch: true` is set in `hacs.json`.

## Server compatibility

This integration talks to the public PushWard REST API at **`https://api.pushward.app`**, authenticating with `Authorization: Bearer <integration_key>`. Endpoints used: `GET /auth/me`, `POST/PATCH/DELETE /activities`, `POST/PATCH/DELETE /widgets`, `POST /notifications`, `POST /emails`, `GET/POST/DELETE /app/mutes`. The request/response contract, including the Live Activity `ContentState` shape and widget content caps, is owned by the PushWard server; this integration mirrors those caps in `const.py`. Widget endpoints require the key's `widgets` permission; `POST /emails` requires the `emails` capability plus a verified recipient; `/app/mutes` the Account permission (read to list, Full management to change). The client retries with exponential backoff (up to 7 attempts with roughly 30-60 seconds of backoff between them, max 5 concurrent) and honors `Retry-After` on a rate-limit 429. Notification POSTs send one `Idempotency-Key` per send, the same on every retry, so a retry after a lost response gets the first notification back instead of delivering it twice. A quota 429 (`code: quota.exceeded`, sent once a metered monthly allowance is used up) is not retried: the integration stops sending that kind of request until the server's `reset_at`, re-reads the account usage so the matching repair issue appears within seconds, and resumes on its own after the reset, re-sending whatever changed in the meantime. Downloaded diagnostics list the paused kinds under `quota_blocks`.

## Troubleshooting

**View logs:** **Settings > System > Logs**, then search for `pushward` (the same lines land in `<config>/home-assistant.log`).

**Enable debug logging** (no restart) from **Developer Tools > Actions**:

```yaml
action: logger.set_level
data:
  custom_components.pushward: debug
```

Or persist it in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.pushward: debug
```

Narrow to one area with `custom_components.pushward.api` (HTTP calls) or `custom_components.pushward.activity_manager`.

**Common failures:**

- **Setup / reauth fails**: the integration key is invalid or expired (401). Create a fresh key in the PushWard app and re-enter it.
- **Service call rejected with a server reason**: fixable problems surface as a validation error (e.g. a missing `widgets`/`emails` capability, or an unverified email recipient). Read the `custom_components.pushward.api` debug lines for the HTTP status and body.
- **`slug` doesn't match an existing activity**: create it first with `pushward.create_activity`.
- **Wrong field for the chosen template**: see [which fields apply to which template](#pushwardupdate_activity_template).
- **Pause switch unavailable**: the key cannot read mutes. Set **Account** to **Full management** for it in the app under **Settings > Integration Keys**, then reload the entry or wait up to half an hour.
- **Widget never appears**: confirm the key has the `widgets` permission, and that the bound entity has a renderable value (value/progress/gauge widgets are skipped when the value isn't numeric).
- **Trend widget stays empty**: it needs at least two points. Either wait for a second sample or set Trend History so it seeds from the recorder.
- **Countdown widget never updates**: the end date has to parse. A `device_class: timestamp` sensor, a timer's `finishes_at` and a calendar's `end_time` all work out of the box; anything else needs the End Date Attribute pointed at an ISO-8601 or epoch value. Dates before 2000 or more than a year out are dropped rather than sent, so the widget keeps its last content.
- **Widget greys out even though HA is fine**: that is Stale After doing its job on an entity that stopped changing. Raise it, or clear it to switch the staleness marker off entirely.

## Requirements & License

- **Home Assistant 2025.7.0+** (set in `hacs.json`)
- **Python 3.13.2+**
- A [PushWard](https://pushward.app) account and integration key
- The PushWard app on your phone ([App Store](https://apps.apple.com/app/id6759689999?ppid=f26fd7df-e877-400a-9d75-318637ff5493), [Google Play](https://play.google.com/store/apps/details?id=com.maclucky.pushward))

Licensed under [MIT](LICENSE).
