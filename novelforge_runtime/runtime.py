"""Provider-neutral generation orchestration over the modular Adapter."""
import json
import uuid
import time
from contextlib import nullcontext

from .core_prompt import build_core_prompt


DEFAULT_PROFILE = {
    "temperature": 0.75, "top_p": 0.90, "top_k": 64, "min_p": 0.06,
    "max_tokens": 8192, "rep_pen": 1.1, "rep_pen_range": 2048,
    "dry_multiplier": 0.8, "dry_base": 1.75, "dry_allowed_length": 2,
    "dry_penalty_last_n": 4096, "reasoning_effort": "low",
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
        compact = [{"layer": block.get("_layer"), "type": block.get("rec_type"),
                    "field": block.get("field_path"), "value": block.get("now_value")}
                   for block in blocks]
        return "NovelForge context records (use as continuity facts; do not quote this wrapper):\n" + json.dumps(
            compact, ensure_ascii=False, separators=(",", ":"))

    def _build_context(self, branch_uid, mode, task, target_type, target_uid,
                       pov_char, participants, context_budget, selected_draft_uid=None,
                       include_notes=True, include_beats=False, scene_window=1, cancel_event=None):
        if mode == "RP":
            return self.adapter.build_context(branch_uid, pov_char=pov_char,
                participants=participants, budget=context_budget)
        if selected_draft_uid is not None and target_type not in ("freeform", "scene", "chapter"):
            raise ValueError("selected_draft_uid requires a manuscript target")
        if selected_draft_uid is not None and task != "revision":
            raise ValueError("selected_draft_uid requires task='revision'")
        if target_type in ("freeform", "scene", "chapter"):
            return self.adapter.build_writing_context(
                branch_uid, pov_char=pov_char, participants=participants,
                object_type=target_type, object_uid=target_uid, budget=context_budget,
                mode={"Novel": "novel", "Co-writer": "co_writer", "Universal": "universal"}[mode],
                task=task, selected_draft_uid=selected_draft_uid,
                include_notes=include_notes, include_beats=include_beats,
                scene_window=scene_window)
        return self.adapter.build_context(branch_uid, pov_char=pov_char,
            participants=participants, budget=context_budget)

    def cancel_generation(self, request_uid):
        """Cancel an active KoboldCPP request by its caller-supplied request UID."""
        cancel = getattr(self.client, "cancel", None)
        return bool(cancel and cancel(request_uid))

    def generate(self, branch_uid, prompt, mode="Universal", task="scene_generation",
                 target_type="freeform", target_uid=None, title="Untitled NovelForge Draft",
                 pov_char=None, participants=None, context_budget=None, stream=False,
                 on_update=None, request_uid=None, capture_fidelity=None,
                 selected_draft_uid=None, parent_draft_uid=None,
                 include_notes=True, include_beats=False, scene_window=1, cancel_event=None, agent_role=None, profile_override=None):
        if mode not in ("Novel", "Co-writer", "Universal", "RP"):
            raise ValueError("mode must be Novel, Co-writer, Universal or RP")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("generation prompt must not be empty")
        if participants is not None and not isinstance(participants, (list, tuple)):
            raise ValueError("participants must be a list of strings")
        if mode == "RP":
            target_type = "rp"
            if selected_draft_uid is not None or parent_draft_uid is not None:
                raise ValueError("RP cannot use manuscript draft revision parameters")
        elif target_type not in ("freeform", "scene", "chapter"):
            raise ValueError("target_type must be freeform, scene or chapter")
        if mode != "RP" and target_type in ("scene", "chapter") and not target_uid:
            raise ValueError("scene/chapter generation requires target_uid")
        if selected_draft_uid is not None and parent_draft_uid is not None and selected_draft_uid != parent_draft_uid:
            raise ValueError("selected_draft_uid and parent_draft_uid must match for a revision")

        request_uid = request_uid or ("nfreq-" + uuid.uuid4().hex)
        started_at = time.monotonic()
        diagnostics = getattr(self.client, "diagnostics", None)

        def diagnostic(event, **fields):
            if diagnostics is None:
                return
            fields.setdefault("request_uid", request_uid)
            fields.setdefault("model", self.model)
            fields.setdefault("provider", getattr(self.client, "provider_name", "custom"))
            fields.setdefault("profile", getattr(self, "profile_name", ""))
            fields.setdefault("elapsed_ms", int((time.monotonic() - started_at) * 1000))
            fields.setdefault("target_type", target_type)
            fields.setdefault("task", task)
            diagnostics.record(event, **fields)

        diagnostic("runtime_generation_started", stream=stream)

        if mode != "RP" and target_type == "freeform" and selected_draft_uid and not target_uid:
            raise ValueError("Freeform revision requires an existing manuscript target UID")
        if mode != "RP" and target_type == "freeform" and not target_uid:
            target_uid = self.adapter.create_freeform_document(branch_uid, title=title)["document_uid"]

        try:
            with getattr(getattr(self.adapter, "db", None), "lock", nullcontext()):
                expected_version = self.adapter.get_state_version(branch_uid)
                budget = int(context_budget or self.context_budget)
                context = self._build_context(branch_uid, mode, task, target_type, target_uid,
                    pov_char, participants or [], budget, selected_draft_uid,
                    include_notes, include_beats, scene_window, cancel_event)
            if context.get("fail_closed"):
                raise RuntimeError("Adapter failed closed while building context: %s" %
                                   context.get("reason", "unknown reason"))
        except Exception as exc:
            diagnostic("runtime_generation_failed", stage="context_build", error_type=type(exc).__name__)
            raise
        diagnostic("runtime_context_built", context_tokens=context.get("est_tokens", 0),
                   context_blocks=len(context.get("blocks", [])),
                   context_dropped=len(context.get("dropped", [])), stream=stream)
        system_parts = [build_core_prompt(self.core_source, mode=mode)]
        context_text = self._context_text(context)
        if context_text:
            system_parts.append(context_text)
        # A single leading system message keeps strict Jinja chat templates
        # (Gemma 3/4, Mistral, etc.) that expect at most one system block happy.
        messages = [
            {"role": "system", "content": "\n\n".join(system_parts)},
            {"role": "user", "content": prompt},
        ]

        swipe_uid = request_uid + ":swipe:1"
        chat_options = {"stream": stream, "on_update": on_update}
        if cancel_event is not None:
            chat_options["cancel_event"] = cancel_event
        if cancel_event is not None and cancel_event.is_set():
            diagnostic("runtime_generation_cancelled", stage="before_provider", cancelled=True)
            from .koboldcpp_client import GenerationCancelled
            raise GenerationCancelled("generation cancelled before provider request")
        chat_options["request_uid"] = request_uid
        effective_profile = dict(self.profile)
        if profile_override is not None:
            if not isinstance(profile_override, dict):
                raise ValueError("profile_override must be an object")
            allowed_profile_fields = set(effective_profile) | {"presence_penalty", "frequency_penalty", "stop", "seed"}
            unknown_profile_fields = set(profile_override) - allowed_profile_fields
            if unknown_profile_fields:
                raise ValueError("unsupported profile override fields: " + ", ".join(sorted(unknown_profile_fields)))
            effective_profile.update(profile_override)
        try:
            raw_response = self.client.chat(messages, model=self.model, profile=effective_profile, **chat_options)
        except Exception as exc:
            if type(exc).__name__ == "GenerationCancelled":
                diagnostic("runtime_generation_cancelled", stage="provider", cancelled=True,
                           error_type=type(exc).__name__)
            else:
                diagnostic("runtime_generation_failed", stage="provider", error_type=type(exc).__name__)
            raise
        if cancel_event is not None and cancel_event.is_set():
            diagnostic("runtime_generation_cancelled", stage="before_candidate_persist", cancelled=True)
            from .koboldcpp_client import GenerationCancelled
            raise GenerationCancelled("generation cancelled before Candidate persistence")
        if not raw_response or not raw_response.strip():
            diagnostic("runtime_generation_failed", stage="empty_provider_response", error_type="EmptyResponse")
            raise RuntimeError("%s returned an empty response" % getattr(self.client, "provider_name", "Model provider"))

        provider_name = getattr(self.client, "provider_name", "custom")
        capture_fidelity = capture_fidelity or (provider_name + ("_sse" if stream else "_chat_completions"))
        try:
            if mode == "RP":
                result = self.adapter.orchestrate_strict(branch_uid, request_uid, swipe_uid,
                    expected_version, raw_response, source_revision=1, mode="RP",
                    task="rp_turn", persist_state=True)
            else:
                result = self.adapter.create_candidate_from_raw(branch_uid, target_type, target_uid,
                    raw_response, expected_version, mode=mode, task=task,
                    source_message_uid=request_uid, source_swipe_uid=swipe_uid, source_revision=1,
                    parent_draft_uid=parent_draft_uid or selected_draft_uid,
                    reason="NovelForge Runtime generation", capture_fidelity=capture_fidelity,
                    generation_metadata={"provider":provider_name,"model":self.model,
                        "profile":effective_profile,"stream":bool(stream),
                        "api_base":getattr(self.client,"base_url",None),
                        "selected_draft_uid":selected_draft_uid, "agent_role":agent_role})
        except Exception as exc:
            diagnostic("runtime_generation_failed", stage="candidate_persistence", error_type=type(exc).__name__)
            raise
        diagnostic("runtime_candidate_persisted", result_kind="rp_turn" if mode == "RP" else "candidate",
                   stream=stream)
        return {"request_uid":request_uid,"branch_uid":branch_uid,
            "target_type":target_type,"target_uid":target_uid,"mode":mode,"model":self.model,
            "expected_state_version":expected_version,
            "context":{"blocks":len(context.get("blocks",[])),
                "estimated_tokens":context.get("est_tokens",0),
                "dropped":len(context.get("dropped",[])),
                "selected_draft_uid":selected_draft_uid},
            "raw_response":raw_response,"result":result,"provider":provider_name}
