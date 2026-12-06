"""Compatibility shim: imports Adapter 0.1.9 under its versioned import name."""
import importlib.util as _ilu
import os as _os
_path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "novelforge_adapter0.1.4.py")
if not _os.path.exists(_path):
    raise ImportError("canonical adapter not found: %s" % _path)
_spec = _ilu.spec_from_file_location("_nf_adapter019_real", _path)
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
globals().update({k: v for k, v in vars(_mod).items() if not k.startswith("__")})
if globals().get("SCHEMA_VERSION") not in ("0.1.9", "0.1.10", "0.1.11", "0.1.12", "0.1.13", "0.1.14", "0.1.15"):
    raise ImportError("0.1.9 shim loaded incompatible schema %r" % globals().get("SCHEMA_VERSION"))
if globals().get("ADAPTER_RELEASE") not in ("0.1.9.0-rc1", "0.1.10.0-rc1", "0.1.11.0-rc1", "0.1.12.0-rc1", "0.1.13.0-rc1", "0.1.14.0-rc1", "0.1.15.0-rc1", "0.1.16.0-rc1"):
    raise ImportError("0.1.9 shim loaded unexpected release %r" % globals().get("ADAPTER_RELEASE"))
