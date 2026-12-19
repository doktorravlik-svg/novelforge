"""Provider configuration and factory for NovelForge Runtime.

API keys are resolved from environment variables, never stored in provider JSON.
The portable transport supports OpenAI-compatible Chat Completions endpoints.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from .koboldcpp_client import KoboldCPPClient, OpenAICompatibleClient, ProviderError


class ProviderConfigError(ValueError):
    pass


class GenerationInProgress(Exception):
    """Raised when a state-changing operation conflicts with an active generation."""
    pass


_SYSTEM_PROMPT_LANGS = ("en", "zh")
_CATALOG_TEXT_MAX = 256
_MODEL_ID_MAX = 256
_MODEL_LIST_MAX = 500


def _validate_system_prompt_lang(value, provider_id):
    if value is None or value == "":
        return "en"
    if not isinstance(value, str) or value not in _SYSTEM_PROMPT_LANGS:
        raise ProviderConfigError(
            "provider %s system_prompt_lang must be one of: %s" % (provider_id, ", ".join(_SYSTEM_PROMPT_LANGS)))
    return value


def resolve_role_provider_id(data, role_id, active_id):
    """Resolve role_routing[role_id] to a provider id with active fallback.

    Unknown roles or ids are ignored (fallback); malformed structure raises.
    """
    routing = data.get("role_routing") if isinstance(data, dict) else None
    if routing is None:
        return active_id
    if not isinstance(routing, dict):
        raise ProviderConfigError("role_routing must be an object mapping role_id to provider id")
    for key, value in routing.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ProviderConfigError("role_routing keys and values must be strings")
    routed = routing.get(role_id)
    providers = data.get("providers") if isinstance(data, dict) else None
    if routed and isinstance(providers, dict) and routed in providers:
        return routed
    if routed and routed == "koboldcpp" and not providers:
        return routed
    return active_id


def load_provider_config(path=None, selected=None, environ=None):
    environ = os.environ if environ is None else environ
    path = Path(path or environ.get("NOVELFORGE_PROVIDERS_PATH", "data/providers.json")).expanduser()
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProviderConfigError("cannot read provider configuration: %s" % exc) from exc
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("providers"), dict):
            raise ProviderConfigError("provider config must contain version=1 and a providers object")
    provider_id = selected or environ.get("NOVELFORGE_PROVIDER") or data.get("active") or "koboldcpp"
    if provider_id in data.get("providers", {}):
        cfg = dict(data["providers"][provider_id])
    elif provider_id == "koboldcpp":
        cfg = {"type":"koboldcpp","base_url":environ.get("KOBOLDCPP_API","http://127.0.0.1:5001/v1"),
            "model":environ.get("KOBOLDCPP_MODEL","koboldcpp/Gemma4-26B-A4B-Uncensored-HauhauCS-Balanced-IQ4_XS"),
            "connect_timeout":environ.get("KOBOLDCPP_CONNECT_TIMEOUT","10"),
            "read_timeout":environ.get("KOBOLDCPP_READ_TIMEOUT","180")}
    else:
        raise ProviderConfigError("unknown provider id: %s" % provider_id)
    kind=cfg.get("type","openai_compatible")
    if kind not in ("koboldcpp","openai_compatible"):
        raise ProviderConfigError("unsupported provider type: %s" % kind)
    base_url, model=cfg.get("base_url"), cfg.get("model")
    if not isinstance(base_url,str) or not base_url.startswith(("http://","https://")):
        raise ProviderConfigError("provider %s requires an HTTP(S) base_url" % provider_id)
    if not isinstance(model,str) or not model.strip():
        raise ProviderConfigError("provider %s requires a model" % provider_id)
    key_env=cfg.get("api_key_env","")
    if key_env and not isinstance(key_env,str):
        raise ProviderConfigError("api_key_env must name an environment variable")
    headers=cfg.get("headers",{})
    if not isinstance(headers,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in headers.items()):
        raise ProviderConfigError("provider headers must be a string-to-string object")
    def _to_float(value, label):
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise ProviderConfigError("provider %s %s must be a number" % (provider_id, label)) from exc
    return {"id":provider_id,"type":kind,"base_url":base_url.rstrip("/"),"model":model,
        "api_key":environ.get(key_env,"") if key_env else environ.get("NOVELFORGE_API_KEY",""),
        "connect_timeout":_to_float(cfg.get("connect_timeout",environ.get("NOVELFORGE_CONNECT_TIMEOUT","10")),"connect_timeout"),
        "read_timeout":_to_float(cfg.get("read_timeout",environ.get("NOVELFORGE_READ_TIMEOUT","180")),"read_timeout"),
        "timeout":_to_float(cfg.get("timeout",environ.get("NOVELFORGE_REQUEST_TIMEOUT","600")),"timeout"),
        "native_parameters":bool(cfg.get("native_parameters",False)),"headers":headers,
        "system_prompt_lang":_validate_system_prompt_lang(cfg.get("system_prompt_lang"), provider_id),
        "chat_path":cfg.get("chat_path","/chat/completions"),"models_path":cfg.get("models_path","/models"),
        "reasoning":bool(cfg.get("reasoning",False))}


def _catalog_text(value, limit=_CATALOG_TEXT_MAX):
    return str(value)[:limit] if isinstance(value, str) else ""


def _catalog_base_url(value):
    """Origin-only view of a provider base_url for the web catalog.

    Keeps scheme+host(+port) for display; drops credentials, path, query
    and fragment, so nothing secret-bearing can ride along.
    """
    if not isinstance(value, str) or not value.startswith(("http://", "https://")):
        return ""
    parts = urlsplit(value)
    if not parts.hostname:
        return ""
    host = parts.hostname
    if ":" in host and not host.startswith("["):
        host = "[%s]" % host  # IPv6 literal
    netloc = host + (":%d" % parts.port if parts.port else "")
    return _catalog_text("%s://%s" % (parts.scheme, netloc))


def _is_local_url(value):
    """True if base_url points to localhost/127.0.0.1 or a private LAN address."""
    if not isinstance(value, str) or not value.startswith(("http://", "https://")):
        return False
    parts = urlsplit(value)
    host = parts.hostname or ""
    if host in ("127.0.0.1", "localhost", "::1"):
        return True
    # Private IPv4 ranges: 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16
    if host.startswith("10."):
        return True
    if host.startswith("192.168."):
        return True
    if host.startswith("172."):
        try:
            octets = host.split(".")
            second = int(octets[1]) if len(octets) > 1 else -1
            if 16 <= second <= 31:
                return True
        except (ValueError, IndexError):
            pass
    return False


def _catalog_limit(value):
    """Sanitize optional limit metadata; only positive ints survive."""
    if not isinstance(value, dict):
        return None
    out = {}
    for key in ("context_tokens", "max_output_tokens"):
        item = value.get(key)
        if isinstance(item, int) and not isinstance(item, bool) and item > 0:
            out[key] = item
    return out or None


def _catalog_entry(provider_id, cfg, configured, active_id):
    limit = _catalog_limit(cfg.get("limit") if isinstance(cfg, dict) else None)
    reasoning = cfg.get("reasoning") if isinstance(cfg, dict) else None
    entry = {
        "id": provider_id,
        "type": _catalog_text(cfg.get("type", "openai_compatible")) if isinstance(cfg, dict) else "",
        "base_url": _catalog_base_url(cfg.get("base_url")) if isinstance(cfg, dict) else "",
        "model": _catalog_text(cfg.get("model")) if isinstance(cfg, dict) else "",
        "configured": bool(configured),
        "active": provider_id == active_id,
        "api_key_env_set": bool(cfg.get("api_key_env")) if isinstance(cfg, dict) else False,
        "native_parameters": bool(cfg.get("native_parameters", False)) if isinstance(cfg, dict) else False,
    }
    if limit:
        entry["limit"] = limit
    if isinstance(reasoning, bool):
        entry["reasoning"] = reasoning
    return entry


def _active_provider_id(data, environ):
    """Mirror load_provider_config's fallback chain (selected/env/active)."""
    if isinstance(data, dict):
        active = data.get("active")
        if isinstance(active, str) and active:
            return active
        if active:
            raise ProviderConfigError("provider config active must be a provider id")
    selected = environ.get("NOVELFORGE_PROVIDER")
    if isinstance(selected, str) and selected:
        return selected
    return "koboldcpp"


