"""Core prompt assembly with prompt_order and explicit mode selection."""
import json


MODE_PROMPT_IDS = {
    "Universal": "mode_universal_hybrid",
    "Novel": "mode_novel_pure",
    "RP": "mode_roleplay_strict",
    "Co-writer": "mode_cowriter",
    "Director": "mode_director",
}


def build_core_prompt(core_source, mode=None):
    if isinstance(core_source, dict):
        core = core_source
    else:
        with open(core_source, "r", encoding="utf-8") as stream:
            core = json.load(stream)
    raw_prompts = core.get("prompts")
    if not isinstance(raw_prompts, list):
        raise ValueError("Core prompt JSON must contain a 'prompts' list")
    prompts = {}
    for item in raw_prompts:
        if not isinstance(item, dict) or not isinstance(item.get("identifier"), str):
            raise ValueError("each core prompt must be an object with an identifier")
        prompts[item["identifier"]] = item
    if mode is not None and mode not in MODE_PROMPT_IDS:
        raise ValueError("Unsupported NovelForge mode: %s" % mode)
    selected_id = MODE_PROMPT_IDS.get(mode) if mode else None
    order = core.get("prompt_order") or [
        {"identifier": item["identifier"], "enabled": item["enabled"]}
        for item in core["prompts"]
    ]
    output = []
    for entry in order:
        identifier = entry["identifier"]
        prompt = prompts.get(identifier)
        if prompt is None:
            raise ValueError("Core prompt_order references missing module: %s" % identifier)
        if identifier.startswith("mode_"):
            if selected_id == identifier or (selected_id is None and entry.get("enabled", prompt["enabled"]) and prompt["enabled"]):
                output.append(prompt["content"])
        elif entry.get("enabled", prompt["enabled"]) and prompt["enabled"]:
            output.append(prompt["content"])
    if selected_id and not any(item["identifier"] == selected_id for item in order):
        raise ValueError("Selected Core mode is missing from prompt_order: %s" % selected_id)
    return "\n\n".join(output)
