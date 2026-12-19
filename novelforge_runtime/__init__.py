"""Provider-neutral standalone NovelForge Runtime."""
from .koboldcpp_client import (KoboldCPPClient, KoboldCPPError, OpenAICompatibleClient,
                               ProviderError, GenerationCancelled)
from .providers import (create_provider, load_provider_config,
                        load_role_provider_config, resolve_role_provider_id,
                        ProviderConfigError, GenerationInProgress)
from .core_prompt import build_core_prompt
from .runtime import NovelForgeRuntime
from .agent_roles import AgentRoleRunner, AgentRoleError, ROLE_DEFINITIONS

__all__ = ["KoboldCPPClient", "KoboldCPPError", "OpenAICompatibleClient",
           "ProviderError", "GenerationCancelled", "GenerationInProgress",
           "create_provider", "load_provider_config",
           "load_role_provider_config", "resolve_role_provider_id",
           "ProviderConfigError", "build_core_prompt", "NovelForgeRuntime",
           "AgentRoleRunner", "AgentRoleError", "ROLE_DEFINITIONS"]