def _provider_file_candidates(path, environ):
    package_dir = Path(__file__).resolve().parent
    out = []
    explicit = path or environ.get("NOVELFORGE_PROVIDERS_PATH")
    if explicit:
        out.append(Path(explicit).expanduser())
    out.append(Path("data/providers.json"))
    out.append(Path("data/providers.example.json"))
    out.append(package_dir.parent / "data" / "providers.example.json")
    return out


def _resolve_providers_path(path, environ):
    """Resolve the path to write the providers config.
    
    Priority: explicit path > NOVELFORGE_PROVIDERS_PATH > data/providers.json
    """
    explicit = path or environ.get("NOVELFORGE_PROVIDERS_PATH")
    if explicit:
        return Path(explicit).expanduser()
    return Path("data/providers.json")


def _load_raw_provider_data(path, environ):
    """Load raw provider data from file (for saving)."""
    candidates = _provider_file_candidates(path, environ)
    for candidate in candidates:
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ProviderConfigError("cannot read provider configuration: %s" % exc) from exc
    return {"version": 1, "providers": {}}


def save_provider_config(data, path=None, environ=None):
    """Save the full provider configuration to data/providers.json.
    
    Validates structure before writing. Never writes secrets (api_key, Authorization).
    """
    environ = os.environ if environ is None else environ
    write_path = _resolve_providers_path(path, environ)
    write_path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, dict):
        raise ProviderConfigError("provider config must be a JSON object")
    if data.get("version") != 1:
        raise ProviderConfigError("provider config version must be 1")
    if not isinstance(data.get("providers"), dict):
        raise ProviderConfigError("providers must be an object")
    for provider_id, cfg in data["providers"].items():
        if not isinstance(provider_id, str) or not provider_id:
            raise ProviderConfigError("provider id must be a non-empty string")
        if not isinstance(cfg, dict):
            raise ProviderConfigError("provider config must be an object")
        if cfg.get("type") not in ("koboldcpp", "openai_compatible"):
            raise ProviderConfigError("unsupported provider type: %s" % cfg.get("type"))
    write_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_active_provider(active_id, path=None, environ=None):
    """Update only the active provider id in the config file."""
    environ = os.environ if environ is None else environ
    data = _load_raw_provider_data(path, environ)
    data["active"] = active_id
    save_provider_config(data, path, environ)


