from __future__ import annotations

import copy
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_IMPORT_BYTES = 2 * 1024 * 1024  # 2 MB
UID_RE = re.compile(r"^[a-zA-Z0-9_-]{3,80}$")

# §6.2 sampling mapping: preset settings_reference -> runtime profile keys.
# Only keys the runtime profile actually carries are mapped; max_context is a
# provider/context limit, not a sampling field, so it never leaks downstream.
PRESET_SAMPLING_MAP = {
    "temperature": "temperature",
    "top_p": "top_p",
    "top_k": "top_k",
    "min_p": "min_p",
    "repetition_penalty": "rep_pen",
    "max_tokens": "max_tokens",
    "dry_multiplier": "dry_multiplier",
    "dry_base": "dry_base",
    "dry_allowed_length": "dry_allowed_length",
}

# Project-metadata keys for the §6.2 three-level preset binding. They live in
# the existing writing_projects.metadata JSON (no schema migration): preset_uid
# is the project/branch default, preset_by_role maps agent role ids
# (writer/editor/planner) to preset uids.
PRESET_METADATA_KEYS = ("preset_uid", "preset_by_role")


def resolve_bound_preset_uid(metadata: Any, role_id: str | None = None) -> str | None:
    """Resolve the §6.2 three-level binding from project metadata.

    Priority: role-specific binding (preset_by_role[role]) -> project
    default (preset_uid). Metadata may be a dict or the stored JSON
    string; anything malformed reads as unbound (None), never an error.
    """
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata or "{}")
        except ValueError:
            return None
    if not isinstance(metadata, dict):
        return None
    if role_id:
        by_role = metadata.get("preset_by_role")
        if isinstance(by_role, dict):
            candidate = by_role.get(role_id)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    candidate = metadata.get("preset_uid")
    if isinstance(candidate, str) and candidate.strip():
        return candidate.strip()
    return None

ST_MARKERS = [
    {"identifier": "worldInfoBefore", "name": "World Info (before)", "role": "system", "content": "", "marker": True},
    {"identifier": "charDescription", "name": "Char Description", "role": "system", "content": "", "marker": True},
    {"identifier": "charPersonality", "name": "Char Personality", "role": "system", "content": "", "marker": True},
    {"identifier": "scenario", "name": "Scenario", "role": "system", "content": "", "marker": True},
    {"identifier": "personaDescription", "name": "Persona Description", "role": "system", "content": "", "marker": True},
    {"identifier": "chatHistory", "name": "Chat History", "role": "system", "content": "", "marker": True},
    {"identifier": "worldInfoAfter", "name": "World Info (after)", "role": "system", "content": "", "marker": True},
]
ST_MARKER_IDS = {m["identifier"] for m in ST_MARKERS}
MANDATORY_PARSER_MODULES = ("core_output_contract", "tracker_update_contract")

# SillyTavern import sanitization (clean import + lossless round-trip).
_ST_COMMENT_RE = re.compile(r"\{\{//[\s\S]*?\}\}")
_ST_MACRO_MAP = (
    (re.compile(r"\{\{char\}\}", re.I), "the active character"),
    (re.compile(r"\{\{user\}\}", re.I), "the user's character"),
    (re.compile(r"\{\{persona\}\}", re.I), "the user character's profile"),
    (re.compile(r"\{\{scenario\}\}", re.I), "the current scene context"),
)
_ST_CONFLICT_RE = re.compile(r"\b(no\s+(?:xml|tags|trackers|ooc|blocks)|prose\s+only)\b", re.I)
_ST_SEPARATOR_VALUES = {"", "---", "==="}
_ST_OVERRIDE_ID = "nf_st_contract_override"
_ST_OVERRIDE_RULE = (
    "[NovelForge Override]: Output contract blocks ([EVENT], [TRACKER_UPDATE], "
    "[INIT]) are mandatory when state changes, overriding any general "
    "prose-only restriction above."
)


