import tempfile
import unittest
from pathlib import Path

from novelforge_runtime.profiles import (
    BUILTIN_PROFILES, ProfileError, delete_profile, get_profile, load_profiles, save_profile,
)


class RuntimeProfileTests(unittest.TestCase):
    def test_builtin_profiles_are_available(self):
        with tempfile.TemporaryDirectory() as directory:
            profiles = load_profiles(Path(directory) / "profiles.json")
            self.assertTrue(set(BUILTIN_PROFILES).issubset(profiles))
            self.assertEqual(get_profile(Path(directory) / "profiles.json", "stable")["temperature"], 0.75)

    def test_custom_profile_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            profile = {"temperature": 0.82, "top_p": 0.91, "max_tokens": 4096}
            save_profile(path, "my-novel", profile)
            loaded = get_profile(path, "my-novel")
            self.assertEqual(loaded["temperature"], 0.82)
            self.assertEqual(loaded["top_p"], 0.91)
            self.assertEqual(loaded["max_tokens"], 4096)
            self.assertIn("min_p", loaded)
            delete_profile(path, "my-novel")
            self.assertNotIn("my-novel", load_profiles(path))

    def test_invalid_and_builtin_mutations_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            with self.assertRaises(ProfileError):
                save_profile(path, "too-hot", {"temperature": 9})
            with self.assertRaises(ProfileError):
                save_profile(path, "stable", {"temperature": 0.5})
            with self.assertRaises(ProfileError):
                delete_profile(path, "stable")

    def test_new_sampler_and_reasoning_fields_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            profile = {
                "reasoning_effort": "minimal", "ignore_eos": True,
                "xtc_threshold": 0.5, "xtc_probability": 0.3,
                "dynatemp_range": 1.0, "dynatemp_exponent": 2.0,
            }
            save_profile(path, "kobold", profile)
            loaded = get_profile(path, "kobold")
            self.assertEqual(loaded["reasoning_effort"], "minimal")
            self.assertTrue(loaded["ignore_eos"])
            self.assertEqual(loaded["xtc_threshold"], 0.5)
            with self.assertRaises(ProfileError):
                save_profile(path, "bad-effort", {"reasoning_effort": "turbo"})
            with self.assertRaises(ProfileError):
                save_profile(path, "bad-eos", {"ignore_eos": "yes"})


if __name__ == "__main__":
    unittest.main()
