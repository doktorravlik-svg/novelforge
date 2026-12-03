"""Shim: re-exports the real Adapter 0.1.5 implementation (novelforge_adapter0.1.4.py) under the versioned importable name.
The canonical implementation lives in novelforge_adapter0.1.4.py (dots are not importable)."""
import importlib.util as _ilu
import os as _os

_path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "novelforge_adapter0.1.4.py")
if not _os.path.exists(_path):
    raise ImportError("canonical adapter not found: %s" % _path)
_spec = _ilu.spec_from_file_location("_nf_adapter014_real", _path)
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

globals().update({k: v for k, v in vars(_mod).items() if not k.startswith("__")})

# Защита от загрузки старой реализации: версия должна соответствовать шиму.
if globals().get("SCHEMA_VERSION") != "0.1.5":
    raise ImportError("shim 0.1.4 loaded incompatible adapter SCHEMA_VERSION=%r"
                      % globals().get("SCHEMA_VERSION"))
# Adapter 0.1.5 release marker.
if globals().get("ADAPTER_RELEASE") != "0.1.5.0-rc1":
    raise ImportError("shim loaded unexpected adapter release %r" % globals().get("ADAPTER_RELEASE"))
