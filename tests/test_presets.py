import copy
import json
import tempfile
import unittest
from pathlib import Path

from novelforge_runtime.presets import (
    PresetError,
    PresetNotFoundError,
    PresetReadOnlyError,
    PresetStore,
)


def _sample_base_preset() -> dict:
    return {
        "name": "NovelForge v2.2.4",
        "version": "2.2.4",
        "settings_reference": {
            "temperature": 0.9,
            "top_p": 0.92,
            "top_k": 0,
            "min_p": 0.05,
            "repetition_penalty": 1.05,
            "dry_multiplier": 0.8,
            "dry_base": 1.75,
            "dry_allowed_length": 2,
            "max_context": 32768,
            "max_tokens": 2048,
        },
        "prompts": [
            {"identifier": "core_output_contract", "name": "Output Contract", "role": "system", "enabled": True, "content": "Emit [TRACKER_UPDATE] and [EVENT] in English."},
            {"identifier": "tracker_update_contract", "name": "Tracker Contract", "role": "system", "enabled": True, "content": "[TRACKER_UPDATE] schema."},
            {"identifier": "core_uncertainty", "name": "Core Uncertainty", "role": "system", "enabled": False, "content": "Track uncertainty."},
            {"identifier": "engine_knowledge", "name": "Engine Knowledge", "role": "system", "enabled": False, "content": "Track knowledge."},
            {"identifier": "tracker_secrets", "name": "Tracker Secrets", "role": "system", "enabled": False, "content": "Track secrets."},
            {"identifier": "mode_novel_pure", "name": "Pure Novel", "role": "system", "enabled": False, "content": "Pure novel mode."},
            {"identifier": "mode_universal_hybrid", "name": "Universal Hybrid", "role": "system", "enabled": True, "content": "Hybrid mode."},
            {"identifier": "style_restrained_literary", "name": "Literary", "role": "system", "enabled": True, "content": "Literary prose."},
            {"identifier": "style_atmospheric_magic_realism", "name": "Magic Realism", "role": "system", "enabled": False, "content": "Magic realism."},
            {"identifier": "tonal_literary", "name": "Tonal Literary", "role": "system", "enabled": True, "content": "Literary tone."},
            {"identifier": "tonal_technoir", "name": "Tonal Tech-Noir", "role": "system", "enabled": False, "content": "Tech-noir tone."},
            {"identifier": "engine_world_core", "name": "World Core", "role": "system", "enabled": False, "content": "World rules."},
            {"identifier": "engine_mystery_logic", "name": "Mystery Logic", "role": "system", "enabled": False, "content": "Mystery logic."},
            {"identifier": "engine_factions", "name": "Factions", "role": "system", "enabled": False, "content": "Factions."},
            {"identifier": "engine_character_perception", "name": "Perception", "role": "system", "enabled": False, "content": "Perception."},
            {"identifier": "tracker_clues", "name": "Clues", "role": "system", "enabled": False, "content": "Clues."},
            {"identifier": "tracker_factions", "name": "Tracker Factions", "role": "system", "enabled": False, "content": "Tracker factions."},
            {"identifier": "tracker_scene", "name": "Tracker Scene", "role": "system", "enabled": True, "content": "Scene state."},
            {"identifier": "post_history", "name": "Post History", "role": "system", "enabled": True, "content": "Follow active output_language; keep tags in English."},
        ],
        "prompt_order": [
            {"identifier": "core_output_contract", "enabled": True},
            {"identifier": "tracker_update_contract", "enabled": True},
            {"identifier": "core_uncertainty", "enabled": False},
            {"identifier": "engine_knowledge", "enabled": False},
            {"identifier": "tracker_secrets", "enabled": False},
            {"identifier": "mode_novel_pure", "enabled": False},
            {"identifier": "mode_universal_hybrid", "enabled": True},
            {"identifier": "style_restrained_literary", "enabled": True},
            {"identifier": "style_atmospheric_magic_realism", "enabled": False},
            {"identifier": "tonal_literary", "enabled": True},
            {"identifier": "tonal_technoir", "enabled": False},
            {"identifier": "engine_world_core", "enabled": False},
            {"identifier": "engine_mystery_logic", "enabled": False},
            {"identifier": "engine_factions", "enabled": False},
            {"identifier": "engine_character_perception", "enabled": False},
            {"identifier": "tracker_clues", "enabled": False},
            {"identifier": "tracker_factions", "enabled": False},
            {"identifier": "tracker_scene", "enabled": True},
            {"identifier": "post_history", "enabled": True},
        ],
        "novelforge_meta": {
            "pick_one": {
                "execution_mode": ["mode_novel_pure", "mode_universal_hybrid"],
                "style_module": ["style_restrained_literary", "style_atmospheric_magic_realism"],
                "tonal_range": ["tonal_literary", "tonal_technoir"],
            },
            "requires": {
                "tracker_secrets": ["engine_knowledge"],
                "engine_knowledge": ["core_uncertainty"],
            },
            "groups": {},
        },
    }