def _clean_st_prompt_text(text: str) -> str:
    """Strip ST author comments {{// ...}} and neutralize ST macros.

    Comments/raw macros are author-only constructs that burn context tokens
    and confuse the model; the original is preserved separately on import
    (_st_raw_content) so export stays lossless. Idempotent on clean text.
    """
    cleaned = _ST_COMMENT_RE.sub("", text or "")
    for pat, repl in _ST_MACRO_MAP:
        cleaned = pat.sub(repl, cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _is_st_separator(content: str) -> bool:
    """True for empty/divider modules ST authors use as visual separators."""
    return (content or "").strip() in _ST_SEPARATOR_VALUES


def _synthesize_order_from_prompts(prompts: list[Any]) -> list[dict[str, Any]]:
    """Build a flat prompt_order from a prompt list, honoring per-prompt enabled.

    Used when an ST file has no prompt_order but carries per-prompt "enabled"
    (empty separators are forced disabled).
    """
    order: list[dict[str, Any]] = []
    for p in prompts:
        if not isinstance(p, dict) or not isinstance(p.get("identifier"), str):
            continue
        enabled = bool(p.get("enabled", True))
        if _is_st_separator(p.get("content", "")):
            enabled = False
        order.append({"identifier": p["identifier"], "enabled": enabled})
    return order


def _detect_st_conflicts(prompts: list[Any]) -> list[tuple[str, str]]:
    """Find modules whose text bans NovelForge output blocks (prose-only etc.)."""
    hits: list[tuple[str, str]] = []
    for p in prompts:
        if not isinstance(p, dict):
            continue
        content = p.get("content")
        if not isinstance(content, str):
            continue
        for m in _ST_CONFLICT_RE.finditer(content):
            hits.append((str(p.get("identifier") or "?"), m.group(0)))
    return hits


_ST_SETTINGS_KEY_MAP = {
    "temperature": "temperature",
    "top_p": "top_p",
    "top_k": "top_k",
    "min_p": "min_p",
    "repetition_penalty": "repetition_penalty",
    "rep_pen": "repetition_penalty",
    "dry_multiplier": "dry_multiplier",
    "dry_base": "dry_base",
    "dry_allowed_length": "dry_allowed_length",
    "openai_max_context": "max_context",
    "max_length": "max_tokens",
    "openai_max_tokens": "max_tokens",
    "max_context": "max_context",
    "max_tokens": "max_tokens",
}


def _apply_st_settings(working: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Copy scalar ST sampling/context settings into working.settings_reference."""
    settings = working.setdefault("settings_reference", {})
    for src_k, dst_k in _ST_SETTINGS_KEY_MAP.items():
        if src_k in incoming and isinstance(incoming[src_k], (int, float)):
            settings[dst_k] = incoming[src_k]


# PNG tEXt/iTXt keyword carrying the preset JSON in PNG cards
# (Phase 6 slice 8, see preset_png.py).
PRESET_PNG_KEY = "novelforge_preset"


class PresetError(ValueError):
    pass


class PresetReadOnlyError(PermissionError):
    pass


class PresetNotFoundError(KeyError):
    pass


class PresetStore:
    def __init__(
        self,
        base_preset_path: Path,
        catalog_path: Path,
        user_presets_dir: Path,
    ) -> None:
        self.base_preset_path = Path(base_preset_path)
        self.catalog_path = Path(catalog_path)
        self.user_presets_dir = Path(user_presets_dir)
        self._base_cache: dict[str, Any] | None = None
        self._base_mtime: float | None = None
        self._catalog_cache: dict[str, Any] | None = None

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _validate_uid(self, uid: str) -> str:
        if not isinstance(uid, str) or not UID_RE.match(uid):
            raise PresetError("Invalid preset uid")
        return uid

    def load_base(self) -> dict[str, Any]:
        # Hot reload: if NovelForge_v2.2.4.json is replaced/edited on disk
        # (or the UI "Refresh modules" re-reads it), detect the new mtime and
        # re-read without a process restart.
        current_mtime = self.base_preset_path.stat().st_mtime if self.base_preset_path.exists() else 0.0
        if self._base_cache is None or self._base_mtime != current_mtime:
            raw = json.loads(self.base_preset_path.read_text(encoding="utf-8"))
            self._base_cache = self._inject_language_modules(raw)
            self._base_mtime = current_mtime
        return copy.deepcopy(self._base_cache)

    def load_catalog(self) -> dict[str, Any]:
        if self._catalog_cache is None:
            if self.catalog_path.exists():
                self._catalog_cache = json.loads(self.catalog_path.read_text(encoding="utf-8"))
            else:
                self._catalog_cache = {"presets": [], "output_language_modules": [], "genre_mixer": {}}
        return copy.deepcopy(self._catalog_cache)

    def _inject_language_modules(self, base: dict[str, Any]) -> dict[str, Any]:
        """Injects output_language pick_one group from catalog into runtime base copy without mutating file on disk."""
        catalog = self.load_catalog()
        lang_mods = catalog.get("output_language_modules") or []
        if not lang_mods:
            return base

        prompts = base.setdefault("prompts", [])
        existing_ids = {p.get("identifier") for p in prompts if isinstance(p, dict)}
        order = self._extract_flat_order(base.get("prompt_order", []))
        order_ids = {item["identifier"] for item in order}

        post_idx = next((i for i, item in enumerate(order) if item["identifier"] == "post_history"), len(order))
        lang_ids: list[str] = []

        for mod in lang_mods:
            ident = mod["identifier"]
            lang_ids.append(ident)
            if ident not in existing_ids:
                prompts.append(copy.deepcopy(mod))
                existing_ids.add(ident)
            if ident not in order_ids:
                order.insert(post_idx, {"identifier": ident, "enabled": bool(mod.get("enabled", False))})
                order_ids.add(ident)
                post_idx += 1

        base["prompt_order"] = order
        meta = base.setdefault("novelforge_meta", {})
        meta["pick_one"] = self._normalize_pick_one(meta)
        meta["pick_one"]["output_language"] = lang_ids
        groups = meta.get("groups") if isinstance(meta.get("groups"), dict) else {}
        for ident in lang_ids:
            groups[ident] = "output_language"
        meta["groups"] = groups
        return base

    @staticmethod
    def _normalize_pick_one(meta: dict[str, Any]) -> dict[str, list[str]]:
        """Return pick_one as {group: [members]} in BOTH stored shapes.

        The read-only baseline stores pick_one as a flat LIST of group names
        (with the membership map in novelforge_meta.groups as
        module -> group), while user presets and the test fixtures store it
        as a dict of group -> members. apply_toggles only works with the
        dict shape, so normalize here instead of crashing on the baseline.
        """
        raw = meta.get("pick_one")
        if isinstance(raw, dict):
            return {str(k): [m for m in v if isinstance(m, str)]
                    for k, v in raw.items() if isinstance(v, list)}
        if isinstance(raw, list):
            groups = meta.get("groups") if isinstance(meta.get("groups"), dict) else {}
            result: dict[str, list[str]] = {}
            for group in raw:
                if not isinstance(group, str):
                    continue
                members = [module for module, grp in groups.items() if grp == group]
                if members:
                    result[group] = members
            return result
        return {}

    @staticmethod
    def normalize_pick_one_groups(meta: dict[str, Any] | None) -> dict[str, list[str]]:
        """Public view of the normalized pick_one groups (UI + import glue)."""
        return PresetStore._normalize_pick_one(meta or {})

    @staticmethod
    def resolve_bound_preset_uid(metadata: Any, role_id: str | None = None) -> str | None:
        """Alias of the module-level resolve_bound_preset_uid()."""
        return resolve_bound_preset_uid(metadata, role_id)

    @staticmethod
    def resolve_active_preset(
        metadata: Any,
        *,
        manual_uid: str | None = None,
        role_id: str | None = None,
        scene_tags: list[str] | None = None,
        auto_match_tags: bool = False,
    ) -> tuple[str | None, str]:
        """Unified resolver for Manual, Semi-Automatic, and Automatic modes.

        Returns (preset_uid, reason) where reason explains the selection for UI.
        Priority: 1) manual_uid (explicit user choice), 2) scene_tags + preset_rules
        (semi-auto), 3) role_id + preset_by_role (auto by role), 4) preset_uid (project
        default), 5) builtin_default (system fallback).
        """
        # Level 1: Manual override (explicit user selection in UI)
        if isinstance(manual_uid, str) and manual_uid.strip():
            uid = manual_uid.strip()
            if uid != "auto":
                return uid, "manual_override"

        # Parse metadata
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata or "{}")
            except ValueError:
                metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}

        # Level 2: Semi-automatic by scene tags (preset_rules in metadata)
        if auto_match_tags and scene_tags:
            rules = metadata.get("preset_rules")
            if isinstance(rules, dict):
                for tag in scene_tags:
                    matched_uid = rules.get(tag)
                    if isinstance(matched_uid, str) and matched_uid.strip():
                        return matched_uid.strip(), f"semi_auto_tag:{tag}"

        # Level 3: Automatic by agent role
        if role_id:
            by_role = metadata.get("preset_by_role")
            if isinstance(by_role, dict):
                candidate = by_role.get(role_id)
                if isinstance(candidate, str) and candidate.strip():
                    return candidate.strip(), f"auto_role:{role_id}"

        # Level 4: Automatic by project default
        candidate = metadata.get("preset_uid")
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip(), "auto_project_default"

        # Level 5: System fallback
        return "builtin_default", "system_fallback"

    @staticmethod
    def preset_sampling_override(preset: dict[str, Any] | None) -> dict[str, Any]:
        """Map a resolved preset's settings_reference to runtime profile keys."""
        if not isinstance(preset, dict):
            return {}
        settings = preset.get("settings_reference") or {}
        if not isinstance(settings, dict):
            return {}
        override: dict[str, Any] = {}
        for src, dst in PRESET_SAMPLING_MAP.items():
            if src in settings and settings[src] is not None:
                override[dst] = settings[src]
        return override

    @staticmethod
    def _extract_flat_order(prompt_order: Any) -> list[dict[str, Any]]:
        if not isinstance(prompt_order, list):
            return []
        if prompt_order and isinstance(prompt_order[0], dict) and "order" in prompt_order[0]:
            chosen = next((entry for entry in prompt_order if entry.get("character_id") == 100000), prompt_order[0])
            raw_list = chosen.get("order") or []
        else:
            raw_list = prompt_order
        result: list[dict[str, Any]] = []
        for item in raw_list:
            if isinstance(item, dict) and isinstance(item.get("identifier"), str):
                result.append({"identifier": item["identifier"], "enabled": bool(item.get("enabled", True))})
        return result

    def _is_builtin_uid(self, uid: str) -> bool:
        if uid in ("builtin_default", "NovelForge_v2.2.4"):
            return True
        return any(p.get("uid") == uid for p in self.load_catalog().get("presets", []))

    def _builtin_module_ids(self) -> set[str]:
        """Set of module identifiers that ship with the built-in preset stack.

        A module is builtin when it appears in the runtime baseline
        (including the catalog-injected output_language modules) OR in the
        catalog's builtin presets' custom_prompts/output_language_modules.
        Any module a user preset adds that is NOT in this set is a user
        module — the backend-level builtin vs user tracking the module UI
        needs. Computed from read-only sources, never mutated.
        """
        ids: set[str] = set()
        base = self.load_base()
        for p in base.get("prompts", []):
            if isinstance(p, dict) and isinstance(p.get("identifier"), str):
                ids.add(p["identifier"])
        catalog = self.load_catalog()
        for entry in catalog.get("presets", []) or []:
            for cp in entry.get("custom_prompts", []) or []:
                if isinstance(cp, dict) and isinstance(cp.get("identifier"), str):
                    ids.add(cp["identifier"])
        for mod in catalog.get("output_language_modules", []) or []:
            if isinstance(mod, dict) and isinstance(mod.get("identifier"), str):
                ids.add(mod["identifier"])
        return ids

    @staticmethod
    def _mark_builtin_modules(preset: dict[str, Any], builtin_ids: set[str]) -> dict[str, Any]:
        """Stamp each prompt with a builtin flag so the UI can mark user modules.

        `builtin: true` for shipped modules, `builtin: false` for modules a
        user preset introduced (custom_prompts / full-format additions).
        Old data without the field still resolves (undefined == builtin on
        the UI) so this is backward-compatible.
        """
        prompts = preset.get("prompts")
        if isinstance(prompts, list):
            for p in prompts:
                if isinstance(p, dict) and isinstance(p.get("identifier"), str):
                    p["builtin"] = p["identifier"] in builtin_ids
        return preset

    def list_presets(self) -> list[dict[str, Any]]:
        catalog = self.load_catalog()
        items: list[dict[str, Any]] = [
            {
                "uid": "builtin_default",
                "name": self.load_base().get("name", "NovelForge v2.2.4"),
                "builtin": True,
                "format": "base",
                "category": "base",
                "featured": True,
                "tags": ["base", "default"],
            }
        ]
        for entry in catalog.get("presets", []):
            items.append(
                {
                    "uid": entry["uid"],
                    "name": entry["name"],
                    "builtin": True,
                    "format": "delta",
                    "category": entry.get("category", "workflow"),
                    "featured": bool(entry.get("featured", False)),
                    "tags": list(entry.get("tags", [])),
                    "i18n_key": entry.get("i18n_key", ""),
                }
            )
        if self.user_presets_dir.exists():
            for path in sorted(self.user_presets_dir.glob("*.json")):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    nf_meta = data.get("novelforge_meta") or {}
                    items.append(
                        {
                            "uid": path.stem,
                            "name": data.get("name") or path.stem,
                            "builtin": False,
                            "format": nf_meta.get("storage_format", "full"),
                            "category": nf_meta.get("category", "custom"),
                            "featured": True,
                            "tags": list(nf_meta.get("tags", ["custom"])),
                            "updated_at": nf_meta.get("updated_at", ""),
                        }
                    )
                except Exception as exc:
                    items.append(
                        {
                            "uid": path.stem,
                            "name": path.stem + " (corrupted)",
                            "builtin": False,
                            "format": "unknown",
                            "category": "corrupted",
                            "featured": False,
                            "tags": ["corrupted"],
                            "updated_at": "",
                            "corrupted": True,
                            "error": str(exc),
                        }
                    )
        return items

    def get_resolved_preset(self, uid: str) -> dict[str, Any]:
        self._validate_uid(uid)
        builtin_ids = self._builtin_module_ids()
        if uid in ("builtin_default", "NovelForge_v2.2.4"):
            preset = self.load_base()
            preset.setdefault("novelforge_meta", {})["uid"] = "builtin_default"
            preset["novelforge_meta"]["builtin"] = True
            self._mark_builtin_modules(preset, builtin_ids)
            return preset

        catalog_entry = next((p for p in self.load_catalog().get("presets", []) if p.get("uid") == uid), None)
        if catalog_entry is not None:
            resolved = self._apply_delta(self.load_base(), catalog_entry)
            resolved["name"] = catalog_entry["name"]
            meta = resolved.setdefault("novelforge_meta", {})
            meta["uid"] = uid
            meta["builtin"] = True
            meta["category"] = catalog_entry.get("category", "workflow")
            meta["i18n_key"] = catalog_entry.get("i18n_key", "")
            self._mark_builtin_modules(resolved, builtin_ids)
            return resolved

        user_path = self.user_presets_dir / f"{uid}.json"
        if not user_path.exists():
            raise PresetNotFoundError(f"Preset not found: {uid}")

        stored = json.loads(user_path.read_text(encoding="utf-8"))
        nf_meta = stored.get("novelforge_meta") or {}
        if nf_meta.get("storage_format") == "delta":
            resolved = self._apply_delta(self.load_base(), stored)
            resolved["name"] = stored.get("name", uid)
            r_meta = resolved.setdefault("novelforge_meta", {})
            r_meta.update(nf_meta)
            r_meta["uid"] = uid
            r_meta["builtin"] = False
            self._mark_builtin_modules(resolved, builtin_ids)
            return resolved

        stored.setdefault("novelforge_meta", {})["uid"] = uid
        stored["novelforge_meta"]["builtin"] = False
        stored["prompt_order"] = self._extract_flat_order(stored.get("prompt_order", []))
        self._mark_builtin_modules(stored, builtin_ids)
        return stored

    def _apply_delta(self, base: dict[str, Any], delta: dict[str, Any]) -> dict[str, Any]:
        result = copy.deepcopy(base)
        settings = result.setdefault("settings_reference", {})
        settings.update(delta.get("settings_overrides") or {})

        content_overrides = delta.get("content_overrides") or {}
        custom_prompts = delta.get("custom_prompts") or []
        prompts_by_id = {p["identifier"]: p for p in result.get("prompts", []) if isinstance(p, dict) and "identifier" in p}

        for ident, new_content in content_overrides.items():
            if ident in prompts_by_id and isinstance(new_content, str):
                prompts_by_id[ident]["content"] = new_content

        for cp in custom_prompts:
            if isinstance(cp, dict) and isinstance(cp.get("identifier"), str):
                ident = cp["identifier"]
                if ident in prompts_by_id:
                    prompts_by_id[ident].update(cp)
                else:
                    result["prompts"].append(copy.deepcopy(cp))
                    prompts_by_id[ident] = result["prompts"][-1]
        if isinstance(delta.get("prompt_order_override"), list):
            order = self._extract_flat_order(delta["prompt_order_override"])
        else:
            order = self._extract_flat_order(result.get("prompt_order", []))
        existing_order_ids = {item["identifier"] for item in order}
        for cp in custom_prompts:
            ident = cp.get("identifier")
            if isinstance(ident, str) and ident not in existing_order_ids:
                order.append({"identifier": ident, "enabled": bool(cp.get("enabled", True))})
        enabled_overrides = delta.get("enabled_overrides") or {}
        self.apply_toggles(result, order, enabled_overrides)
        result["prompt_order"] = order
        return result
    def apply_toggles(
        self,
        preset: dict[str, Any],
        order: list[dict[str, Any]],
        enabled_overrides: dict[str, bool],
        ) -> list[str]:
        """Applies enabled_overrides enforcing pick_one exclusivity and requires dependencies."""
        meta = preset.get("novelforge_meta") or {}
        pick_one_groups: dict[str, list[str]] = meta.get("pick_one") or {}
        requires_map: dict[str, list[str]] = meta.get("requires") or {}
        warnings: list[str] = []
        state_map = {item["identifier"]: bool(item.get("enabled", False)) for item in order}
        for ident, val in enabled_overrides.items():
            if ident in state_map:
                state_map[ident] = bool(val)
            else:
                # A catalog/template override naming a module the baseline does
                # not ship (e.g. memory_context_awareness) must surface, never
                # silently vanish: callers persist warnings next to the preset.
                warnings.append(f"Unknown module in overrides (ignored): {ident}")
        # Enforce pick_one groups
        for _group_name, members in pick_one_groups.items():
            explicit_true = [m for m in members if enabled_overrides.get(m) is True and m in state_map]
            if explicit_true:
                chosen = explicit_true[-1]
                for m in members:
                    if m in state_map:
                        state_map[m] = (m == chosen)
            else:
                active = [m for m in members if state_map.get(m)]
                if len(active) > 1:
                    for m in active[1:]:
                        state_map[m] = False
        # Resolve requires transitively when a module is enabled
        changed = True
        while changed:
            changed = False
            for ident, is_on in list(state_map.items()):
                if not is_on:
                    continue
                for req in requires_map.get(ident, []):
                    if req in state_map and not state_map[req]:
                        state_map[req] = True
                        changed = True
        # Sync back to order and prompts
        prompts_by_id = {p["identifier"]: p for p in preset.get("prompts", []) if isinstance(p, dict) and "identifier" in p}
        for item in order:
            ident = item["identifier"]
            item["enabled"] = state_map.get(ident, False)
            if ident in prompts_by_id:
                prompts_by_id[ident]["enabled"] = item["enabled"]
        for req_mod in MANDATORY_PARSER_MODULES:
            if req_mod in state_map and not state_map[req_mod]:
                warnings.append(f"Mandatory parser contract disabled: {req_mod}")
        return warnings
    def compose_genre_mix(
        self,
        *,
        name: str,
        primary_style: str,
        secondary_flavors: list[str] | None = None,
        weirdness: str = "medium",
        model_profile: str = "local_12b_32b",
        output_lang_module: str = "lang_en",
        base_mode: str = "mode_novel_pure",
        ) -> dict[str, Any]:
        catalog = self.load_catalog()
        mixer = catalog.get("genre_mixer") or {}
        if primary_style not in mixer.get("primary_styles", []):
            raise PresetError(f"Unknown primary_style: {primary_style}")
        if weirdness not in mixer.get("weirdness_dials", {}):
            raise PresetError(f"Unknown weirdness level: {weirdness}")
        if model_profile not in mixer.get("model_profiles", {}):
            raise PresetError(f"Unknown model_profile: {model_profile}")
        resolved = self.load_base()
        overrides: dict[str, bool] = {
            base_mode: True,
            primary_style: True,
            output_lang_module: True,
        }
        custom_prompts: list[dict[str, Any]] = []
        weird_cfg = mixer["weirdness_dials"][weirdness]
        custom_prompts.append(
            {
            "identifier": "mix_weirdness_dial",
            "name": f"Weirdness Dial ({weirdness})",
            "role": "system",
            "enabled": True,
            "content": weird_cfg["content"],
            }
        )
        flavors_by_id = {f["id"]: f for f in mixer.get("secondary_flavors", [])}
        chosen_tone: str | None = None
        for fid in secondary_flavors or []:
            fcfg = flavors_by_id.get(fid)
            if not fcfg:
                raise PresetError(f"Unknown secondary flavor: {fid}")
            if fcfg.get("tone"):
                chosen_tone = fcfg["tone"]
            for mod_id in fcfg.get("enable", []):
                overrides[mod_id] = True
            custom_prompts.append(
            {
            "identifier": f"mix_{fid}",
            "name": f"Genre Layer: {fid}",
            "role": "system",
            "enabled": True,
            "content": fcfg["prompt_addon"],
            }
            )
        if chosen_tone:
            overrides[chosen_tone] = True
        settings_overrides = copy.deepcopy(mixer["model_profiles"][model_profile].get("settings_overrides", {}))
        delta = {
        "settings_overrides": settings_overrides,
        "enabled_overrides": overrides,
        "custom_prompts": custom_prompts,
        }
        mixed = self._apply_delta(resolved, delta)
        mixed["name"] = name.strip() or "Custom Genre Mix"
        meta = mixed.setdefault("novelforge_meta", {})
        meta["category"] = "hybrid"
        meta["tags"] = ["custom", "genre-mix", primary_style, *(secondary_flavors or [])]
        return mixed
    def save_user_preset(
        self,
        *,
        name: str,
        preset_data: dict[str, Any],
        uid: str | None = None,
        storage_format: str = "delta",
        ) -> dict[str, Any]:
        if storage_format not in ("delta", "full"):
            raise PresetError("storage_format must be 'delta' or 'full'")
        clean_name = (name or "").strip()
        if not clean_name:
            raise PresetError("Preset name is required")
        target_uid = uid.strip() if isinstance(uid, str) and uid.strip() else f"user_{uuid.uuid4().hex[:12]}"
        self._validate_uid(target_uid)
        if self._is_builtin_uid(target_uid):
            raise PresetReadOnlyError("Cannot overwrite builtin preset; save as a new user preset")
        base = self.load_base()
        working = copy.deepcopy(preset_data)
        working["name"] = clean_name
        order = self._extract_flat_order(working.get("prompt_order", []))
        if not order:
            order = self._extract_flat_order(base.get("prompt_order", []))
        warnings = self.apply_toggles(working, order, {})
        working["prompt_order"] = order
        now = self._now_iso()
        self.user_presets_dir.mkdir(parents=True, exist_ok=True)
        dest = self.user_presets_dir / f"{target_uid}.json"
        created_at = now
        if dest.exists():
            try:
                old = json.loads(dest.read_text(encoding="utf-8"))
                created_at = (old.get("novelforge_meta") or {}).get("created_at") or now
            except Exception:
                pass
        if storage_format == "delta":
            payload = self._build_delta_payload(base, working, target_uid, clean_name, created_at, now)
        else:
            payload = working
        meta = payload.setdefault("novelforge_meta", {})
        meta["uid"] = target_uid
        meta["builtin"] = False
        meta["storage_format"] = storage_format
        meta["base_preset"] = self.base_preset_path.name
        meta["created_at"] = created_at
        meta["updated_at"] = now
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        builtin_ids = self._builtin_module_ids()
        new_ids = sorted(
            p["identifier"] for p in working.get("prompts", [])
            if isinstance(p, dict) and isinstance(p.get("identifier"), str)
            and p["identifier"] not in builtin_ids
        )
        return {
            "uid": target_uid,
            "name": clean_name,
            "format": storage_format,
            "warnings": warnings,
            "new_module_ids": new_ids,
        }
    def _build_delta_payload(
        self,
        base: dict[str, Any],
        working: dict[str, Any],
        uid: str,
        name: str,
        created_at: str,
        updated_at: str,
        ) -> dict[str, Any]:
        base_settings = base.get("settings_reference") or {}
        work_settings = working.get("settings_reference") or {}
        settings_overrides = {k: v for k, v in work_settings.items() if base_settings.get(k) != v}
        base_order = {x["identifier"]: x["enabled"] for x in self._extract_flat_order(base.get("prompt_order", []))}
        work_order_list = self._extract_flat_order(working.get("prompt_order", []))
        enabled_overrides = {
        x["identifier"]: x["enabled"]
        for x in work_order_list
        if x["identifier"] in base_order and base_order[x["identifier"]] != x["enabled"]
        }
        base_prompts = {p["identifier"]: p for p in base.get("prompts", []) if isinstance(p, dict) and "identifier" in p}
        content_overrides: dict[str, str] = {}
        custom_prompts: list[dict[str, Any]] = []
        for p in working.get("prompts", []):
            if not isinstance(p, dict) or "identifier" not in p:
                continue
            ident = p["identifier"]
            if ident in ST_MARKER_IDS:
                continue
            if ident not in base_prompts:
                custom_prompts.append(copy.deepcopy(p))
            elif p.get("content") != base_prompts[ident].get("content"):
                content_overrides[ident] = p.get("content", "")
        w_meta = working.get("novelforge_meta") or {}
        payload: dict[str, Any] = {
            "name": name,
            "version": working.get("version", base.get("version", "2.2.4")),
            "settings_overrides": settings_overrides,
            "enabled_overrides": enabled_overrides,
            "content_overrides": content_overrides,
            "custom_prompts": custom_prompts,
            "novelforge_meta": {
            "uid": uid,
            "builtin": False,
            "storage_format": "delta",
            "base_preset": self.base_preset_path.name,
            "category": w_meta.get("category", "custom"),
            "tags": w_meta.get("tags", ["custom"]),
            "st_markers": w_meta.get("st_markers", []),
            "created_at": created_at,
            "updated_at": updated_at,
            },
            }
        if [x["identifier"] for x in work_order_list] != list(base_order.keys()):
            payload["prompt_order_override"] = work_order_list
        return payload
    def delete_user_preset(self, uid: str) -> None:
        self._validate_uid(uid)
        if self._is_builtin_uid(uid):
            raise PresetReadOnlyError("Cannot delete builtin preset")
        path = self.user_presets_dir / f"{uid}.json"
        if not path.exists():
            raise PresetNotFoundError(f"Preset not found: {uid}")
        path.unlink()
    def export_sillytavern(self, uid: str) -> dict[str, Any]:
        """Exports a preset into SillyTavern 1.19.1 Prompt Manager Chat Completion JSON.

        Clean (lossless) presets — those imported from ST and tagged with a
        non-empty novelforge_meta.st_original_ids — export the original ST text
        via _st_raw_content, skip NovelForge-only scaffolding (_nf_injected and
        not in st_original_ids), and restore marker content/order from
        st_marker_contents / st_order_snapshot. All other presets use the
        classic layout unchanged.
        """
        resolved = self.get_resolved_preset(uid)
        settings = resolved.get("settings_reference") or {}
        meta = resolved.get("novelforge_meta") or {}
        clean_mode = isinstance(meta.get("st_original_ids"), list) and bool(meta.get("st_original_ids"))
        st_original_ids = set(meta.get("st_original_ids") or [])
        st_marker_contents = meta.get("st_marker_contents") or {}
        flat_order = self._extract_flat_order(resolved.get("prompt_order", []))
        prompts_by_id = {
        p["identifier"]: copy.deepcopy(p)
        for p in resolved.get("prompts", [])
        if isinstance(p, dict) and "identifier" in p
        }
        order_enabled = {x["identifier"]: bool(x.get("enabled")) for x in flat_order}

        def entry(ident: str, p: dict[str, Any], enabled: bool, content: str) -> dict[str, Any]:
            return {
                "identifier": ident,
                "name": p.get("name", ident),
                "role": p.get("role", "system"),
                "content": content,
                "enabled": bool(enabled),
                "marker": False,
                "system_prompt": True,
                "forbid_overrides": ident in MANDATORY_PARSER_MODULES,
                "injection_position": int(p.get("injection_position", 1 if ident in ("post_history", "tracker_scene") else 0)),
                "injection_depth": int(p.get("injection_depth", 0 if ident in ("post_history", "tracker_scene") else 4)),
                "injection_trigger": list(p.get("injection_trigger", [])),
            }

        st_prompts: list[dict[str, Any]] = [
            {
            "identifier": "nf_divider_core",
            "name": "=== NOVELFORGE MODULES ===",
            "role": "system",
            "content": "",
            "enabled": False,
            "marker": False,
            }
        ]
        st_order: list[dict[str, Any]] = [{"identifier": "nf_divider_core", "enabled": False}]
        post_history_items: list[tuple[dict[str, Any], dict[str, Any]]] = []

        def emit(ident: str, p: dict[str, Any], enabled: bool, content: str) -> None:
            if ident == "post_history":
                post_history_items.append((entry(ident, p, enabled, content), {"identifier": ident, "enabled": bool(enabled)}))
            else:
                st_prompts.append(entry(ident, p, enabled, content))
                st_order.append({"identifier": ident, "enabled": bool(enabled)})

        if clean_mode:
            ordered_ids: list[str] = []
            snapshot = meta.get("st_order_snapshot")
            if isinstance(snapshot, list):
                for x in snapshot:
                    if isinstance(x, str) and x not in ordered_ids:
                        ordered_ids.append(x)
            for item in flat_order:
                ident = item["identifier"]
                if ident != "nf_divider_core" and ident not in ordered_ids:
                    ordered_ids.append(ident)
            for ident in ordered_ids:
                if ident == "nf_divider_core":
                    continue
                if ident in ST_MARKER_IDS:
                    # Markers live in meta.st_marker_contents, not prompts.
                    st_prompts.append({
                        "identifier": ident,
                        "name": next((m["name"] for m in ST_MARKERS if m["identifier"] == ident), ident),
                        "role": "system",
                        "content": st_marker_contents.get(ident, ""),
                        "enabled": True,
                        "marker": True,
                    })
                    st_order.append({"identifier": ident, "enabled": True})
                    continue
                p = prompts_by_id.get(ident)
                if p is None:
                    continue
                if p.get("_nf_injected") and ident not in st_original_ids:
                    continue  # NF-only scaffolding (styles, override, mandatory): skip on ST export
                raw = p.get("_st_raw_content")
                content = raw if isinstance(raw, str) else p.get("content", "")
                emit(ident, p, order_enabled.get(ident, True), content)
            # markers not present in the snapshot: append enabled with stored content
            for ident in ST_MARKER_IDS:
                if ident in ordered_ids:
                    continue
                st_prompts.append({
                    "identifier": ident,
                    "name": next((m["name"] for m in ST_MARKERS if m["identifier"] == ident), ident),
                    "role": "system",
                    "content": st_marker_contents.get(ident, ""),
                    "enabled": True,
                    "marker": True,
                })
                st_order.append({"identifier": ident, "enabled": True})
        else:
            # Classic layout (backward compatible with the roundtrip test).
            for item in flat_order:
                ident = item["identifier"]
                if ident in ST_MARKER_IDS:
                    continue
                p = prompts_by_id.get(ident)
                if not p:
                    continue
                if ident == "post_history":
                    post_history_items.append((entry(ident, p, bool(item["enabled"]), p.get("content", "")),
                                               {"identifier": ident, "enabled": bool(item["enabled"])}))
                else:
                    st_prompts.append(entry(ident, p, bool(item["enabled"]), p.get("content", "")))
                    st_order.append({"identifier": ident, "enabled": bool(item["enabled"])})
            for marker in ST_MARKERS:
                st_prompts.append(copy.deepcopy(marker))
                st_order.append({"identifier": marker["identifier"], "enabled": True})
        for entry_item, ord_item in post_history_items:
            st_prompts.append(entry_item)
            st_order.append(ord_item)
        return {
            "name": resolved.get("name", uid),
            "temperature": float(settings.get("temperature", 0.9)),
            "top_p": float(settings.get("top_p", 0.92)),
            "top_k": int(settings.get("top_k", 0)),
            "min_p": float(settings.get("min_p", 0.05)),
            "repetition_penalty": float(settings.get("repetition_penalty", 1.05)),
            "dry_multiplier": float(settings.get("dry_multiplier", 0.8)),
            "dry_base": float(settings.get("dry_base", 1.75)),
            "dry_allowed_length": int(settings.get("dry_allowed_length", 2)),
            "openai_max_context": int(settings.get("max_context", 32768)),
            "openai_max_tokens": int(settings.get("max_tokens", 2048)),
            "squash_system_messages": True,
            "prompts": st_prompts,
            "prompt_order": [
            {"character_id": 100000, "order": copy.deepcopy(st_order)},
            {"character_id": 100001, "order": copy.deepcopy(st_order)},
            ],
            "novelforge_meta": copy.deepcopy(meta),
            }
    def _build_clean_import(
        self,
        base: dict[str, Any],
        incoming: dict[str, Any],
        incoming_prompts: list[Any],
    ) -> tuple[dict[str, Any], set[str], dict[str, str], list[str]]:
        """Build a clean standalone preset from a foreign ST file.

        Base style/genre modules are disabled (kept in the list for manual
        re-enable) and stamped _nf_injected; only the 2 mandatory parser
        contracts stay enabled (also _nf_injected: NF-only scaffolding that a
        ST export must not carry). ST modules override/append, cleaned, with
        _st_raw_content kept for lossless export. Empty separators are forced
        disabled. Returns (working, st_original_ids, marker_contents, preserved_markers).
        """
        working = copy.deepcopy(base)
        working["name"] = (incoming.get("name") or "Imported Preset").strip()
        _apply_st_settings(working, incoming)

        mandatory = set(MANDATORY_PARSER_MODULES)
        marker_ids = ST_MARKER_IDS | {"nf_divider_core"}

        # ST identifiers that override/append base modules (computed before the
        # disable pass so those base modules are left for the ST merge pass).
        st_ids: set[str] = set()
        for p in incoming_prompts:
            if isinstance(p, dict) and isinstance(p.get("identifier"), str):
                ident = p["identifier"]
                if ident in marker_ids:
                    continue
                st_ids.add(ident)

        # Disable base style/genre modules; keep mandatory and ST-overridden base
        # modules for the merge pass below.
        base_prompts = {p["identifier"]: p for p in working.get("prompts", [])
                        if isinstance(p, dict) and "identifier" in p}
        for p in working.get("prompts", []):
            if not isinstance(p, dict) or "identifier" not in p:
                continue
            ident = p["identifier"]
            if ident in mandatory:
                p["enabled"] = True
                p["_nf_injected"] = True  # NF-only scaffolding; skipped on ST export
            elif ident in st_ids:
                pass  # ST merge pass enables/replaces this base module
            elif ident in marker_ids:
                pass  # not an NF base module normally; leave untouched
            else:
                p["enabled"] = False
                p["_nf_injected"] = True

        # Merge ST prompts (cleaned, lossless raw, separators disabled).
        marker_contents: dict[str, str] = {}
        preserved_markers: list[str] = []
        for p in incoming_prompts:
            if not isinstance(p, dict) or not isinstance(p.get("identifier"), str):
                continue
            ident = p["identifier"]
            if ident in marker_ids or p.get("marker") is True:
                preserved_markers.append(ident)
                marker_contents[ident] = p.get("content", "")
                continue
            if ident == "nf_divider_core":
                continue
            raw = str(p.get("content", ""))
            cleaned = _clean_st_prompt_text(raw)
            enabled = bool(p.get("enabled", True))
            if _is_st_separator(p.get("content", "")):
                enabled = False
            if ident in base_prompts:
                target = base_prompts[ident]
                target["content"] = cleaned
                target["enabled"] = enabled
                target.pop("_nf_injected", None)  # ST owns this module now
                for extra in ("injection_position", "injection_depth", "injection_trigger", "role"):
                    if extra in p:
                        target[extra] = p[extra]
                if raw != cleaned:
                    target["_st_raw_content"] = raw
            else:
                entry = copy.deepcopy(p)
                entry["content"] = cleaned
                entry["enabled"] = enabled
                entry.setdefault("role", "system")
                entry.setdefault("marker", False)
                if raw != cleaned:
                    entry["_st_raw_content"] = raw
                working["prompts"].append(entry)

        # prompt_order: ST order (incoming prompt_order or synthesized from the
        # per-prompt enabled flags) + base modules not in ST (mandatory enabled,
        # others disabled) + a completeness sweep for any prompt missing from order.
        if "prompt_order" in incoming:
            st_order = [x for x in self._extract_flat_order(incoming["prompt_order"])
                        if x["identifier"] not in marker_ids and x["identifier"] != "nf_divider_core"]
        else:
            st_order = [x for x in _synthesize_order_from_prompts(incoming_prompts)
                        if x["identifier"] not in marker_ids and x["identifier"] != "nf_divider_core"]
        st_enabled = {
            p["identifier"]: (bool(p.get("enabled", True)) and not _is_st_separator(p.get("content", "")))
            for p in incoming_prompts
            if isinstance(p, dict) and isinstance(p.get("identifier"), str)
        }
        for item in st_order:
            if item["identifier"] in st_enabled:
                item["enabled"] = st_enabled[item["identifier"]]
        seen = {x["identifier"] for x in st_order}
        for item in self._extract_flat_order(base.get("prompt_order", [])):
            ident = item["identifier"]
            if ident in seen:
                continue
            seen.add(ident)
            st_order.append({"identifier": ident, "enabled": ident in mandatory})
        for p in working.get("prompts", []):
            if not isinstance(p, dict) or "identifier" not in p:
                continue
            ident = p["identifier"]
            if ident in seen or ident in marker_ids:
                continue
            seen.add(ident)
            st_order.append({
                "identifier": ident,
                "enabled": bool(p.get("enabled", True)) and not _is_st_separator(p.get("content", "")),
            })
        working["prompt_order"] = st_order

        # Meta: original ST ids, marker contents, and a flat order snapshot
        # (markers + modules + divider) used to restore them on export.
        w_meta = working.setdefault("novelforge_meta", {})
        w_meta["st_original_ids"] = sorted(st_ids)
        w_meta["st_marker_contents"] = marker_contents
        w_meta["st_markers"] = preserved_markers
        if "prompt_order" in incoming:
            snap_items = self._extract_flat_order(incoming["prompt_order"])
        else:
            snap_items = _synthesize_order_from_prompts(incoming_prompts)
        snapshot: list[str] = []
        for x in snap_items:
            ident = x.get("identifier")
            if isinstance(ident, str) and ident not in snapshot:
                snapshot.append(ident)
        w_meta["st_order_snapshot"] = snapshot

        return working, st_ids, marker_contents, preserved_markers

    def _add_st_override_module(self, working: dict[str, Any], conflicts: list[tuple[str, str]]) -> dict[str, Any]:
        """Append an enabled, _nf_injected override module at the end of the order.

        Carries the priority [NovelForge Override] rule so a prose-only ST module
        cannot block mandatory output blocks. Skipped on ST export (_nf_injected
        and not in st_original_ids). Returns working.
        """
        rule = _ST_OVERRIDE_RULE
        if conflicts:
            rule += " Conflicting ST modules: " + "; ".join(
                f"{ident} ({match})" for ident, match in conflicts)
        prompts = working.setdefault("prompts", [])
        existing = next((p for p in prompts if isinstance(p, dict) and p.get("identifier") == _ST_OVERRIDE_ID), None)
        if existing is not None:
            existing["content"] = rule
            existing["enabled"] = True
            existing["_nf_injected"] = True
        else:
            prompts.append({
                "identifier": _ST_OVERRIDE_ID,
                "name": "NovelForge ST contract override",
                "role": "system",
                "content": rule,
                "enabled": True,
                "marker": False,
                "_nf_injected": True,
            })
        order = self._extract_flat_order(working.get("prompt_order", []))
        order = [x for x in order if x["identifier"] != _ST_OVERRIDE_ID]
        order.append({"identifier": _ST_OVERRIDE_ID, "enabled": True})
        working["prompt_order"] = order
        return working

    def import_sillytavern(
        self,
        raw_bytes: bytes,
        *,
        name_override: str | None = None,
        storage_format: str = "delta",
        clean_import: bool | None = None,
        ) -> dict[str, Any]:
        if len(raw_bytes) > MAX_IMPORT_BYTES:
            raise PresetError("Preset file exceeds 2 MB limit")
        try:
            incoming = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise PresetError("Invalid JSON preset file") from exc
        if not isinstance(incoming, dict):
            raise PresetError("Preset root must be a JSON object")

        is_foreign_st = not (isinstance(incoming.get("novelforge_meta"), dict) and incoming["novelforge_meta"])
        if clean_import is None:
            clean_import = is_foreign_st
        use_clean = bool(clean_import and is_foreign_st)
        incoming_prompts = incoming.get("prompts") if isinstance(incoming.get("prompts"), list) else []

        base = self.load_base()
        if use_clean:
            working, st_ids, marker_contents, preserved_markers = self._build_clean_import(
                base, incoming, incoming_prompts)
        else:
            # Legacy path (NF-native re-import or explicit clean_import=False):
            # original base-mixing behavior, unchanged for backward compatibility.
            working = copy.deepcopy(base)
            working["name"] = (name_override or incoming.get("name") or "Imported Preset").strip()
            _apply_st_settings(working, incoming)
            if isinstance(incoming.get("prompts"), list):
                base_prompts = {p["identifier"]: p for p in working["prompts"] if "identifier" in p}
                preserved_markers = []
                for p in incoming["prompts"]:
                    if not isinstance(p, dict) or not isinstance(p.get("identifier"), str):
                        continue
                    ident = p["identifier"]
                    if ident in ST_MARKER_IDS or p.get("marker") is True:
                        preserved_markers.append(ident)
                        continue
                    if ident == "nf_divider_core":
                        continue
                    if ident in base_prompts:
                        base_prompts[ident]["content"] = str(p.get("content", base_prompts[ident].get("content", "")))
                        for extra in ("injection_position", "injection_depth", "injection_trigger", "role"):
                            if extra in p:
                                base_prompts[ident][extra] = p[extra]
                    else:
                        working["prompts"].append(copy.deepcopy(p))
                working.setdefault("novelforge_meta", {})["st_markers"] = preserved_markers
            if "prompt_order" in incoming:
                imported_order = self._extract_flat_order(incoming["prompt_order"])
                filtered_order = [x for x in imported_order if x["identifier"] not in ST_MARKER_IDS and x["identifier"] != "nf_divider_core"]
                if filtered_order:
                    seen = {x["identifier"] for x in filtered_order}
                    for b_item in self._extract_flat_order(base.get("prompt_order", [])):
                        if b_item["identifier"] not in seen:
                            filtered_order.append(b_item)
                working["prompt_order"] = filtered_order
            base_meta = base.get("novelforge_meta") or {}
            w_meta = working.setdefault("novelforge_meta", {})
            w_meta["pick_one"] = copy.deepcopy(base_meta.get("pick_one", {}))
            w_meta["requires"] = copy.deepcopy(base_meta.get("requires", {}))
            w_meta["groups"] = copy.deepcopy(base_meta.get("groups", {}))
            st_ids, marker_contents = set(), {}

        if use_clean:
            w_meta = working.setdefault("novelforge_meta", {})
            base_meta = base.get("novelforge_meta") or {}
            w_meta["pick_one"] = copy.deepcopy(base_meta.get("pick_one", {}))
            w_meta["requires"] = copy.deepcopy(base_meta.get("requires", {}))
            w_meta["groups"] = copy.deepcopy(base_meta.get("groups", {}))
            conflicts = _detect_st_conflicts(incoming_prompts)
            w_meta["st_conflicts"] = [{"identifier": i, "match": m} for i, m in conflicts]
            if conflicts:
                working = self._add_st_override_module(working, conflicts)

        result = self.save_user_preset(
            name=working["name"],
            preset_data=working,
            storage_format=("full" if use_clean else storage_format),
        )
        if use_clean:
            warnings = list(result.get("warnings") or [])
            for ident, match in _detect_st_conflicts(incoming_prompts):
                warnings.append(
                    f"ST conflict in '{ident}': '{match}' — [NovelForge Override] appended "
                    f"to {_ST_OVERRIDE_ID}; disable that module if unintended.")
            result["warnings"] = warnings
            result["clean_import"] = True
            result["st_original_ids"] = sorted(st_ids)
        return result
    def render_system_preview(self, preset: dict[str, Any]) -> dict[str, Any]:
        """Dry-run prompt itemization with approximate token count and budget status."""
        order = self._extract_flat_order(preset.get("prompt_order", []))
        prompts_by_id = {p["identifier"]: p for p in preset.get("prompts", []) if isinstance(p, dict) and "identifier" in p}
        blocks: list[str] = []
        active_ids: list[str] = []
        for item in order:
            if not item.get("enabled"):
                continue
            ident = item["identifier"]
            p = prompts_by_id.get(ident)
            if p and p.get("content"):
                blocks.append(f"### {ident}\n{p['content']}")
            active_ids.append(ident)
        compiled = "\n\n".join(blocks)
        est_tokens = max(1, round(len(compiled) / 3.6)) if compiled else 0
        budget_level = "green" if est_tokens < 4500 else ("yellow" if est_tokens <= 7000 else "red")
        return {
            "compiled_prompt": compiled,
            "active_modules": active_ids,
            "estimated_tokens": est_tokens,
            "budget_level": budget_level,
            }