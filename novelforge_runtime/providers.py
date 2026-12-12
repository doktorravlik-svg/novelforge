"""Provider configuration and factory for NovelForge Runtime.

API keys are resolved from environment variables, never stored in provider JSON.
The portable transport supports OpenAI-compatible Chat Completions endpoints.
"""
import json
import os
from pathlib import Path
from .koboldcpp_client import KoboldCPPClient, OpenAICompatibleClient


class ProviderConfigError(ValueError):
    pass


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
        "chat_path":cfg.get("chat_path","/chat/completions"),"models_path":cfg.get("models_path","/models")}


def create_provider(config, diagnostics=None):
    common={"timeout":config["timeout"],"connect_timeout":config["connect_timeout"],
        "read_timeout":config["read_timeout"],"diagnostics":diagnostics}
    if config["type"]=="koboldcpp":
        return KoboldCPPClient(config["base_url"],**common)
    return OpenAICompatibleClient(config["base_url"],provider_name=config["id"],
        api_key=config["api_key"],extra_headers=config["headers"],
        native_parameters=config["native_parameters"],chat_path=config["chat_path"],
        models_path=config["models_path"],**common)