def _foreign_st_preset() -> dict:
    """A genuine SillyTavern preset (no novelforge_meta) with ST-only modules,
    an overridden base module carrying ST author comments/macros, and markers."""
    return {
        "name": "Foreign ST Scene",
        "prompts": [
            {"identifier": "style_restrained_literary", "name": "Literary", "role": "system",
             "content": "ST literary prose\n{{// strip this comment}}", "enabled": True, "marker": False,
             "system_prompt": True, "forbid_overrides": False,
             "injection_position": 0, "injection_depth": 4, "injection_trigger": []},
            {"identifier": "my_st_scene_voice", "name": "Scene Voice", "role": "system",
             "content": "{{char}} custom scene voice", "enabled": True, "marker": False,
             "system_prompt": True, "forbid_overrides": False,
             "injection_position": 0, "injection_depth": 4, "injection_trigger": []},
            {"identifier": "chatHistory", "name": "Chat History", "role": "system",
             "content": "[[History]]", "enabled": True, "marker": True,
             "system_prompt": True, "forbid_overrides": False,
             "injection_position": 0, "injection_depth": 4, "injection_trigger": []},
            {"identifier": "worldInfoBefore", "name": "World Info", "role": "system",
             "content": "[[World]]", "enabled": True, "marker": True,
             "system_prompt": True, "forbid_overrides": False,
             "injection_position": 0, "injection_depth": 4, "injection_trigger": []},
            {"identifier": "post_history", "name": "Post History", "role": "system",
             "content": "Follow output_language; keep tags in English.", "enabled": True, "marker": False,
             "system_prompt": True, "forbid_overrides": False,
             "injection_position": 1, "injection_depth": 0, "injection_trigger": []},
        ],
        "prompt_order": [
            {"character_id": 100000, "order": [
                {"identifier": "chatHistory", "enabled": True},
                {"identifier": "style_restrained_literary", "enabled": True},
                {"identifier": "my_st_scene_voice", "enabled": True},
                {"identifier": "worldInfoBefore", "enabled": True},
                {"identifier": "post_history", "enabled": True},
            ]},
            {"character_id": 100001, "order": [
                {"identifier": "chatHistory", "enabled": True},
                {"identifier": "style_restrained_literary", "enabled": True},
                {"identifier": "my_st_scene_voice", "enabled": True},
                {"identifier": "worldInfoBefore", "enabled": True},
                {"identifier": "post_history", "enabled": True},
            ]},
        ],
    }


class PresetSystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.base_path = root / "NovelForge_v2.2.4.json"
        self.base_raw = json.dumps(_sample_base_preset(), indent=2)
        self.base_path.write_text(self.base_raw, encoding="utf-8")

        real_catalog = Path(__file__).resolve().parents[1] / "novelforge_runtime" / "presets_catalog.json"
        self.catalog_path = real_catalog
        self.user_dir = root / "data" / "presets"
        self.store = PresetStore(self.base_path, self.catalog_path, self.user_dir)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_builtin_catalog_has_26_plus_presets_and_9_languages(self) -> None:
        catalog = self.store.load_catalog()
        self.assertGreaterEqual(len(catalog["presets"]), 26)
        self.assertEqual(len(catalog["output_language_modules"]), 9)
        listed = self.store.list_presets()
        self.assertTrue(all(item["builtin"] for item in listed))

    def test_base_preset_is_immutable_and_never_modified_on_disk(self) -> None:
        with self.assertRaises(PresetReadOnlyError):
            self.store.save_user_preset(
                name="Hack Base",
                preset_data=self.store.load_base(),
                uid="builtin_default",
            )
        with self.assertRaises(PresetReadOnlyError):
            self.store.delete_user_preset("builtin_novel_literary")

        self.assertEqual(self.base_path.read_text(encoding="utf-8"), self.base_raw)

    def test_delta_and_full_storage_formats_and_mandatory_warning(self) -> None:
        base = self.store.get_resolved_preset("builtin_default")
        modified = copy.deepcopy(base)
        modified["settings_reference"]["temperature"] = 0.62
        self.store.apply_toggles(
            modified,
            modified["prompt_order"],
            {"tracker_secrets": True, "lang_uk": True, "core_output_contract": False},
        )

        saved_delta = self.store.save_user_preset(name="My Delta Mix", preset_data=modified, storage_format="delta")
        self.assertTrue(any("core_output_contract" in w for w in saved_delta["warnings"]))

        delta_file = json.loads((self.user_dir / f"{saved_delta['uid']}.json").read_text(encoding="utf-8"))
        self.assertEqual(delta_file["novelforge_meta"]["storage_format"], "delta")
        self.assertNotIn("prompts", delta_file)
        self.assertTrue(delta_file["enabled_overrides"]["core_uncertainty"])
        self.assertTrue(delta_file["enabled_overrides"]["engine_knowledge"])
        self.assertTrue(delta_file["enabled_overrides"]["lang_uk"])
        self.assertFalse(delta_file["enabled_overrides"]["lang_en"])

        resolved_delta = self.store.get_resolved_preset(saved_delta["uid"])
        self.assertEqual(resolved_delta["settings_reference"]["temperature"], 0.62)

        saved_full = self.store.save_user_preset(name="My Full Preset", preset_data=modified, storage_format="full")
        full_file = json.loads((self.user_dir / f"{saved_full['uid']}.json").read_text(encoding="utf-8"))
        self.assertEqual(full_file["novelforge_meta"]["storage_format"], "full")
        self.assertIn("prompts", full_file)

        self.store.delete_user_preset(saved_full["uid"])
        with self.assertRaises(PresetNotFoundError):
            self.store.get_resolved_preset(saved_full["uid"])

    def test_genre_mixer_combines_layers_and_weirdness(self) -> None:
        mixed = self.store.compose_genre_mix(
            name="Urban Magic Noir",
            primary_style="style_atmospheric_magic_realism",
            secondary_flavors=["flavor_noir_investigation", "flavor_magic_rules"],
            weirdness="high",
            model_profile="local_12b_32b",
            output_lang_module="lang_ru",
        )
        preview = self.store.render_system_preview(mixed)
        self.assertIn("mix_weirdness_dial", preview["active_modules"])
        self.assertIn("mix_flavor_noir_investigation", preview["active_modules"])
        self.assertIn("mix_flavor_magic_rules", preview["active_modules"])
        self.assertIn("lang_ru", preview["active_modules"])
        self.assertNotIn("lang_en", preview["active_modules"])
        self.assertIn("[TRACKER_UPDATE]", preview["compiled_prompt"])

    def test_sillytavern_1_19_1_roundtrip_and_size_guard(self) -> None:
        with self.assertRaises(PresetError):
            self.store.import_sillytavern(b"x" * (2 * 1024 * 1024 + 10))

        mixed = self.store.compose_genre_mix(
            name="ST Export Test",
            primary_style="style_restrained_literary",
            secondary_flavors=["flavor_noir_investigation"],
            weirdness="medium",
            output_lang_module="lang_ja",
        )
        saved = self.store.save_user_preset(name="ST Export Test", preset_data=mixed, storage_format="full")
        st_json = self.store.export_sillytavern(saved["uid"])
        self.assertEqual(len(st_json["prompt_order"]), 2)
        self.assertEqual(st_json["prompt_order"][0]["character_id"], 100000)
        self.assertEqual(st_json["prompt_order"][1]["character_id"], 100001)
        order_ids = [x["identifier"] for x in st_json["prompt_order"][0]["order"]]
        self.assertIn("chatHistory", order_ids)
        self.assertIn("worldInfoBefore", order_ids)
        self.assertLess(order_ids.index("chatHistory"), order_ids.index("post_history"))
        post_entry = next(p for p in st_json["prompts"] if p["identifier"] == "post_history")
        self.assertEqual(post_entry["injection_position"], 1)
        self.assertEqual(post_entry["injection_depth"], 0)
        contract_entry = next(p for p in st_json["prompts"] if p["identifier"] == "core_output_contract")
        self.assertTrue(contract_entry["forbid_overrides"])
        imported = self.store.import_sillytavern(
        json.dumps(st_json).encode("utf-8"),
        name_override="Reimported ST",
        storage_format="delta",
        )
        reloaded = self.store.get_resolved_preset(imported["uid"])
        self.assertIn("chatHistory", reloaded["novelforge_meta"]["st_markers"])
        active_order = {x["identifier"]: x["enabled"] for x in reloaded["prompt_order"]}
        self.assertTrue(active_order["lang_ja"])
        self.assertFalse(active_order["lang_en"])

    def test_clean_import_is_lossless_and_exports_st_only(self) -> None:
        foreign = _foreign_st_preset()
        saved = self.store.import_sillytavern(json.dumps(foreign).encode("utf-8"), name_override="Clean ST")
        self.assertTrue(saved["clean_import"])
        self.assertIn("style_restrained_literary", saved["st_original_ids"])
        self.assertIn("my_st_scene_voice", saved["st_original_ids"])
        self.assertIn("post_history", saved["st_original_ids"])
        self.assertNotIn("chatHistory", saved["st_original_ids"])  # markers restored separately

        exported = self.store.export_sillytavern(saved["uid"])
        by_id = {p["identifier"]: p for p in exported["prompts"]}
        # Lossless: the original ST text (comments/macros) is preserved on export.
        self.assertEqual(by_id["style_restrained_literary"]["content"], "ST literary prose\n{{// strip this comment}}")
        self.assertEqual(by_id["my_st_scene_voice"]["content"], "{{char}} custom scene voice")
        # Markers restored with stored content and flagged as markers.
        self.assertTrue(by_id["chatHistory"]["marker"])
        self.assertEqual(by_id["chatHistory"]["content"], "[[History]]")
        self.assertTrue(by_id["worldInfoBefore"]["marker"])
        self.assertEqual(by_id["worldInfoBefore"]["content"], "[[World]]")
        # post_history contract placement preserved.
        self.assertEqual(by_id["post_history"]["injection_position"], 1)
        self.assertEqual(by_id["post_history"]["injection_depth"], 0)
        # NF-only content modules are omitted from a clean ST export; only the
        # empty nf_divider_core divider container remains (disabled, as in classic export).
        self.assertNotIn("core_output_contract", by_id)
        self.assertNotIn("tracker_update_contract", by_id)
        self.assertIn("nf_divider_core", by_id)
        self.assertFalse(by_id["nf_divider_core"]["enabled"])
        self.assertEqual(by_id["nf_divider_core"]["content"], "")
        # Order: chatHistory before post_history.
        order_ids = [x["identifier"] for x in exported["prompt_order"][0]["order"]]
        self.assertLess(order_ids.index("chatHistory"), order_ids.index("post_history"))

        # Re-importing the clean export and re-exporting keeps the ST payload intact.
        reimported = self.store.import_sillytavern(
            json.dumps(exported).encode("utf-8"), name_override="Clean ST Reimport")
        reexport = self.store.export_sillytavern(reimported["uid"])
        rby = {p["identifier"]: p for p in reexport["prompts"]}
        self.assertEqual(rby["style_restrained_literary"]["content"], "ST literary prose\n{{// strip this comment}}")
        self.assertEqual(rby["my_st_scene_voice"]["content"], "{{char}} custom scene voice")
        self.assertIn("chatHistory", [p["identifier"] for p in reexport["prompts"]])
        self.assertIn("worldInfoBefore", [p["identifier"] for p in reexport["prompts"]])

    def test_real_baseline_resolves_all_catalog_templates(self) -> None:
        """Regression: the shipped baseline stores pick_one as a LIST of
        group names (membership in groups module->group). Normalization must
        turn it into dict groups, inject output_language, and resolve every
        catalog template without crashing or losing modules silently."""
        repo_root = Path(__file__).resolve().parents[1]
        real_base = repo_root / "NovelForge_v2.2.4.json"
        real_catalog = repo_root / "novelforge_runtime" / "presets_catalog.json"
        tmp_store = PresetStore(real_base, real_catalog, self.user_dir)
        base = tmp_store.load_base()
        meta = base.get("novelforge_meta") or {}
        groups = PresetStore.normalize_pick_one_groups(meta)
        self.assertIn("output_language", groups)
        self.assertEqual(len(groups["output_language"]), 9)
        for required in ("execution_mode", "autonomy_level", "pov_tense", "style_module", "tonal_range"):
            self.assertIn(required, groups)
        self.assertTrue(all(isinstance(v, list) and v for v in groups.values()))

        listed = tmp_store.list_presets()
        self.assertGreaterEqual(len(listed), 27)  # baseline + 26 catalog
        base_ids = {p.get("identifier") for p in base.get("prompts", [])}
        self.assertIn("core_output_contract", base_ids)
        self.assertIn("post_history", base_ids)
        for lang in ("lang_en", "lang_ru", "lang_uk", "lang_ja"):
            self.assertIn(lang, base_ids)

        for entry in listed:
            if not entry["builtin"] or entry["uid"] == "builtin_default":
                continue
            resolved = tmp_store.get_resolved_preset(entry["uid"])
            preview = tmp_store.render_system_preview(resolved)
            self.assertIn("[TRACKER_UPDATE]", preview["compiled_prompt"], entry["uid"])
            self.assertGreater(preview["estimated_tokens"], 0, entry["uid"])
            order_ids = [x["identifier"] for x in resolved["prompt_order"]]
            # Every template keeps exactly one active output_language module.
            active_langs = [lang for lang in groups["output_language"]
                            if any(x["identifier"] == lang and x["enabled"] for x in resolved["prompt_order"])]
            self.assertEqual(len(active_langs), 1, entry["uid"])

        # The shipped catalog references one module the baseline does not
        # ship; apply_toggles must surface it as a warning, never drop it.
        warnings = tmp_store.apply_toggles(
            copy.deepcopy(base), tmp_store._extract_flat_order(base.get("prompt_order", [])),
            {"memory_context_awareness": True},
        )
        self.assertTrue(any("memory_context_awareness" in w for w in warnings))

    def test_output_language_switch_keeps_english_contract(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        tmp_store = PresetStore(
            repo_root / "NovelForge_v2.2.4.json",
            repo_root / "novelforge_runtime" / "presets_catalog.json",
            self.user_dir,
        )
        for lang in ("lang_en", "lang_ru", "lang_uk", "lang_ja", "lang_ko", "lang_zh"):
            working = tmp_store.get_resolved_preset("builtin_default")
            tmp_store.apply_toggles(working, working["prompt_order"], {lang: True})
            preview = tmp_store.render_system_preview(working)
            self.assertIn(lang, preview["active_modules"])
            self.assertIn("[TRACKER_UPDATE]", preview["compiled_prompt"])
            self.assertIn("[EVENT]", preview["compiled_prompt"])

    def test_binding_and_sampling_resolution(self) -> None:
        from novelforge_runtime.presets import resolve_bound_preset_uid

        meta = {"preset_uid": "builtin_novel_literary",
                "preset_by_role": {"writer": "builtin_genre_mystery"}}
        self.assertEqual(resolve_bound_preset_uid(meta), "builtin_novel_literary")
        self.assertEqual(resolve_bound_preset_uid(meta, "writer"), "builtin_genre_mystery")
        self.assertEqual(resolve_bound_preset_uid(meta, "planner"), "builtin_novel_literary")
        self.assertIsNone(resolve_bound_preset_uid({}))
        self.assertIsNone(resolve_bound_preset_uid("not json"))
        self.assertEqual(
            resolve_bound_preset_uid(json.dumps(meta), "writer"), "builtin_genre_mystery")

        resolved = self.store.get_resolved_preset("builtin_default")
        override = PresetStore.preset_sampling_override(resolved)
        self.assertIn("temperature", override)
        self.assertNotIn("max_context", override)

if __name__ == "__main__":
    unittest.main()
