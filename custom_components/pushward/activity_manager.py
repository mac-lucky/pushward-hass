"""Activity lifecycle manager — tracks HA entities as PushWard Live Activities."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any, Literal

import aiohttp
from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_PICTURE, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import (
    PushWardApiClient,
    PushWardApiError,
    PushWardAuthError,
    PushWardForbiddenError,
    PushWardNotFoundError,
    PushWardQuotaExceededError,
)
from .const import (
    ACTIVITY_STATE_ENDED,
    ACTIVITY_STATE_ONGOING,
    CONF_ACTIVITY_NAME,
    CONF_CURRENT_STEP_ENTITY,
    CONF_DISMISSAL_TTL,
    CONF_END_STATES,
    CONF_ENDED_TTL,
    CONF_ENTITY_ID,
    CONF_FIRED_AT_ENTITY,
    CONF_HISTORY_PERIOD,
    CONF_ICON_MAP_ENTITY,
    CONF_IMAGE_SHAPE,
    CONF_IMAGE_THUMBHASH,
    CONF_LOG_COLUMNS,
    CONF_PRIORITY,
    CONF_PROGRESS_ENTITY,
    CONF_REMAINING_TIME_ENTITY,
    CONF_REMOVE_ON_END,
    CONF_RUN_WHILE,
    CONF_RUN_WHILE_STATES,
    CONF_SERIES_ENTITIES,
    CONF_SLUG,
    CONF_SOUND,
    CONF_STALE_TTL,
    CONF_START_STATES,
    CONF_STATE_TEXT_ENTITY,
    CONF_SUBTITLE_COLUMNS,
    CONF_SUBTITLE_ENTITY,
    CONF_TARGET_ENTITY,
    CONF_TEMPLATE,
    CONF_TILES,
    CONF_UPDATE_INTERVAL,
    CONF_VALUE_ENTITY,
    END_DELAY_SECONDS,
    HISTORY_SEED_MAX,
    LOG_MAX_LINES,
    QUOTA_KIND_LIVE_ACTIVITY_UPDATES,
    RUN_WHILE_MAX,
    START_STATE_ANY,
    TIMELINE_SERIES_LABEL_MAX,
)
from .content_mapper import (
    _build_log_line,
    _finite_number,
    _get_timeline_values,
    _timeline_recorder_sources,
    async_gauge_target_label,
    calendar_next_boundary,
    calendar_phase,
    is_calendar_config,
    lookup_registry_icon,
    map_completion_content,
    map_content,
    progress_remaining_value,
    with_cleared_keys,
)
from .image_hash import async_ensure_thumbhash
from .media_control import async_ensure_media_artwork
from .quota import quota_released_signal
from .recorder_history import async_recorder_states, downsample_evenly

# Live ring-buffer depth per tracked entity; independent of HISTORY_SEED_MAX
# (const) - an in-RAM sample bound vs the wire seed cap, equal at 300 by chance.
_HISTORY_BUFFER_MAX = 300
_HISTORY_STORAGE_VERSION = 1
_HISTORY_SAVE_DELAY_S = 30
_HISTORY_SAMPLES_KEY = "samples"
# Floor for the pause after a refused or failed start; the update interval wins when longer.
_START_RETRY_MIN_S = 30
# Persisted log ring buffers live in the same Store as timeline history so log
# templates survive restarts (the server backlog is the durable source of truth,
# but this avoids a visible gap before the first post-restart push).
_LOG_SAMPLES_KEY = "logs"
# Activities still up on the phone, so one HA stopped without ending is ended on boot.
_ACTIVE_KEY = "active"

# Config keys that may point a value at a SEPARATE companion entity. Changes to
# these entities should refresh the activity even though they don't drive
# start/end (the tracked entity owns lifecycle).
_COMPANION_ENTITY_KEYS = (
    CONF_REMAINING_TIME_ENTITY,
    CONF_PROGRESS_ENTITY,
    CONF_VALUE_ENTITY,
    CONF_TARGET_ENTITY,
    CONF_CURRENT_STEP_ENTITY,
    CONF_FIRED_AT_ENTITY,
    CONF_SUBTITLE_ENTITY,
    CONF_STATE_TEXT_ENTITY,
    CONF_ICON_MAP_ENTITY,
)


def _companion_entity_ids(config: dict) -> list[str]:
    """Return the order-preserving, deduped, non-empty companion entity_ids for an activity.

    For board templates the per-tile entities are also companions: a change to any
    tile entity refreshes the board even though the anchor entity owns start/end.
    For log templates the per-column entities (bare-attribute columns excepted) are
    companions too: a change to any appends a freshly composed line. For timeline
    templates the per-series entities are companions: a change to any re-samples
    the sparkline. On every template the subtitle-column entities are companions.
    """
    ids = [eid for key in _COMPANION_ENTITY_KEYS if (eid := config.get(key))]
    template = config.get(CONF_TEMPLATE)
    if template == "board":
        for tile in config.get(CONF_TILES) or []:
            if isinstance(tile, dict) and (eid := tile.get(CONF_ENTITY_ID)):
                ids.append(eid)
    elif template == "log":
        for column in config.get(CONF_LOG_COLUMNS) or []:
            if isinstance(column, dict) and (eid := column.get(CONF_ENTITY_ID)):
                ids.append(eid)
    elif template == "timeline":
        for series in config.get(CONF_SERIES_ENTITIES) or []:
            if isinstance(series, dict) and (eid := series.get(CONF_ENTITY_ID)):
                ids.append(eid)
    for column in config.get(CONF_SUBTITLE_COLUMNS) or []:
        if isinstance(column, dict) and (eid := column.get(CONF_ENTITY_ID)):
            ids.append(eid)
    return list(dict.fromkeys(ids))


def _fallback_companion_ids(config: dict) -> set[str]:
    """Companions whose loss still changes the card.

    The state text falls back to the state label, the icon map to the next icon
    source, and a subtitle column drops out of the composed subtitle.
    """
    ids = {config.get(CONF_STATE_TEXT_ENTITY), config.get(CONF_ICON_MAP_ENTITY)}
    ids.update(c.get(CONF_ENTITY_ID) for c in config.get(CONF_SUBTITLE_COLUMNS) or [] if isinstance(c, dict))
    return {eid for eid in ids if eid}


def _is_start(state: str, config: dict) -> bool:
    """Whether ``state`` starts the activity: a listed start state, or any non-end state for '*'.

    unavailable/unknown never start, whatever the lists say.
    """
    if state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return False
    start_states = config.get(CONF_START_STATES) or []
    if state in start_states:
        return True
    return START_STATE_ANY in start_states and state not in (config.get(CONF_END_STATES) or [])


def run_while_rows(raw: object) -> list[dict]:
    """The run_while rows that name an entity and at least one state, states as a list.

    Tolerates a hand-written config: non-dict rows and rows missing either side are
    skipped, states may be a comma-separated string, and rows past the cap are dropped.
    """
    rows: list[dict] = []
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict):
            continue
        entity_id = str(row.get(CONF_ENTITY_ID) or "").strip()
        states = row.get(CONF_RUN_WHILE_STATES)
        if isinstance(states, str):
            states = states.split(",")
        states = [s.strip() for s in states if isinstance(s, str) and s.strip()] if isinstance(states, list) else []
        if entity_id and states:
            rows.append({CONF_ENTITY_ID: entity_id, CONF_RUN_WHILE_STATES: states})
    return rows[:RUN_WHILE_MAX]


def _loaded(state: State | None) -> bool:
    """The entity has set up: it has a state, neither unavailable nor unknown."""
    return state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


def _same_log_line(head: dict | None, line: dict) -> bool:
    """Two log lines are "the same event" when text+level match (``at`` ignored).

    Used to collapse consecutive identical log lines so a re-reported state (turn-on
    attribute churn, periodic re-reports, restart re-seed) doesn't spam duplicates.
    """
    return head is not None and head.get("text") == line.get("text") and head.get("level") == line.get("level")


# Persistent notification ids carry the entry: two accounts can track the same entity
# under the same slug, and each one's notices must come and go on their own.
def _forbidden_notification_id(entry_id: str, slug: str) -> str:
    return f"pushward_forbidden_{entry_id}_{slug}"


def _activity_limit_notification_id(entry_id: str) -> str:
    return f"pushward_activity_limit_{entry_id}"


# Re-exported under its original private name: tests import it from here and the
# call sites below read better without the module prefix.
_downsample_evenly = downsample_evenly


def history_storage_key(entry_id: str) -> str:
    """Return the .storage key used for this entry's persisted history buffers."""
    return f"pushward.history.{entry_id}"


