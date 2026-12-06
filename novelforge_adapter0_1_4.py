"""Compatibility shim: re-exports the current Adapter (novelforge_adapter) under the historical 0.1.4 import name.

All historical shims share the single `novelforge_adapter` package singleton, so
`Adapter` / `StorageError` / `VersionConflict` are the *same* class objects
regardless of which versioned name is imported (`isinstance` / `except` keep
working across the whole process).
"""
from novelforge_adapter import *  # noqa: F401,F403
from novelforge_adapter import SCHEMA_VERSION, ADAPTER_RELEASE

if SCHEMA_VERSION not in ("0.1.6","0.1.7","0.1.8","0.1.9","0.1.10","0.1.11","0.1.12","0.1.13","0.1.14","0.1.15"):
    raise ImportError("0_1_4 shim loaded incompatible adapter SCHEMA_VERSION=%r" % SCHEMA_VERSION)
if ADAPTER_RELEASE not in ("0.1.6.0-rc1","0.1.7.0-rc1","0.1.8.0-rc1","0.1.9.0-rc1","0.1.10.0-rc1","0.1.11.0-rc1","0.1.12.0-rc1","0.1.13.0-rc1","0.1.14.0-rc1","0.1.15.0-rc1","0.1.16.0-rc1"):
    raise ImportError("0_1_4 shim loaded unexpected adapter release %r" % ADAPTER_RELEASE)