"""Structural tests for services.yaml and its translation section keys.

These run without a HomeAssistant fixture — they only parse the shipped
``services.yaml`` and ``translations/*.json`` files. They guard the
``update_activity`` collapsible-section regroup against two regressions:

1. A field silently dropped or duplicated while being moved between sections.
2. A section key in services.yaml drifting out of sync with the 24 translation
   files (each must carry a matching ``sections`` entry, or the HA UI shows a raw
   key as the section header).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from custom_components.pushward.const import (
    MAX_COMPACT_LABEL_LEN,
    MAX_COMPACT_TRAILING_LABEL_LEN,
    MAX_SEVERITY_LABEL_LEN,
    SERVICE_TEMPLATES,
)

_COMPONENT = Path(__file__).parent.parent / "custom_components" / "pushward"
_SERVICES_YAML = _COMPONENT / "services.yaml"
_TRANSLATIONS = _COMPONENT / "translations"


def _services() -> dict:
    return yaml.safe_load(_SERVICES_YAML.read_text())


def _sections(service: dict) -> set[str]:
    """Section keys (a field node carrying its own nested ``fields``)."""
    return {key for key, val in (service.get("fields") or {}).items() if isinstance(val, dict) and "fields" in val}


def _leaf_fields(service: dict) -> list[str]:
    """All field keys, flattening collapsible sections into top-level keys."""
    out: list[str] = []
    for key, val in (service.get("fields") or {}).items():
        if isinstance(val, dict) and "fields" in val:
            out.extend((val.get("fields") or {}).keys())
        else:
            out.append(key)
    return out


def test_services_yaml_parses() -> None:
    """services.yaml is valid YAML with no duplicate keys (HA's loader rejects dupes)."""
    assert isinstance(_services(), dict)


def test_no_duplicate_field_keys() -> None:
    """Moving fields into sections must never duplicate a field key within a service.

    Submitted service data stays flat (sections are UI-only), so two fields with the
    same key — one at the root, one in a section — would collide silently.
    """
    for name, body in _services().items():
        leaves = _leaf_fields(body)
        assert len(leaves) == len(set(leaves)), f"{name}: duplicate field key(s) {sorted(leaves)}"


def test_sections_are_well_formed() -> None:
    """Each collapsible section carries ``collapsed`` + a non-empty ``fields`` map."""
    for name, body in _services().items():
        for sec in _sections(body):
            node = body["fields"][sec]
            assert node.get("collapsed") is True, f"{name}.{sec}: missing 'collapsed: true'"
            assert node.get("fields"), f"{name}.{sec}: empty 'fields'"


def test_per_template_update_services_exist_without_template_field() -> None:
    """Each update_activity_<template> exists, requires slug+state, and never exposes a template field.

    The template is implied by the service name and injected by the handler — exposing a
    template field would let the user contradict the service they called.
    """
    services = _services()
    for template in SERVICE_TEMPLATES:
        name = f"update_activity_{template}"
        assert name in services, f"{name} missing from services.yaml"
        leaves = _leaf_fields(services[name])
        assert "template" not in leaves, f"{name}: must not expose a 'template' field"
        assert {"slug", "state"} <= set(leaves), f"{name}: missing slug/state"


def test_deprecated_update_activity_still_registered() -> None:
    """The legacy update_activity stays as a backward-compatible alias."""
    assert "update_activity" in _services()


@pytest.mark.parametrize(
    "template, own_fields, server_state",
    [
        ("checklist", {"items", "auto_end"}, True),
        ("code", {"code", "qr", "end_date", "sensitive"}, True),
        ("queue", {"rows", "row_progress", "order", "auto_end", "url_action", "secondary_url_action"}, True),
        ("gauge", {"thresholds"}, False),
    ],
)
def test_action_lists_its_schema_fields_named_in_every_locale(
    template: str, own_fields: set[str], server_state: bool
) -> None:
    """The action shows exactly the fields its schema takes, each with a name in every locale.

    The templates whose state text the server writes take no state_text.
    """
    from custom_components.pushward import _UPDATE_TEMPLATE_SCHEMAS

    name = f"update_activity_{template}"
    leaves = _leaf_fields(_services()[name])
    assert set(leaves) == {str(key) for key in _UPDATE_TEMPLATE_SCHEMAS[template].schema}
    assert own_fields <= set(leaves)
    assert ("state_text" not in leaves) is server_state

    for locale_file in sorted(_TRANSLATIONS.glob("*.json")):
        service = json.loads(locale_file.read_text())["services"][name]
        assert service["name"].strip() and service["description"].strip(), locale_file.name
        for field in leaves:
            assert service["fields"][field]["name"].strip(), f"{locale_file.name}: {field} has no name"


# Matches the stale dict-keyed wording ("1=Label", "1 = Label") the bug fix removed.
_DICT_STEP_LABEL_RE = re.compile(r"\b1\s*=")


def test_step_labels_documented_as_ordered_list_everywhere() -> None:
    """step_labels is an ordered list — guard against the old dict-keyed ("1=Label") wording.

    The server is ``StepLabels []string``; the schema validates a list. Stale locales used to
    describe a dict keyed by step number, which both misled users and failed validation. The
    English source is asserted positively; every locale is guarded against the dict marker.
    """
    svc_yaml = _SERVICES_YAML.read_text()
    assert "keyed by step number" not in svc_yaml, "services.yaml still documents step_labels as a dict"

    en = json.loads((_TRANSLATIONS / "en.json").read_text())
    en_desc = en["services"]["update_activity"]["fields"]["step_labels"]["description"].lower()
    assert "list" in en_desc, f"en.json step_labels no longer describes an ordered list: {en_desc!r}"

    for locale_file in sorted(_TRANSLATIONS.glob("*.json")):
        data = json.loads(locale_file.read_text())
        for svc_name, svc in data.get("services", {}).items():
            desc = svc.get("fields", {}).get("step_labels", {}).get("description", "")
            assert not _DICT_STEP_LABEL_RE.search(desc), (
                f"{locale_file.name}:{svc_name} step_labels uses stale dict wording: {desc!r}"
            )


def test_sections_have_matching_translations_in_every_locale() -> None:
    """Every services.yaml section key must have a matching entry in all locale files.

    The update_activity regroup added a ``sections`` block to 24 translation files;
    a drift here means the HA UI renders the raw key as a section header.
    """
    services = _services()
    expected = {name: _sections(body) for name, body in services.items() if _sections(body)}
    assert expected, "expected at least one service with sections"

    for locale_file in sorted(_TRANSLATIONS.glob("*.json")):
        data = json.loads(locale_file.read_text())
        svc_block = data.get("services", {})
        for name, section_keys in expected.items():
            locale_sections = set(svc_block.get(name, {}).get("sections", {}).keys())
            assert locale_sections == section_keys, (
                f"{locale_file.name}: {name} sections {sorted(locale_sections)} != services.yaml {sorted(section_keys)}"
            )


def _flatten_keys(node: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for key, val in node.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict):
            keys |= _flatten_keys(val, path)
        else:
            keys.add(path)
    return keys


def test_every_locale_carries_every_en_key() -> None:
    """Every locale must carry exactly the en.json key set.

    HA silently falls back to English for missing custom-integration keys, so a
    locale drifting behind en.json ships untranslated UI without any CI signal.
    Extra keys are stale leftovers from removed features and are equally wrong.
    """
    en_keys = _flatten_keys(json.loads((_TRANSLATIONS / "en.json").read_text()))
    for locale_file in sorted(_TRANSLATIONS.glob("*.json")):
        if locale_file.name == "en.json":
            continue
        keys = _flatten_keys(json.loads(locale_file.read_text()))
        missing = sorted(en_keys - keys)
        extra = sorted(keys - en_keys)
        assert not missing, f"{locale_file.name}: missing {missing[:8]} (+{max(0, len(missing) - 8)} more)"
        assert not extra, f"{locale_file.name}: stale keys {extra[:8]} (+{max(0, len(extra) - 8)} more)"


def test_severity_label_prose_matches_the_constant() -> None:
    """Every locale's severity_label help text must quote the real cap.

    The number lives in 25 files: the constant, plus one hand-translated
    sentence per locale. Nothing generates them and HA's data_description JSON
    has no interpolation, so a server-side cap change is a 25-file manual edit.
    The first attempt at exactly that already left a stale comment behind, and a
    missed locale silently tells a German user the limit is 32 when it is 40.

    Bengali writes its numerals in Bengali digits, so compare on the translated
    digit set rather than assuming ASCII.
    """
    bengali = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
    want_ascii = str(MAX_SEVERITY_LABEL_LEN)
    want_bengali = want_ascii.translate(bengali)

    for locale_file in sorted(_TRANSLATIONS.glob("*.json")):
        descriptions = _severity_label_descriptions(json.loads(locale_file.read_text()))
        assert descriptions, f"{locale_file.name}: no severity_label description found"
        for text in descriptions:
            assert want_ascii in text or want_bengali in text, (
                f"{locale_file.name}: severity_label help text does not mention {want_ascii}; it reads {text!r}"
            )


_COMPACT_LABEL_PROSE_PATHS = (
    *(
        f"services.{svc}.fields.compact_label.description"
        for svc in ("update_activity", *(f"update_activity_{t}" for t in SERVICE_TEMPLATES))
    ),
    "config_subentries.tracked_entity.step.details.sections.display_options.data_description.compact_label",
)
_COMPACT_TRAILING_LABEL_PROSE_PATHS = tuple(
    path.replace("compact_label", "compact_trailing_label") for path in _COMPACT_LABEL_PROSE_PATHS
)


@pytest.mark.parametrize(
    "paths, cap",
    [
        pytest.param(_COMPACT_LABEL_PROSE_PATHS, MAX_COMPACT_LABEL_LEN, id="compact_label"),
        pytest.param(_COMPACT_TRAILING_LABEL_PROSE_PATHS, MAX_COMPACT_TRAILING_LABEL_LEN, id="compact_trailing_label"),
    ],
)
def test_compact_label_prose_matches_the_constant(paths: tuple[str, ...], cap: int) -> None:
    """Every island label help text must quote the real cap, in every locale.

    Same trap as severity_label, twelve strings per file and label this time. Keyed
    on the exact JSON paths rather than a length heuristic: the zh-Hans descriptions
    are 23 characters, shorter than several field labels.
    """
    bengali = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
    want_ascii = str(cap)
    want_bengali = want_ascii.translate(bengali)

    for locale_file in sorted(_TRANSLATIONS.glob("*.json")):
        data = json.loads(locale_file.read_text())
        for path in paths:
            node = data
            for key in path.split("."):
                node = node[key]
            assert want_ascii in node or want_bengali in node, (
                f"{locale_file.name}: {path} does not mention {want_ascii}; it reads {node!r}"
            )


def _severity_label_descriptions(node: object) -> list[str]:
    """Collect every severity_label value long enough to be help text.

    The key also names a short field label ("Severity Label"), which carries no
    number and must not be asserted on.
    """
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "severity_label" and isinstance(value, str) and len(value) > 40:
                found.append(value)
            else:
                found.extend(_severity_label_descriptions(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_severity_label_descriptions(value))
    return found


def test_every_api_action_takes_config_entry_id() -> None:
    """Each action that calls the API lets the caller pick the PushWard account(s).

    The field sits at the top level (outside any section) with a config_entry selector
    scoped to this integration; generate_thumbhash never reaches the server.
    """
    for name, body in _services().items():
        fields = body.get("fields") or {}
        if name == "generate_thumbhash":
            assert "config_entry_id" not in _leaf_fields(body)
            continue
        assert "config_entry_id" in fields, f"{name}: missing top-level config_entry_id"
        assert fields["config_entry_id"]["selector"] == {"config_entry": {"integration": "pushward"}}