def build_history_store(hass: HomeAssistant, entry_id: str) -> Store:
    """Construct the Store used for persisted history buffers."""
    return Store(hass, _HISTORY_STORAGE_VERSION, history_storage_key(entry_id), atomic_writes=True)


_LOGGER = logging.getLogger(__name__)


@dataclass
class TrackedEntity:
    """State for a single tracked entity."""

    config: dict
    is_active: bool = False
    # Left up when HA stopped and nothing sent for it since: every event re-runs the
    # boot decision (_resume_restored) until a start, a frame or the end goes out.
    restored: bool = False
    # After a restored end that failed, no new attempt before end_retry_at (time.monotonic()).
    end_retry_at: float = 0.0
    last_content: dict | None = None
    registry_icon: str | None = None
    unsub_state: Callable | None = None
    companion_unsubs: list[Callable] = field(default_factory=list)
    # run_while entities: their own listener, since they gate start/end and companions never do.
    condition_unsub: Callable | None = None
    # Calendar lifecycle: the timer for the event window's next boundary.
    calendar_unsub: Callable | None = None
    flush_unsub: Callable | None = None
    end_task: asyncio.Task | None = field(default=None, repr=False)
    # At most one start runs per entity; after a refused or failed one, no new
    # attempt before start_retry_at (time.monotonic()).
    start_task: asyncio.Task | None = field(default=None, repr=False)
    start_retry_at: float = 0.0
    # Re-checks the start once the pause ends, so a start state reached during it is not lost.
    retry_unsub: Callable | None = None
    # At most one _send_update task runs per entity; changes landing while one
    # is in flight set update_pending so the newest state is re-sent afterwards.
    pending_task: asyncio.Task | None = field(default=None, repr=False)
    update_pending: bool = False
    generation: int = 0
    last_sent_at: float = 0.0
    # One recreate per 404 streak; reset on the next successful push.
    recreate_attempted: bool = False
    # (ts_seconds, {label: value}) — sampled on every state change. HA 2024.8+
    # strips light attributes from the recorder DB, so recorder queries can't
    # rebuild brightness history. Keep our own ring buffer instead.
    history_buffer: deque = field(default_factory=lambda: deque(maxlen=_HISTORY_BUFFER_MAX))
    # Newest-first log lines for the log template. Appended on every state change
    # (and seeded at start) so the pushed snapshot accrues history up to the cap.
    log_buffer: deque = field(default_factory=lambda: deque(maxlen=LOG_MAX_LINES))
    # progress_mode "remaining": the largest progress-source value seen this run.
    progress_max: float | None = None