def save_provider_model(provider_id, model, path=None, environ=None):
    """Update the model for a specific provider in the config file."""
    if not isinstance(provider_id, str) or not provider_id.strip():
        raise ProviderConfigError("provider_id is required")
    if not isinstance(model, str) or not model.strip():
        raise ProviderConfigError("model is required")
    provider_id = provider_id.strip()
    model = model.strip()
    environ = os.environ if environ is None else environ
    data = _load_raw_provider_data(path, environ)
    if provider_id not in data.get("providers", {}):
        raise ProviderConfigError("unknown provider id: %s" % provider_id)
    data["providers"][provider_id]["model"] = model
    save_provider_config(data, path, environ)


def save_provider_entry(provider_id, entry, path=None, environ=None):
    """Update or add a provider entry in the config file.
    
    entry must contain: type, base_url, model
    Optional: api_key_env, headers, native_parameters, system_prompt_lang, limit, reasoning, chat_path, models_path
    """
    if not isinstance(provider_id, str) or not provider_id.strip():
        raise ProviderConfigError("provider_id is required")
    provider_id = provider_id.strip()
    if not isinstance(entry, dict):
        raise ProviderConfigError("provider entry must be an object")
    required = ("type", "base_url", "model")
    for field in required:
        if field not in entry:
            raise ProviderConfigError("provider entry missing required field: %s" % field)
    if entry["type"] not in ("koboldcpp", "openai_compatible"):
        raise ProviderConfigError("unsupported provider type: %s" % entry["type"])
    if not isinstance(entry["base_url"], str) or not entry["base_url"].startswith(("http://", "https://")):
        raise ProviderConfigError("base_url must be a valid HTTP(S) URL")
    if not isinstance(entry["model"], str) or not entry["model"].strip():
        raise ProviderConfigError("model must be a non-empty string")
    if "reasoning" in entry and not isinstance(entry["reasoning"], bool):
        raise ProviderConfigError("reasoning must be a boolean")
    environ = os.environ if environ is None else environ
    data = _load_raw_provider_data(path, environ)
    data["providers"][provider_id] = entry
    save_provider_config(data, path, environ)


