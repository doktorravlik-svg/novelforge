"""Named, validated sampling profiles for the standalone KoboldCPP runtime."""
import json
import os
import tempfile
from pathlib import Path

from .runtime import DEFAULT_PROFILE


BUILTIN_PROFILES = {
    "stable": dict(DEFAULT_PROFILE),
    "balanced": {**DEFAULT_PROFILE, "temperature": 0.95, "top_p": 0.92, "min_p": 0.04},
    "creative": {**DEFAULT_PROFILE, "temperature": 1.05, "top_p": 0.95, "min_p": 0.03},
    "precise": {**DEFAULT_PROFILE, "temperature": 0.65, "top_p": 0.88, "min_p": 0.08},
}
_ALLOWED = set(DEFAULT_PROFILE) | {
    "presence_penalty", "frequency_penalty", "stop", "seed", "ignore_eos",
    "xtc_threshold", "xtc_probability", "dynatemp_range", "dynatemp_exponent",
    "top_nsigma", "adaptive_target", "thinking_budget", "cache_prompt",
    "reasoning_trigger",
}
_RANGES = {
    "temperature": (0.0, 2.0), "top_p": (0.0, 1.0), "top_k": (0, 500),
    "min_p": (0.0, 1.0), "max_tokens": (64, 131072), "rep_pen": (0.8, 2.0),
    "rep_pen_range": (0, 32768), "dry_multiplier": (0.0, 5.0),
    "dry_base": (1.0, 4.0), "dry_allowed_length": (1, 20),
    "dry_penalty_last_n": (0, 32768), "presence_penalty": (-2.0, 2.0),
    "frequency_penalty": (-2.0, 2.0),
    "xtc_threshold": (0.0, 1.0), "xtc_probability": (0.0, 1.0),
    "dynatemp_range": (0.0, 2.0), "dynatemp_exponent": (0.1, 5.0),
    "top_nsigma": (0.0, 5.0), "adaptive_target": (0.0, 1.0),
    "thinking_budget": (0, 65536),
}


class ProfileError(ValueError):
    pass


def _validate(name, profile):
    if not isinstance(name, str) or not name.strip() or len(name) > 64:
        raise ProfileError("profile name must be 1-64 characters")
    if not isinstance(profile, dict) or not profile:
        raise ProfileError("profile must be a non-empty JSON object")
    unknown = set(profile) - _ALLOWED
    if unknown:
        raise ProfileError("unsupported profile fields: " + ", ".join(sorted(unknown)))
    for key, value in profile.items():
        if key in _RANGES:
            low, high = _RANGES[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise ProfileError("%s must be between %s and %s" % (key, low, high))
        elif key == "reasoning_effort":
            if value not in ("none", "minimal", "low", "medium", "high", "xhigh"):
                raise ProfileError("reasoning_effort must be none, minimal, low, medium, high or xhigh")
        elif key == "reasoning_trigger":
            if value not in ("api_effort", "template_kwargs", "slash_think", "tag_think", "budget"):
                raise ProfileError("reasoning_trigger must be api_effort, template_kwargs, slash_think, tag_think or budget")
        elif key == "cache_prompt":
            if not isinstance(value, bool):
                raise ProfileError("cache_prompt must be a boolean")
        elif key == "seed":
            if isinstance(value, bool) or not isinstance(value, int) or not (-1 <= value <= 2147483647):
                raise ProfileError("seed must be an integer between -1 and 2147483647")
        elif key == "ignore_eos":
            if not isinstance(value, bool):
                raise ProfileError("ignore_eos must be a boolean")
        elif key == "stop":
            if not (isinstance(value, str) or
                    (isinstance(value, list) and len(value) <= 16 and all(isinstance(x, str) for x in value))):
                raise ProfileError("stop must be a string or an array of up to 16 strings")
    return dict(profile)


def load_profiles(path):
    profiles = {name: dict(value) for name, value in BUILTIN_PROFILES.items()}
    file_path = Path(path).expanduser()
    if file_path.is_file():
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProfileError("cannot read profile file: %s" % exc) from exc
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("profiles"), dict):
            raise ProfileError("profile file must contain version=1 and a profiles object")
        for name, profile in data["profiles"].items():
            profiles[name] = {**DEFAULT_PROFILE, **_validate(name, profile)}
    return profiles


def get_profile(path, name="stable"):
    profiles = load_profiles(path)
    if name not in profiles:
        raise ProfileError("unknown runtime profile: %s" % name)
    return dict(profiles[name])


def save_profile(path, name, profile):
    if name in BUILTIN_PROFILES:
        raise ProfileError("built-in profiles are read-only; choose a custom name")
    validated = _validate(name, profile)
    file_path = Path(path).expanduser().resolve()
    file_path.parent.mkdir(parents=True, exist_ok=True)
    custom = {}
    if file_path.is_file():
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("profiles"), dict):
            raise ProfileError("existing profile file has an invalid format")
        custom = dict(data["profiles"])
    custom[name] = validated
    fd, temporary = tempfile.mkstemp(prefix=file_path.name + ".", suffix=".tmp", dir=str(file_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "profiles": custom}, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, file_path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    return {**DEFAULT_PROFILE, **validated}


def delete_profile(path, name):
    if name in BUILTIN_PROFILES:
        raise ProfileError("built-in profiles cannot be deleted")
    file_path = Path(path).expanduser().resolve()
    if not file_path.is_file():
        raise ProfileError("custom profile does not exist")
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProfileError("cannot read profile file: %s" % exc) from exc
    if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
        raise ProfileError("profile file must contain version=1 and a profiles object")
    profiles = data["profiles"]
    if name not in profiles:
        raise ProfileError("custom profile does not exist: %s" % name)
    del profiles[name]
    fd, temporary = tempfile.mkstemp(prefix=file_path.name + ".", suffix=".tmp", dir=str(file_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "profiles": profiles}, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, file_path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