class ActivityManager:
    """Manages PushWard activities driven by HA entity state changes."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: PushWardApiClient,
        entities: list[dict],
        entry: ConfigEntry,
    ) -> None:
        self._hass = hass
        self._api = api
        self._entities = entities
        self._entry = entry
        self._tracked: dict[str, TrackedEntity] = {}
        self._reauth_triggered = False
        # Slugs currently in a push-failure streak: WARN once on entry, DEBUG after.
        self._failed_slugs: set[str] = set()
        self._unsub_quota: Callable[[], None] | None = None
        # History ring buffers are persisted so that sparklines survive restarts
        # (HA 2024.8+ no longer stores light attributes in the recorder DB, so
        # we cannot reconstruct history from HA itself).
        self._history_store: Store = build_history_store(hass, entry.entry_id)
        # True while a delayed history write is armed (see _schedule_history_save).
        self._history_save_armed = False

    def _get_registry_icon(self, entity_id: str) -> str | None:
        return lookup_registry_icon(self._hass, entity_id)

    def _trigger_reauth(self) -> None:
        """Trigger reauth flow once on auth failure."""
        if not self._reauth_triggered:
            self._reauth_triggered = True
            _LOGGER.warning("PushWard auth failed — triggering reauthentication")
            self._entry.async_start_reauth(self._hass)

    def _log_push_failure(self, slug: str, msg: str, *args: Any, exc_info: bool = False) -> None:
        """WARN on entering the failure state per slug; DEBUG while it persists."""
        if slug in self._failed_slugs:
            _LOGGER.debug(msg, *args, exc_info=exc_info)
        else:
            self._failed_slugs.add(slug)
            _LOGGER.warning(msg, *args, exc_info=exc_info)

    @contextlib.asynccontextmanager
    async def _api_error_guard(self, slug: str, context: Literal["starting", "updating", "ending"]):
        """Translate PushWard API/network errors to user-facing notifications or reauth."""
        try:
            yield
        except PushWardAuthError:
            self._trigger_reauth()
        except PushWardForbiddenError as err:
            persistent_notification.async_create(
                self._hass,
                f"PushWard: {err}",
                title=f"{self._entry.title} — {slug}",
                notification_id=_forbidden_notification_id(self._entry.entry_id, slug),
            )
            self._log_push_failure(slug, "PushWard 403 while %s %s: %s", context, slug, err)
        except PushWardQuotaExceededError as err:
            # The quota gate warned once when it armed; the release signal
            # re-evaluates every entity, so nothing to remember per slug.
            _LOGGER.debug("PushWard quota exhausted while %s %s: %s", context, slug, err)
            if context == "ending":
                await self._delete_quietly(slug, context)
        except PushWardApiError as err:
            if err.status_code == 409:
                persistent_notification.async_create(
                    self._hass,
                    "PushWard activity limit reached — delete unused activities or upgrade your subscription.",
                    title=f"{self._entry.title} — Activity Limit",
                    notification_id=_activity_limit_notification_id(self._entry.entry_id),
                )
                self._log_push_failure(slug, "Activity limit reached while %s %s", context, slug)
            else:
                self._log_push_failure(slug, "PushWard API error while %s %s: %s", context, slug, err)
        except aiohttp.ClientError:
            self._log_push_failure(slug, "PushWard network error while %s %s", context, slug, exc_info=True)

    @callback
    def _clear_forbidden_notification(self, slug: str) -> None:
        """Dismiss the forbidden-notification (if any) after a successful call."""
        persistent_notification.async_dismiss(self._hass, _forbidden_notification_id(self._entry.entry_id, slug))
        if slug in self._failed_slugs:
            self._failed_slugs.discard(slug)
            _LOGGER.info("PushWard %s: pushes succeeding again", slug)

    async def async_start(self) -> None:
        """Subscribe to state changes and resume any active entities."""
        persisted, persisted_logs, persisted_active = await self._async_load_history()

        if self._unsub_quota is None:
            self._unsub_quota = async_dispatcher_connect(
                self._hass, quota_released_signal(self._entry.entry_id), self._on_quota_released
            )

        # Resumed starts run side by side; the client's request semaphore caps them.
        starts: list[asyncio.Task] = []
        for entity_cfg in self._entities:
            entity_id = entity_cfg[CONF_ENTITY_ID]
            tracked = TrackedEntity(config=entity_cfg)

            # Rehydrate the buffers from disk so sparklines / logs survive restarts.
            for ts, values in persisted.get(entity_id, ()):
                tracked.history_buffer.append((ts, values))
            for line in persisted_logs.get(entity_id, ()):
                # Collapse consecutive same-text lines persisted by older builds
                # (the buffer is newest-first, so [-1] is the previous in sequence).
                if _same_log_line(tracked.log_buffer[-1] if tracked.log_buffer else None, line):
                    continue
                tracked.log_buffer.append(line)

            tracked.unsub_state = async_track_state_change_event(
                self._hass,
                entity_id,
                partial(self._async_on_state_change, entity_id),
            )

            # Subscribe to companion value entities so their changes refresh the
            # activity. They never start/end it — the tracked entity owns that.
            # One batched subscription for all companions of this entity.
            companion_ids = [cid for cid in _companion_entity_ids(entity_cfg) if cid != entity_id]
            if companion_ids:
                tracked.companion_unsubs.append(
                    async_track_state_change_event(
                        self._hass,
                        companion_ids,
                        partial(self._async_on_companion_change, entity_id),
                    )
                )

            condition_ids = [row[CONF_ENTITY_ID] for row in run_while_rows(entity_cfg.get(CONF_RUN_WHILE))]
            if condition_ids:
                tracked.condition_unsub = async_track_state_change_event(
                    self._hass,
                    list(dict.fromkeys(condition_ids)),
                    partial(self._async_on_condition_change, entity_id),
                )

            self._tracked[entity_id] = tracked

            # Ongoing when HA stopped without ending it (restart, crash, power cut).
            saved = persisted_active.get(entity_id)
            if saved is not None and saved["slug"] == entity_cfg[CONF_SLUG]:
                tracked.is_active = True
                tracked.restored = True
                tracked.last_content = saved["last_content"]
                # Remaining-mode progress keeps measuring from the run's peak, not from the value at boot.
                tracked.progress_max = saved["progress_max"]
                tracked.registry_icon = self._get_registry_icon(entity_id)

            current = self._hass.states.get(entity_id)
            # Seed the history / log buffers with the current value so the first
            # activity start has at least one point / line.
            if current is not None:
                self._record_history_sample(tracked, current)
                self._record_log_sample(tracked, current)

            # Arm the boundary first: a start still on the wire when the event begins
            # would otherwise leave the countdown aimed at the start time.
            if is_calendar_config(entity_cfg):
                self._arm_calendar_timer(entity_id, tracked)
            # Resume if entity is currently in a start state (HA restart)
            if self._should_run(tracked, current):
                if task := self._spawn_start(entity_id):
                    starts.append(task)
            elif tracked.restored:
                self._resume_restored(entity_id)
        if starts:
            await asyncio.wait(starts)

        # Prune buffers persisted for entities whose subentry was removed;
        # otherwise they linger in .storage until an unrelated debounced save.
        stale = (set(persisted) | set(persisted_logs) | set(persisted_active)) - set(self._tracked)
        if stale:
            _LOGGER.debug("Pruning persisted history for removed entities: %s", sorted(stale))
            try:
                await self._async_save_history()
            except Exception:
                _LOGGER.debug("Failed to prune persisted history", exc_info=True)

    async def _async_load_history(
        self,
    ) -> tuple[dict[str, list[tuple[int, dict[str, float]]]], dict[str, list[dict]], dict[str, dict]]:
        """Read the persisted ring buffers from .storage.

        Returns ``(history, logs, active)``: history is per-entity timeline samples;
        logs is per-entity newest-first log-line dicts; active is per-entity
        ``{slug, last_content, progress_max}`` of the activities that were up when it was saved.
        """
        try:
            raw = await self._history_store.async_load()
        except Exception:
            _LOGGER.debug("Failed to load persisted history, starting fresh", exc_info=True)
            return {}, {}, {}
        if not raw:
            return {}, {}, {}
        result: dict[str, list[tuple[int, dict[str, float]]]] = {}
        for entity_id, samples in raw.get(_HISTORY_SAMPLES_KEY, {}).items():
            rehydrated: list[tuple[int, dict[str, float]]] = []
            for entry in samples:
                # Tolerate JSON round-tripping: lists instead of tuples, stringified keys.
                try:
                    ts = int(entry[0])
                    # Capped like the live labels, so samples saved under an over-long name join their series.
                    values = {str(k)[:TIMELINE_SERIES_LABEL_MAX]: float(v) for k, v in entry[1].items()}
                except (KeyError, TypeError, ValueError, IndexError):
                    continue
                rehydrated.append((ts, values))
            if rehydrated:
                result[entity_id] = rehydrated

        logs: dict[str, list[dict]] = {}
        for entity_id, lines in raw.get(_LOG_SAMPLES_KEY, {}).items():
            rehydrated_lines = [line for line in lines if isinstance(line, dict) and line.get("text")]
            if rehydrated_lines:
                logs[entity_id] = rehydrated_lines[:LOG_MAX_LINES]

        active: dict[str, dict] = {}
        saved_active = raw.get(_ACTIVE_KEY)
        for entity_id, saved in (saved_active if isinstance(saved_active, dict) else {}).items():
            if isinstance(saved, dict) and isinstance(saved.get("slug"), str):
                last_content = saved.get("last_content")
                active[entity_id] = {
                    "slug": saved["slug"],
                    "last_content": last_content if isinstance(last_content, dict) else None,
                    "progress_max": _finite_number(saved.get("progress_max")),
                }
        return result, logs, active

    @callback
    def _schedule_history_save(self) -> None:
        """Write all ring buffers to .storage _HISTORY_SAVE_DELAY_S after the first unsaved sample.

        async_delay_save pushes an armed write back on every call, so an entity
        sampled more often than the delay would only ever be saved on a clean stop.
        """
        if self._history_save_armed:
            return
        self._history_save_armed = True
        self._history_store.async_delay_save(self._serialize_armed_history, _HISTORY_SAVE_DELAY_S)

    @callback
    def _serialize_armed_history(self) -> dict:
        """Payload of the armed delayed write; the next sample arms a new one."""
        self._history_save_armed = False
        return self._serialize_history()

    async def _async_save_history(self) -> None:
        """Write the ring buffers now; this supersedes an armed delayed write."""
        self._history_save_armed = False
        await self._history_store.async_save(self._serialize_history())

    @callback
    def _serialize_history(self) -> dict:
        """Build the JSON payload written by async_delay_save."""
        return {
            _HISTORY_SAMPLES_KEY: {
                entity_id: [[ts, values] for ts, values in tracked.history_buffer]
                for entity_id, tracked in self._tracked.items()
                if tracked.history_buffer
            },
            _LOG_SAMPLES_KEY: {
                entity_id: list(tracked.log_buffer)
                for entity_id, tracked in self._tracked.items()
                if tracked.log_buffer
            },
            _ACTIVE_KEY: {
                entity_id: {
                    "slug": tracked.config[CONF_SLUG],
                    "last_content": tracked.last_content,
                    "progress_max": tracked.progress_max,
                }
                for entity_id, tracked in self._tracked.items()
                if tracked.is_active
            },
        }

    async def async_stop(self) -> None:
        """End all active activities and unsubscribe listeners."""
        # First, so a quota release dispatched while the cancelled tasks settle cannot
        # spawn a start that nothing cancels.
        if self._unsub_quota is not None:
            self._unsub_quota()
            self._unsub_quota = None

        # Cancel in-flight work and wait for it to settle so a mid-flight send or
        # end can't fire against the tracker after async_start rebuilds it on a
        # reload. A cancelled end task leaves is_active untouched (the canceller
        # owns the state), so the ENDED push below still goes out.
        cancelled: list[asyncio.Task] = []
        for tracked in self._tracked.values():
            if tracked.retry_unsub:
                tracked.retry_unsub()
                tracked.retry_unsub = None

            for task in (tracked.start_task, tracked.end_task, tracked.pending_task):
                if task and not task.done():
                    task.cancel()
                    cancelled.append(task)

            if tracked.flush_unsub:
                tracked.flush_unsub()

            if tracked.unsub_state:
                tracked.unsub_state()

            for unsub in tracked.companion_unsubs:
                unsub()
            tracked.companion_unsubs.clear()

            if tracked.condition_unsub:
                tracked.condition_unsub()
                tracked.condition_unsub = None

            if tracked.calendar_unsub:
                tracked.calendar_unsub()
                tracked.calendar_unsub = None

        if cancelled:
            await asyncio.gather(*cancelled, return_exceptions=True)

        # Concurrent, so an outage costs a reload one retry budget per 5 activities (the
        # API client's request semaphore) rather than one per activity.
        await asyncio.gather(*(self._end_on_stop(t) for t in self._tracked.values() if t.is_active))

        # Flush the buffers last, once no listener can add a sample: one landing
        # mid-flush would arm a delayed write that runs after the clear below and saves
        # empty buffers. Store also listens to EVENT_HOMEASSISTANT_FINAL_WRITE for full
        # HA shutdown, but config-entry reloads don't fire that event.
        if self._tracked:
            try:
                await self._async_save_history()
            except Exception:
                _LOGGER.warning("Failed to flush history buffer on stop", exc_info=True)

        self._tracked.clear()

    async def _end_on_stop(self, tracked: TrackedEntity, context: str = "shutdown") -> None:
        """Send one ENDED with the completion content for an active activity.

        Only an end that went through clears is_active; a failed one stays in the
        flushed store, so the next start ends it.
        """
        slug = tracked.config[CONF_SLUG]
        try:
            content = map_completion_content(tracked.config, tracked.last_content)
            await self._api.update_activity(
                slug, ACTIVITY_STATE_ENDED, content, dismissal_ttl=0 if tracked.config.get(CONF_REMOVE_ON_END) else None
            )
        except PushWardNotFoundError:
            _LOGGER.debug("Activity %s already gone server-side during %s", slug, context)
        except PushWardQuotaExceededError:
            # Updates are metered, deletes are not: still take the card down.
            if not await self._delete_quietly(slug, context):
                return
        except (PushWardApiError, aiohttp.ClientError):
            self._log_push_failure(slug, "Failed to end activity %s during %s", slug, context, exc_info=True)
            return
        self._clear_forbidden_notification(slug)
        tracked.is_active = False
        tracked.restored = False
        tracked.last_content = None

    @callback
    def _resume_restored(self, entity_id: str) -> None:
        """Start, update or end an activity left up across a restart, by the live rules.

        A state-driven one ends only on an end state or a failed run_while row. A
        missing, unavailable or unknown tracked entity or row is still loading
        (other integrations set up after this one), so nothing goes out for it yet.
        """
        tracked = self._tracked[entity_id]
        config = tracked.config
        current = self._hass.states.get(entity_id)
        if self._should_run(tracked, current):
            self._spawn_start(entity_id)
            return
        if self._is_ending(tracked) or not _loaded(current):
            return
        if tracked.start_task is not None and not tracked.start_task.done():
            return  # The start ends it on landing if it finds an end state.
        if is_calendar_config(config):
            ended = not self._in_start(tracked, current)
        else:
            ended = current.state in config.get(CONF_END_STATES, [])
        rows = [(row, self._hass.states.get(row[CONF_ENTITY_ID])) for row in run_while_rows(config.get(CONF_RUN_WHILE))]
        if ended or any(_loaded(state) and state.state not in row[CONF_RUN_WHILE_STATES] for row, state in rows):
            # A failed end is tried again on the first event after its pause, else on the next start.
            if time.monotonic() >= tracked.end_retry_at:
                # As in _schedule_end: a frame landing after the ENDED would start the card again.
                if tracked.flush_unsub:
                    tracked.flush_unsub()
                    tracked.flush_unsub = None
                if tracked.pending_task and not tracked.pending_task.done():
                    tracked.pending_task.cancel()
                    tracked.pending_task = None
                tracked.update_pending = False
                tracked.end_task = self._hass.async_create_task(self._end_restored(entity_id))
        elif all(_loaded(state) for _row, state in rows):
            self._schedule_throttled_update(entity_id)

    async def _end_restored(self, entity_id: str) -> None:
        """End an activity left up when HA stopped, with one ENDED and no completion window.

        The live end opens with an ``ongoing`` frame, which starts the activity
        again if it ended server-side while HA was down (its stale TTL, say).
        """
        tracked = self._tracked[entity_id]
        await self._end_on_stop(tracked, "startup")
        if not tracked.is_active:
            self._schedule_history_save()
        else:
            # Paused like a failed start, so a companion ticking every few seconds does not resend it.
            pause = max(tracked.config.get(CONF_UPDATE_INTERVAL, 5), _START_RETRY_MIN_S)
            tracked.end_retry_at = time.monotonic() + pause

    async def _delete_quietly(self, slug: str, context: str) -> bool:
        """DELETE the activity as the un-metered stand-in for a quota-refused end.

        Harder than an ``ended`` update: the server drops the row and its history,
        so the activity disappears from the app's list instead of showing as ended.
        Still better than a card that stays "ongoing" until its TTL expires.
        Returns whether the delete went through.
        """
        try:
            await self._api.delete_activity(slug)
        except (PushWardApiError, aiohttp.ClientError):
            _LOGGER.debug("Failed to delete activity %s during %s", slug, context, exc_info=True)
            return False
        return True

    @callback
    def _on_quota_released(self, kind: str) -> None:
        """Catch up after the Live Activity quota came back.

        Every entity is re-evaluated: active ones go through the normal throttle,
        whose content check drops anything that did not change; one whose start
        was refused never became active and is restarted if still in a start state.
        """
        if kind != QUOTA_KIND_LIVE_ACTIVITY_UPDATES:
            return
        for entity_id, tracked in self._tracked.items():
            if tracked.is_active and not tracked.restored:
                if not self._is_ending(tracked):
                    self._schedule_throttled_update(entity_id)
                continue
            if self._should_run(tracked, self._hass.states.get(entity_id)):
                # The quota is what refused it, and that just came back.
                tracked.start_retry_at = 0.0
                self._spawn_start(entity_id)
            elif tracked.restored:
                self._resume_restored(entity_id)

    async def async_reload(self, new_entities: list[dict]) -> None:
        """Reload with new entity configuration."""
        await self.async_stop()
        self._entities = new_entities
        await self.async_start()

    @callback
    def _async_on_state_change(self, entity_id: str, event: Event) -> None:
        """Handle an HA state change event."""
        new_state: State | None = event.data.get("new_state")
        if new_state is None or new_state.state in ("unavailable", "unknown"):
            return

        tracked = self._tracked.get(entity_id)
        if tracked is None:
            return

        # Always sample into the history / log buffers, even when the activity is
        # not active — that's exactly how we accumulate backfill material.
        self._record_history_sample(tracked, new_state)
        self._record_log_sample(tracked, new_state)

        config = tracked.config
        if is_calendar_config(config):
            old_state: State | None = event.data.get("old_state")
            if old_state is not None and old_state.attributes == new_state.attributes:
                # Only on/off flipped: HA's alarm at the event start or end, the boundary
                # the timer already handles. Deciding here too would start a second time.
                if tracked.is_active and not tracked.restored:
                    self._schedule_throttled_update(entity_id)
                return
            # A new event or edited times move the window; states play no part.
            self._calendar_evaluate(entity_id)
            return
        if tracked.restored:
            self._resume_restored(entity_id)
            return

        end_states = config.get(CONF_END_STATES, [])
        conditions_hold = self._conditions_hold(config)

        # A start state during the completion window means the entity came back
        # before the two-phase end finished -- restart instead of letting the
        # window run out and end an activity whose device is on again.
        if (
            _is_start(new_state.state, config)
            and conditions_hold
            and (not tracked.is_active or self._is_ending(tracked))
        ):
            self._spawn_start(entity_id)
        elif tracked.is_active and (new_state.state in end_states or not conditions_hold):
            self._schedule_end(entity_id)
        elif tracked.is_active:
            self._schedule_throttled_update(entity_id)

    @callback
    def _async_on_condition_change(self, entity_id: str, _event: Event) -> None:
        """A run_while entity changed: end when a row stops matching, start when all match again.

        Starting again still needs the tracked entity in a start state (or its calendar
        window open); a change that leaves the outcome as it was does nothing.
        """
        tracked = self._tracked.get(entity_id)
        if tracked is None:
            return
        if tracked.restored:
            self._resume_restored(entity_id)
        elif not self._conditions_hold(tracked.config):
            if tracked.is_active:
                self._schedule_end(entity_id)
        elif (not tracked.is_active or self._is_ending(tracked)) and self._in_start(
            tracked, self._hass.states.get(entity_id)
        ):
            self._spawn_start(entity_id)

    def _conditions_hold(self, config: dict) -> bool:
        """Every run_while row's entity is in one of its states; unavailable/unknown never match."""
        for row in run_while_rows(config.get(CONF_RUN_WHILE)):
            state = self._hass.states.get(row[CONF_ENTITY_ID])
            if (
                state is None
                or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
                or state.state not in row[CONF_RUN_WHILE_STATES]
            ):
                return False
        return True

    def _in_start(self, tracked: TrackedEntity, state: State | None) -> bool:
        """The tracked entity's own start condition: a start state, or an open calendar window."""
        if state is None:
            return False
        if is_calendar_config(tracked.config):
            return calendar_phase(state, tracked.config, time.time()) is not None
        return _is_start(state.state, tracked.config)

    def _should_run(self, tracked: TrackedEntity, state: State | None) -> bool:
        """Whether the activity belongs up now: its own start condition and every run_while row."""
        return self._in_start(tracked, state) and self._conditions_hold(tracked.config)

    @callback
    def _calendar_evaluate(self, entity_id: str) -> None:
        """Re-arm the next window boundary, then start, update or end the calendar activity."""
        tracked = self._tracked.get(entity_id)
        if tracked is None:
            return
        self._arm_calendar_timer(entity_id, tracked)
        if tracked.restored:
            self._resume_restored(entity_id)
            return
        should_run = self._should_run(tracked, self._hass.states.get(entity_id))
        if should_run and (not tracked.is_active or self._is_ending(tracked)):
            self._spawn_start(entity_id)
        elif tracked.is_active and not should_run:
            self._schedule_end(entity_id)
        elif tracked.is_active:
            # Crossing the event start moves the countdown target to the end.
            self._schedule_throttled_update(entity_id)

    @callback
    def _arm_calendar_timer(self, entity_id: str, tracked: TrackedEntity) -> None:
        """Run _calendar_evaluate at the event's next boundary: window open, start or end."""
        if tracked.calendar_unsub is not None:
            tracked.calendar_unsub()
            tracked.calendar_unsub = None
        state = self._hass.states.get(entity_id)
        boundary = calendar_next_boundary(state, tracked.config, time.time()) if state is not None else None
        if boundary is None:
            return
        # Never in the past, so a boundary that slipped by cannot re-arm an immediate timer.
        when = max(dt_util.utc_from_timestamp(boundary), dt_util.utcnow())
        tracked.calendar_unsub = async_track_point_in_utc_time(
            self._hass, partial(self._on_calendar_boundary, entity_id), when
        )

    @callback
    def _on_calendar_boundary(self, entity_id: str, _now: datetime) -> None:
        tracked = self._tracked.get(entity_id)
        if tracked is None:
            return
        tracked.calendar_unsub = None
        # At the event start the countdown target moves to the end. The server ends a
        # countdown whose end_date has passed, so that frame skips the update interval.
        tracked.last_sent_at = float("-inf")
        # Nothing re-evaluates a calendar between boundaries, so a pause left by a
        # failed start must not swallow this one.
        tracked.start_retry_at = 0.0
        self._calendar_evaluate(entity_id)

    @callback
    def _async_on_companion_change(self, entity_id: str, event: Event) -> None:
        """Handle a state change on a companion value entity.

        Companions only supply values, so a change refreshes the activity (when
        active) but never starts or ends it. History is sampled against the
        tracked entity's current state so the timeline series label stays stable.
        """
        new_state: State | None = event.data.get("new_state")
        tracked = self._tracked.get(entity_id)
        if tracked is None:
            return
        if tracked.restored:
            self._resume_restored(entity_id)
            return

        template = tracked.config.get(CONF_TEMPLATE)
        is_board = template == "board"
        is_log = template == "log"

        if not tracked.is_active:
            # A board defers its start when no tile is renderable yet (every tile
            # entity unavailable, e.g. right after restart). Retry now that a tile
            # changed, provided the anchor is still in a start state. Logs never
            # defer — a log always has >=1 line from the tracked state.
            if is_board and self._should_run(tracked, self._hass.states.get(entity_id)):
                self._spawn_start(entity_id)
            return

        unavailable = new_state is None or new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        # A timeline value-companion going unavailable carries no value to plot —
        # ignore it. A board tile or a log column going unavailable IS a meaningful
        # change (the tile drops from the grid / the column drops from the composed
        # line), so still refresh and let _build_board_tiles / _build_log_line
        # re-render without it. So is a state text, icon map or subtitle column source.
        if (
            unavailable
            and not is_board
            and not is_log
            and event.data.get("entity_id") not in _fallback_companion_ids(tracked.config)
        ):
            return

        if is_log:
            # A log column entity changed — append a freshly composed line (built
            # against the anchor's current state, reading the new column values).
            anchor_state = self._hass.states.get(entity_id)
            if anchor_state is not None:
                self._record_log_sample(tracked, anchor_state)
        elif not unavailable:
            primary_state = self._hass.states.get(entity_id)
            if primary_state is not None:
                # Stamp with the companion's update time: the tracked entity is
                # unchanged here, so its last_updated would collide on every tick.
                self._record_history_sample(tracked, primary_state, ts=int(new_state.last_updated.timestamp()))

        self._schedule_throttled_update(entity_id)

    def _record_history_sample(self, tracked: TrackedEntity, state: State, ts: int | None = None) -> None:
        """Append a timeline value sample to the per-entity history buffer.

        ``ts`` overrides the sample timestamp; companion-driven samples pass the
        companion's last_updated so points aren't all stamped with the unchanged
        tracked entity's time.
        """
        config = tracked.config
        if config.get(CONF_TEMPLATE) != "timeline":
            return
        if not config.get(CONF_HISTORY_PERIOD, 0):
            return
        values = _get_timeline_values(state, config, self._hass)
        if not values:
            return
        if ts is None:
            ts = int(state.last_updated.timestamp())
        tracked.history_buffer.append((ts, values))
        self._schedule_history_save()

    def _record_log_sample(self, tracked: TrackedEntity, state: State) -> None:
        """Prepend a log line (newest-first) to the per-entity log ring buffer.

        No-op for non-log templates. A log tracks state *changes*, so consecutive
        lines with the same text+level are collapsed: an entity that re-reports
        the same displayed state is not a new event. This covers three cases that
        would otherwise spam duplicates — attribute settling on turn-on (a light
        fires several state_changed events with state "on" while brightness/color
        converge), periodic re-reports, and the start-time re-seed after a restart
        or subentry reconfigure. The first occurrence's timestamp is kept (when
        the entity entered that state) and ``at`` is ignored in the compare, so a
        restart's regenerated ``last_updated`` can't slip a copy of the persisted
        newest line past the guard.
        """
        if tracked.config.get(CONF_TEMPLATE) != "log":
            return
        line = _build_log_line(state, tracked.config, self._hass)
        if not line.get("text"):
            return
        if _same_log_line(tracked.log_buffer[0] if tracked.log_buffer else None, line):
            return
        tracked.log_buffer.appendleft(line)
        self._schedule_history_save()

    def _apply_log_lines(self, tracked: TrackedEntity, content: dict) -> None:
        """Override content['lines'] with the full newest-first log ring buffer.

        Falls back to whatever single line map_content produced when the buffer is
        empty (the seam mirrors _seed_timeline_history injecting content['history']).
        """
        if tracked.config.get(CONF_TEMPLATE) != "log":
            return
        lines = list(tracked.log_buffer)
        if lines:
            content["lines"] = lines

    def _track_progress_max(self, tracked: TrackedEntity, state: State) -> None:
        """Raise progress_max to the current progress-source value (progress_mode remaining only)."""
        value = progress_remaining_value(state, tracked.config, self._hass)
        if value is not None:
            tracked.progress_max = max(tracked.progress_max or 0.0, value)

    @callback
    def _spawn_start(self, entity_id: str) -> asyncio.Task | None:
        """Run _start_activity as the entity's single in-flight start, or None when it may not start now.

        A start already running gets the newest state sent once it lands; a start
        refused or failed recently is not retried before start_retry_at.
        """
        tracked = self._tracked[entity_id]
        if tracked.start_task is not None and not tracked.start_task.done():
            tracked.update_pending = True
            return None
        wait = tracked.start_retry_at - time.monotonic()
        if wait > 0:
            if tracked.retry_unsub is None:
                tracked.retry_unsub = async_call_later(self._hass, wait, partial(self._on_start_retry, entity_id))
            return None
        tracked.start_task = self._hass.async_create_task(self._start_activity(entity_id))
        return tracked.start_task

    @callback
    def _on_start_retry(self, entity_id: str, _now: datetime) -> None:
        """Start once the pause after a failed start ends, if the entity still wants to run."""
        tracked = self._tracked.get(entity_id)
        if tracked is None:
            return
        tracked.retry_unsub = None
        if (not tracked.is_active or tracked.restored) and self._should_run(tracked, self._hass.states.get(entity_id)):
            self._spawn_start(entity_id)

    async def _start_activity(self, entity_id: str) -> None:
        """Create and start a PushWard Live Activity."""
        tracked = self._tracked[entity_id]
        config = tracked.config
        slug = config[CONF_SLUG]

        # Cancel any pending end (handles rapid on/off)
        if tracked.end_task and not tracked.end_task.done():
            tracked.end_task.cancel()
            tracked.end_task = None

        tracked.generation += 1

        # True from the create request until the start lands; still True after the guard
        # means the start was refused or failed.
        requested = False
        async with self._api_error_guard(slug, "starting"):
            current_state = self._hass.states.get(entity_id)
            if current_state is None:
                return

            tracked.registry_icon = self._get_registry_icon(entity_id)
            # A new run measures its remaining progress from its own farthest point.
            tracked.progress_max = None
            self._track_progress_max(tracked, current_state)
            # Deliberately no last_content: a (re)start must open a fresh
            # live_progress window. Carrying the prior run's frame would resume its
            # step clock, so a restart on the same step number would render the bar
            # already part-filled. See content_mapper._apply_steps_live_progress.
            content = map_content(
                current_state,
                config,
                registry_icon=tracked.registry_icon,
                hass=self._hass,
                progress_max=tracked.progress_max,
                target_label=await async_gauge_target_label(self._hass, config),
            )

            # A board needs >=1 renderable tile. If every tile entity is still
            # unavailable (e.g. the anchor resumes a start state right after
            # restart, before companion sensors initialize), defer the whole start
            # — don't create an activity the server would reject as tile-less. A
            # later companion change retries _start_activity once a tile appears.
            if config.get(CONF_TEMPLATE) == "board" and not content.get("tiles"):
                return

            _LOGGER.debug(
                "Activity %s icon resolution: state_attr=%s, registry=%s, resolved=%s",
                slug,
                current_state.attributes.get("icon"),
                tracked.registry_icon,
                content.get("icon"),
            )

            requested = True
            await self._create_activity(entity_id, config)

            # Seed timeline back-history from HA recorder if configured
            if config.get(CONF_TEMPLATE) == "timeline":
                history = await self._seed_timeline_history(entity_id, config, content)
                if history:
                    content["history"] = history

            # Replace the single current line with the accumulated log buffer.
            self._apply_log_lines(tracked, content)
            # The first frame has to carry the artwork too, else it differs from every
            # later one and _send_update's equality check never suppresses anything.
            await async_ensure_media_artwork(self._hass, current_state, config, content)
            await async_ensure_thumbhash(self._hass, content)

            sound = config.get(CONF_SOUND) or None
            # A new run's first frame clears what the previous run left stored.
            await self._api.update_activity(slug, ACTIVITY_STATE_ONGOING, with_cleared_keys(content, None), sound=sound)
            self._clear_forbidden_notification(slug)

            tracked.is_active = True
            tracked.restored = False
            tracked.last_content = content
            tracked.last_sent_at = time.monotonic()
            tracked.recreate_attempted = False
            tracked.start_retry_at = 0.0
            requested = False
            self._schedule_history_save()

            # A run_while row, calendar window or end state reached while this start was
            # on the wire found nothing active to end. State-driven entities keep ending
            # on end states only, so an in-between state does not end them here.
            now_state = self._hass.states.get(entity_id)
            if is_calendar_config(config):
                still_wanted = self._should_run(tracked, now_state)
            else:
                ended = now_state is not None and now_state.state in config.get(CONF_END_STATES, [])
                still_wanted = self._conditions_hold(config) and not ended
            if not still_wanted:
                self._schedule_end(entity_id)
            elif tracked.update_pending:
                # Changes that landed while this start was on the wire.
                tracked.update_pending = False
                if is_calendar_config(config):
                    # A calendar re-evaluated during the start, maybe at the event start:
                    # like _on_calendar_boundary, that frame cannot wait out the interval.
                    tracked.last_sent_at = float("-inf")
                self._schedule_throttled_update(entity_id)

        if requested:
            # Paused from the failure, not the request: the client may have retried it for a while.
            interval = config.get(CONF_UPDATE_INTERVAL, 5)
            pause = max(interval, _START_RETRY_MIN_S)
            tracked.start_retry_at = time.monotonic() + pause
            if tracked.update_pending and tracked.retry_unsub is None:
                # A change landed while this start was on the wire: retry it once the pause ends.
                tracked.update_pending = False
                tracked.retry_unsub = async_call_later(self._hass, pause, partial(self._on_start_retry, entity_id))

    def _activity_name(self, entity_id: str, config: dict) -> str:
        """Resolve activity name: configured name > friendly name > entity_id."""
        name = config.get(CONF_ACTIVITY_NAME) or ""
        if name:
            return name
        state = self._hass.states.get(entity_id)
        if state is None:
            return entity_id
        return state.attributes.get("friendly_name", entity_id)

    async def _create_activity(self, entity_id: str, config: dict) -> None:
        """POST /activities (create-or-upsert) with the configured TTLs."""
        await self._api.create_activity(
            config[CONF_SLUG],
            self._activity_name(entity_id, config),
            config.get(CONF_PRIORITY, 1),
            ended_ttl=config.get(CONF_ENDED_TTL),
            stale_ttl=config.get(CONF_STALE_TTL),
            dismissal_ttl=0 if config.get(CONF_REMOVE_ON_END) else config.get(CONF_DISMISSAL_TTL),
        )

    async def _seed_timeline_history(
        self, entity_id: str, config: dict, _content: dict
    ) -> dict[str, list[dict]] | None:
        """Build back-history for the timeline sparkline.

        Primary source is the in-memory ring buffer, populated on every state
        change (the only source for attribute-based series, since HA 2024.8+
        strips attributes like ``brightness`` from the recorder). State-sourced
        series - plain numeric sensors, a value entity, or per-entity series read
        as a state - also seed from the recorder in one batched query, merged into
        the buffer's points by timestamp so both sources contribute to the same
        series label.
        """
        period_minutes = config.get(CONF_HISTORY_PERIOD, 0)
        if not period_minutes:
            return None

        tracked = self._tracked.get(entity_id)
        cutoff = int(time.time()) - period_minutes * 60

        history: dict[str, list[dict]] = {}
        if tracked:
            for ts, values in tracked.history_buffer:
                if ts < cutoff:
                    continue
                for label, v in values.items():
                    history.setdefault(label, []).append({"timestamp": ts, "value": v})

        tracked_state = self._hass.states.get(entity_id)
        sources = _timeline_recorder_sources(tracked_state, config) if tracked_state is not None else {}
        if sources:
            recorder = await self._recorder_states(list(dict.fromkeys(sources.values())), period_minutes)
            for label, source_id in sources.items():
                points = recorder.get(source_id)
                if not points:
                    continue
                by_ts = {p["timestamp"]: p for p in points}
                by_ts.update({p["timestamp"]: p for p in history.get(label, [])})
                history[label] = [by_ts[ts] for ts in sorted(by_ts)]

        for key in history:
            if len(history[key]) > HISTORY_SEED_MAX:
                history[key] = _downsample_evenly(history[key], HISTORY_SEED_MAX)

        _LOGGER.debug(
            "History seed %s: period=%dm buffer=%d series=%d points=%d",
            entity_id,
            period_minutes,
            len(tracked.history_buffer) if tracked else 0,
            len(history),
            sum(len(v) for v in history.values()),
        )

        return history if history else None

    async def _recorder_states(self, entity_ids: list[str], period_minutes: int) -> dict[str, list[dict]]:
        """Batch-query history for several entities' numeric points.

        Thin delegate to recorder_history so tests keep a single seam to patch.
        """
        return await async_recorder_states(self._hass, entity_ids, period_minutes)

    @staticmethod
    def _is_ending(tracked: TrackedEntity) -> bool:
        """True while the two-phase end task is running (the completion window)."""
        return tracked.end_task is not None and not tracked.end_task.done()

    @callback
    def _schedule_throttled_update(self, entity_id: str) -> None:
        """Rate-limited update: send immediately if cooldown expired, else schedule."""
        tracked = self._tracked[entity_id]
        if self._is_ending(tracked):
            # The completion card owns the activity during the end window; a live
            # update here would overwrite it moments before ENDED lands.
            return
        if self._in_flight(tracked):
            # Mark dirty so the newest state goes out after it.
            tracked.update_pending = True
            return

        interval = tracked.config.get(CONF_UPDATE_INTERVAL, 5)
        now = time.monotonic()
        elapsed = now - tracked.last_sent_at

        if elapsed >= interval:
            self._spawn_send(entity_id, tracked)
        elif tracked.flush_unsub is None:
            delay = interval - elapsed
            tracked.flush_unsub = async_call_later(
                self._hass,
                delay,
                partial(self._flush_update, entity_id),
            )

    @callback
    def _spawn_send(self, entity_id: str, tracked: TrackedEntity) -> None:
        """Run _send_update as the entity's single in-flight task."""
        task = self._hass.async_create_task(self._send_update(entity_id))
        tracked.pending_task = task
        task.add_done_callback(partial(self._on_send_done, entity_id))

    @staticmethod
    def _in_flight(tracked: TrackedEntity) -> bool:
        """Whether a send or a (re)start of this entity runs, other than the caller.

        A send during a restart would build on the previous run's frame.
        """
        current = asyncio.current_task()
        return any(
            task is not None and not task.done() and task is not current
            for task in (tracked.pending_task, tracked.start_task)
        )

    def _on_send_done(self, entity_id: str, task: asyncio.Task) -> None:
        tracked = self._tracked.get(entity_id)
        if tracked is None or tracked.pending_task is not task:
            return
        tracked.pending_task = None
        resend = tracked.update_pending and not task.cancelled() and tracked.is_active
        tracked.update_pending = False
        if resend:
            # Re-enter the throttle so the trailing send still honors the cooldown.
            self._schedule_throttled_update(entity_id)

    async def _send_update(self, entity_id: str) -> None:
        """Send the latest content to PushWard."""
        tracked = self._tracked.get(entity_id)
        if tracked is None or not tracked.is_active or self._is_ending(tracked):
            return

        current_state = self._hass.states.get(entity_id)
        if current_state is None:
            return

        self._track_progress_max(tracked, current_state)
        content = map_content(
            current_state,
            tracked.config,
            registry_icon=tracked.registry_icon,
            hass=self._hass,
            last_content=tracked.last_content,
            progress_max=tracked.progress_max,
            target_label=await async_gauge_target_label(self._hass, tracked.config),
        )
        # Inject the full log buffer before the dedup check so a new line counts as a change.
        self._apply_log_lines(tracked, content)
        # A board whose tile entities are all unavailable renders no tiles; the
        # server rejects a tile-less board, so keep the last good frame rather
        # than pushing an empty one — a tile returning re-renders it.
        if tracked.config.get(CONF_TEMPLATE) == "board" and not content.get("tiles"):
            return
        # Before the equality check, not after: the previous frame was stored with its
        # hash attached, so comparing a hash-less frame against it would report a
        # change on every state update and defeat the dedup entirely. The player's
        # cover art resolves first, so the URL it may have found gets a hash too.
        await async_ensure_media_artwork(self._hass, current_state, tracked.config, content)
        await async_ensure_thumbhash(self._hass, content)
        # A failed cover-art read is not "no artwork": while the player still has a
        # picture, keep the art on the card instead of clearing it.
        last = tracked.last_content
        if (
            last
            and CONF_IMAGE_THUMBHASH in last
            and CONF_IMAGE_THUMBHASH not in content
            and tracked.config.get(CONF_TEMPLATE) == "media"
            and current_state.attributes.get(ATTR_ENTITY_PICTURE)
        ):
            content[CONF_IMAGE_THUMBHASH] = last[CONF_IMAGE_THUMBHASH]
            if CONF_IMAGE_SHAPE in last:
                content.setdefault(CONF_IMAGE_SHAPE, last[CONF_IMAGE_SHAPE])
        if content == tracked.last_content:
            return

        slug = tracked.config[CONF_SLUG]
        # last_content (and the dedup above) stay null-free; only the wire clears keys.
        wire = with_cleared_keys(content, tracked.last_content)
        # Stamped before the send: a refused push still spaces the next one, and the
        # throttle's trailing flush delivers the newest state once the interval passes.
        tracked.last_sent_at = time.monotonic()
        async with self._api_error_guard(slug, "updating"):
            sound = tracked.config.get(CONF_SOUND) or None
            try:
                await self._api.update_activity(slug, ACTIVITY_STATE_ONGOING, wire, sound=sound)
            except PushWardNotFoundError:
                # The server has no row for this slug (dismissed on the phone,
                # TTL-expired, or deleted out-of-band). Recreate so updates
                # self-heal instead of 404ing forever -- mirrors the widget
                # manager. One recreate per 404 streak: if the recreate did not
                # stick, don't hammer the server on every state change.
                if tracked.recreate_attempted:
                    _LOGGER.debug("Activity %s still missing server-side; skipping recreate", slug)
                    return
                _LOGGER.debug("Activity %s missing server-side on update; recreating", slug)
                await self._create_activity(entity_id, tracked.config)
                # Counts only once the create reached the server: a create refused
                # locally (quota gate) or lost on the wire says nothing about the row.
                tracked.recreate_attempted = True
                await self._api.update_activity(slug, ACTIVITY_STATE_ONGOING, wire, sound=sound)
                # The retry push landed, so the 404 streak is over: re-arm the guard
                # (reset on the next successful push) so a later re-deletion self-heals
                # again instead of 404ing forever. If the retry push had 404'd, it would
                # have propagated out of this branch and left the flag True.
                tracked.recreate_attempted = False
            else:
                tracked.recreate_attempted = False
            self._clear_forbidden_notification(slug)
            tracked.last_content = content
            tracked.restored = False
            # Keeps the frame a restart's completion card is built from current.
            self._schedule_history_save()

    @callback
    def _flush_update(self, entity_id: str, _now: datetime | None = None) -> None:
        """Fire a pending throttled update."""
        tracked = self._tracked.get(entity_id)
        if tracked is None:
            return
        tracked.flush_unsub = None
        if not tracked.is_active or self._is_ending(tracked):
            return
        if self._in_flight(tracked):
            tracked.update_pending = True
            return
        self._spawn_send(entity_id, tracked)

    @callback
    def _schedule_end(self, entity_id: str) -> None:
        """Schedule a two-phase activity end."""
        tracked = self._tracked[entity_id]
        if self._is_ending(tracked):
            # Already showing the completion card. Re-running the window here
            # would re-send phase 1 and postpone ENDED on every end-state
            # re-report (attribute churn while the device sits in "off").
            return
        # A flush armed just before the end would fire during the completion sleep
        # and push live content back over the completion card -- re-arming a
        # live_progress window moments before the end push clears it.
        if tracked.flush_unsub:
            tracked.flush_unsub()
            tracked.flush_unsub = None
        # An in-flight update task is the same hazard as an armed flush.
        if tracked.pending_task and not tracked.pending_task.done():
            tracked.pending_task.cancel()
            tracked.pending_task = None
        tracked.update_pending = False
        tracked.end_task = self._hass.async_create_task(self._async_end_activity(entity_id))

    async def _async_end_activity(self, entity_id: str) -> None:
        """Two-phase end: show completion, wait, then dismiss."""
        tracked = self._tracked[entity_id]
        config = tracked.config
        slug = config[CONF_SLUG]
        gen_at_start = tracked.generation

        remove_now = bool(config.get(CONF_REMOVE_ON_END))
        cancelled = False
        try:
            async with self._api_error_guard(slug, "ending"):
                # Phase 1: show completion content (preserves last progress/subtitle).
                # No image work here: the completion frame omits the artwork and the
                # merge patch leaves what the server already stored in place.
                completion = map_completion_content(config, tracked.last_content)
                try:
                    if remove_now:
                        # One push: ENDED with dismissal 0 takes the card off the phone at once.
                        await self._api.update_activity(slug, ACTIVITY_STATE_ENDED, completion, dismissal_ttl=0)
                    else:
                        await self._api.update_activity(slug, ACTIVITY_STATE_ONGOING, completion)
                except PushWardNotFoundError:
                    # Dismissed on the phone or TTL-expired; nothing left to end.
                    _LOGGER.debug("Activity %s already gone server-side; skipping end", slug)
                    return

                if not remove_now:
                    # Wait for user to see the completion state
                    await asyncio.sleep(END_DELAY_SECONDS)

                    # Abort if a new start happened during the sleep
                    if tracked.generation != gen_at_start:
                        return

                    # Phase 2: end the activity
                    await self._api.update_activity(slug, ACTIVITY_STATE_ENDED, completion)
                self._clear_forbidden_notification(slug)
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            # A cancelled end (restart or shutdown) or a superseding generation
            # hands state ownership to the canceller / the new run. The old
            # task.cancelled() check never fired here: it stays False while the
            # task is still unwinding its own finally.
            if not cancelled and tracked.generation == gen_at_start:
                tracked.is_active = False
                tracked.last_content = None
                if tracked.flush_unsub:
                    tracked.flush_unsub()
                    tracked.flush_unsub = None
                self._schedule_history_save()