def delete_provider_entry(provider_id, path=None, environ=None):
    """Remove a provider entry from the config file (cannot delete active)."""
    if not isinstance(provider_id, str) or not provider_id.strip():
        raise ProviderConfigError("provider_id is required")
    provider_id = provider_id.strip()
    environ = os.environ if environ is None else environ
    data = _load_raw_provider_data(path, environ)
    active_id = _active_provider_id(data, environ)
    if provider_id == active_id:
        raise ProviderConfigError("cannot delete active provider")
    if provider_id not in data.get("providers", {}):
        raise ProviderConfigError("unknown provider id: %s" % provider_id)
    del data["providers"][provider_id]
    save_provider_config(data, path, environ)


def load_provider_catalog(path=None, environ=None):
    """Read the provider file WITHOUT resolving any secret.

    Returns ``(entries, active_id, source_name, file_present)`` where the
    entries are display-safe projections only — never ``api_key`` values,
    ``Authorization`` headers, tokens or credentials from any field. Reads
    ``data/providers.json`` first, then the shipped templates
    (``data/providers.example.json``, then a copy beside this module);
    when no file exists at all, the builtin koboldcpp entry mirrors the
    ``load_provider_config`` environment defaults. Unknown/non-string
    provider ids and malformed entries are skipped, not raised; an
    unreadable file is a ProviderConfigError (fail-closed).
    """
    environ = os.environ if environ is None else environ
    explicit = path or environ.get("NOVELFORGE_PROVIDERS_PATH")
    chosen = None
    if explicit:
        # An explicit path is authoritative: a missing file there means
        # the builtin entry, never a silent fall-through to templates.
        candidate = Path(explicit).expanduser()
        if candidate.is_file():
            chosen = candidate
    else:
        for candidate in _provider_file_candidates(path, environ):
            if candidate.is_file():
                chosen = candidate
                break
    data = {}
    file_present = chosen is not None
    if file_present:
        try:
            data = json.loads(chosen.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProviderConfigError("cannot read provider configuration: %s" % exc) from exc
        if not isinstance(data, dict):
            raise ProviderConfigError("provider config must be a JSON object")
    raw_providers = data.get("providers") if isinstance(data, dict) else None
    if not isinstance(raw_providers, dict):
        raw_providers = {}
    active_id = _active_provider_id(data, environ)
    entries = {}
    for provider_id, cfg in raw_providers.items():
        if not isinstance(provider_id, str) or not provider_id:
            continue
        entries[provider_id] = _catalog_entry(
            provider_id, cfg if isinstance(cfg, dict) else {}, True, active_id)
    if active_id not in entries:
        # The active provider may come only from the environment (the
        # builtin koboldcpp fallback); show it so the catalog always names
        # the endpoint generation is actually using.
        if active_id == "koboldcpp":
            builtin = {"type": "koboldcpp",
                       "base_url": environ.get("KOBOLDCPP_API", "http://127.0.0.1:5001/v1"),
                       "model": environ.get(
                           "KOBOLDCPP_MODEL",
                           "koboldcpp/Gemma4-26B-A4B-Uncensored-HauhauCS-Balanced-IQ4_XS"),
                       "native_parameters": True}
        else:
            builtin = {"type": "openai_compatible", "base_url": "", "model": ""}
        entries[active_id] = _catalog_entry(active_id, builtin, False, active_id)
    source_name = chosen.name if chosen is not None else "builtin"
    return [entries[key] for key in sorted(entries)], active_id, source_name, file_present


def fetch_provider_models(provider_id, path=None, environ=None, diagnostics=None):
    """Fetch the OpenAI-style model list for one configured provider.

    Resolves the full config server-side (secrets never leave this
    process), asks the provider's ``models_path``, and returns display
    ids only — capped and deduplicated. Unknown ids fail closed with
    ProviderConfigError; unreachable endpoints raise ProviderError.
    """
    if not isinstance(provider_id, str) or not provider_id.strip():
        raise ProviderConfigError("provider_id is required")
    provider_id = provider_id.strip()
    environ = os.environ if environ is None else environ
    explicit = path or environ.get("NOVELFORGE_PROVIDERS_PATH")
    cfg_path = None
    if explicit:
        candidate = Path(explicit).expanduser()
        cfg_path = candidate if candidate.is_file() else None
    else:
        for candidate in _provider_file_candidates(path, environ):
            if candidate.is_file():
                cfg_path = candidate
                break
    cfg = load_provider_config(cfg_path, selected=provider_id, environ=environ)
    client = create_provider(cfg, diagnostics=diagnostics)
    health = client.health()
    if not isinstance(health, dict) or not health.get("ok"):
        error = health.get("error") if isinstance(health, dict) else None
        raise ProviderError("provider %s models endpoint is unavailable%s" % (
            provider_id, (": " + str(error)) if error else ""))
    models = []
    seen = set()
    for item in health.get("models") or []:
        model_id = item.get("id") if isinstance(item, dict) else None
        if not isinstance(model_id, str):
            continue
        model_id = model_id.strip()[:_MODEL_ID_MAX]
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        models.append(model_id)
        if len(models) >= _MODEL_LIST_MAX:
            break
    return {
        "provider_id": provider_id,
        "configured_model": cfg["model"],
        "models_path": cfg.get("models_path", "/models"),
        "models": models,
        "truncated": len(models) >= _MODEL_LIST_MAX,
    }


def load_role_provider_config(path=None, role_id=None, selected=None, environ=None):
    """Load provider config resolved through optional role_routing.

    Delegates to load_provider_config with the routed provider id; roles
    without routing (or routing to unknown ids) fall back to the active
    provider, mirroring load_provider_config's own fallback chain.
    Structure of role_routing itself is validated by that call path too.
    """
    environ = os.environ if environ is None else environ
    cfg_path = Path(path or environ.get("NOVELFORGE_PROVIDERS_PATH", "data/providers.json")).expanduser()
    routed_id = None
    if role_id and cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProviderConfigError("cannot read provider configuration: %s" % exc) from exc
        if isinstance(data, dict) and data.get("version") == 1 and isinstance(data.get("providers"), dict):
            active_id = selected or environ.get("NOVELFORGE_PROVIDER") or data.get("active") or "koboldcpp"
            routed_id = resolve_role_provider_id(data, role_id, active_id)
    return load_provider_config(path, routed_id, environ)


def create_provider(config, diagnostics=None):
    common={"timeout":config["timeout"],"connect_timeout":config["connect_timeout"],
        "read_timeout":config["read_timeout"],"diagnostics":diagnostics}
    if config["type"]=="koboldcpp":
        return KoboldCPPClient(config["base_url"],**common)
    return OpenAICompatibleClient(config["base_url"],provider_name=config["id"],
        api_key=config["api_key"],extra_headers=config["headers"],
        native_parameters=config["native_parameters"],chat_path=config["chat_path"],
        models_path=config["models_path"],**common)


def create_direct_provider(base_url, model, api_key_env=None, diagnostics=None,
    provider_name="direct"):
    """Create an OpenAI-compatible client for a direct connection without
    writing to data/providers.json.

    Used for ad-hoc connections to arbitrary OpenAI-compatible endpoints
    (e.g. a self-hosted llama.cpp/vLLM server) that the author wants to
    try without persisting a provider entry. Secrets come only from the
    named environment variable (never stored in JSON or sent to the
    browser).

    Returns ``(client, model)`` where ``client`` is an
    ``OpenAICompatibleClient`` and ``model`` is the validated model id.
    Raises ``ProviderConfigError`` on invalid input.
    """
    if not isinstance(base_url, str) or not base_url.startswith(("http://", "https://")):
        raise ProviderConfigError("base_url must be a valid HTTP(S) URL")
    if not isinstance(model, str) or not model.strip():
        raise ProviderConfigError("model is required")
    base_url = base_url.rstrip("/")
    model = model.strip()
    api_key = ""
    if api_key_env:
        if not isinstance(api_key_env, str) or not api_key_env.strip():
            raise ProviderConfigError("api_key_env must name an environment variable")
        api_key_env = api_key_env.strip()
        import os as _os
        api_key = _os.environ.get(api_key_env, "")
    common={"timeout":600,"connect_timeout":10,"read_timeout":180,"diagnostics":diagnostics}
    client = OpenAICompatibleClient(base_url, provider_name=provider_name,
        api_key=api_key, native_parameters=False, direct_mode=True,
        chat_path="/chat/completions",
        models_path="/models", **common)
    return client, model
