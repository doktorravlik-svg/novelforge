"""Single-call NovelForge orchestration over the modular Adapter and KoboldCPP."""
import json
import uuid

from .core_prompt import build_core_prompt


DEFAULT_PROFILE = {
    "temperature": 0.75,
    "top_p": 0.90,
    "top_k": 64,
    "min_p": 0.06,
    "max_tokens": 8192,
    "rep_pen": 1.1,
    "rep_pen_range": 2048,
    "dry_multiplier": 0.8,
    "dry_base": 1.75,
    "dry_allowed_length": 2,
    "dry_penalty_last_n": 4096,
    "reasoning_effort": "low",
}


class NovelForgeRuntime:
    def __init__(self, adapter, client, core_source, model, profile=None, context_budget=6000):
        self.adapter = adapter
        self.client = client
        self.core_source = core_source
        self.model = model
        self.profile = dict(DEFAULT_PROFILE if profile is None else profile)
        self.context_budget = int(context_budget)

    @staticmethod
    def _context_text(pack):
        blocks = pack.get("blocks", [])
        if not blocks:
            return ""
        compact = []
        for block in blocks:
            compact.append({
                "layer": block.get("_layer"),
                "type": block.get("rec_type"),
                "field": block.get("field_path"),
                "value": block.get("now_value"),
            })
        return "NovelForge context records (use as continuity facts; do not quote this wrapper):\n" + json.dumps(
            compact, ensure_ascii=False, separators=(",", ":"))

    def _build_context(self, branch_uid, mode, task, target_type, target_uid,
                       pov_char, participants, context_budget):
        if mode == "RP":
            return self.adapter.build_context(
                branch_uid, pov_char=pov_char, participants=participants,
                budget=context_budget)
        if target_type in ("scene", "chapter"):
            return self.adapter.build_writing_context(
                branch_uid, pov_char=pov_char, participants=participants,
                object_type=target_type, object_uid=target_uid,
                budget=context_budget, mode=mode.lower(), task=task)
        return self.adapter.build_context(
            branch_uid, pov_char=pov_char, participants=participants,
            budget=context_budget)

    def generate(self, branch_uid, prompt, mode="Universal", task="scene_generation",
                 target_type="freeform", target_uid=None, title="Untitled NovelForge Draft",
                 pov_char=None, participants=None, context_budget=None, stream=False,
                 on_update=None, request_uid=None, capture_fidelity=None):
        if mode not in ("Novel", "Co-writer", "Universal", "RP"):
            raise ValueError("mode must be Novel, Co-writer, Universal or RP")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("generation prompt must not be empty")
        if mode == "RP":
            target_type = "rp"
        elif target_type not in ("freeform", "scene", "chapter"):
            raise ValueError("target_type must be freeform, scene or chapter")
        if mode != "RP" and target_type in ("scene", "chapter") and not target_uid:
            raise ValueError("scene/chapter generation requires target_uid")

        if mode != "RP" and target_type == "freeform" and not target_uid:
            document = self.adapter.create_freeform_document(branch_uid, title=title)
            target_uid = document["document_uid"]

        expected_version = self.adapter.get_state_version(branch_uid)
        budget = int(context_budget or self.context_budget)
        context = self._build_context(
            branch_uid, mode, task, target_type, target_uid,
            pov_char, participants or [], budget)
        if context.get("fail_closed"):
            raise RuntimeError("Adapter failed closed while building context")
        core_prompt = build_core_prompt(self.core_source, mode=mode)
        context_text = self._context_text(context)
        messages = [{"role": "system", "content": core_prompt}]
        if context_text:
            messages.append({"role": "system", "content": context_text})
        messages.append({"role": "user", "content": prompt})

        request_uid = request_uid or ("nfreq-" + uuid.uuid4().hex)
        swipe_uid = request_uid + ":swipe:1"
        raw_response = self.client.chat(
            messages, model=self.model, profile=self.profile,
            stream=stream, on_update=on_update)
        if not raw_response or not raw_response.strip():
            raise RuntimeError("KoboldCPP returned an empty response")

        capture_fidelity = capture_fidelity or ("koboldcpp_sse" if stream else "koboldcpp_chat_completions")
        if mode == "RP":
            result = self.adapter.orchestrate_strict(
                branch_uid, request_uid, swipe_uid, expected_version, raw_response,
                source_revision=1, mode="RP", task="rp_turn", persist_state=True)
        else:
            result = self.adapter.create_candidate_from_raw(
                branch_uid, target_type, target_uid, raw_response, expected_version,
                mode=mode, task=task, source_message_uid=request_uid,
                source_swipe_uid=swipe_uid, source_revision=1,
                reason="standalone KoboldCPP generation",
                capture_fidelity=capture_fidelity,
                generation_metadata={"provider": "koboldcpp", "model": self.model,
                                     "profile": self.profile, "stream": bool(stream),
                                     "api_base": getattr(self.client, "base_url", None)})
        return {
            "request_uid": request_uid,
            "branch_uid": branch_uid,
            "target_type": target_type,
            "target_uid": target_uid,
            "mode": mode,
            "model": self.model,
            "expected_state_version": expected_version,
            "context": {"blocks": len(context.get("blocks", [])),
                        "estimated_tokens": context.get("est_tokens", 0),
                        "dropped": len(context.get("dropped", []))},
            "raw_response": raw_response,
            "result": result,
        }
