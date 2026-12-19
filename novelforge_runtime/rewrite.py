"""Local inline rewrite (Phase 7 slice 4, п. 331 + 335 «AI Dial»).

The web UI sends a selected fragment (or the caret paragraph) plus an
explicit intervention level to ``/api/rewrite``; this helper calls the
active provider once and returns the replacement text as a background job
result. It NEVER writes to the database and NEVER touches the accepted
manuscript: the client splices the replacement into its buffer and saves
the result as a new child Candidate through ``/api/drafts/manual``.

The dial level is an explicit part of the system instruction only
(``prompt_lang`` stays English); the prose itself stays in the manuscript's
language. Structural/output-contract tags are never translated.
"""
import re

MAX_REWRITE_FRAGMENT_CHARS = 20000
MAX_REWRITE_INSTRUCTION_CHARS = 2000
MAX_REWRITE_REPLACEMENT_CHARS = 50000
REWRITE_DIALS = ("proofread", "polish", "coauthor", "expand", "describe")

REWRITE_INSTRUCTION = (
    "You rewrite one fragment of a manuscript passage at the explicit level "
    "the author picked. Return ONLY the replacement fragment (no markdown "
    "fences, no commentary, no explanation, no JSON). Keep the author's "
    "language and voice; preserve meaning, facts and narrative function "
    "unless the level says otherwise. Never translate structural tags, "
    "JSON keys or tracker fields."
)

_DIAL_DIRECTIVES = {
    "proofread": (
        "Level: proofread. Fix spelling, punctuation and obvious grammar "
        "only; keep wording, rhythm and length essentially unchanged."),
    "polish": (
        "Level: light polish. Improve clarity and flow with minimal wording "
        "changes; keep the voice and structure."),
    "coauthor": (
        "Level: co-author. Rephrase freely for better prose while "
        "preserving meaning, facts and narrative function; comparable length."),
    "expand": (
        "Level: expand. Develop the fragment with richer detail and texture "
        "in the same voice; preserve meaning and narrative function."),
    "describe": (
        "Level: describe. Make the fragment more sensory and vivid: sight, "
        "sound, smell, texture and mood; keep meaning, facts and narrative "
        "function; comparable or slightly longer length."),
}


def validate_rewrite_request(fragment, instruction, dial):
    """Normalize and bound the rewrite inputs; ValueError before any call."""
    if not isinstance(fragment, str) or not fragment.strip():
        raise ValueError("fragment is required")
    if len(fragment) > MAX_REWRITE_FRAGMENT_CHARS:
        raise ValueError("fragment exceeds the rewrite size limit")
    if instruction is None:
        instruction = ""
    if not isinstance(instruction, str) or len(instruction) > MAX_REWRITE_INSTRUCTION_CHARS:
        raise ValueError("instruction must be text of at most 2000 characters")
    if dial is None:
        dial = "polish"
    if not isinstance(dial, str) or dial not in REWRITE_DIALS:
        raise ValueError("dial must be one of: " + ", ".join(REWRITE_DIALS))
    return fragment, instruction.strip(), dial


def _clean_replacement(raw):
    """Strip fence wrappers the model may add despite the instruction."""
    if not isinstance(raw, str):
        return ""
    text = raw.strip()
    fenced = re.match(r"^```[a-zA-Z0-9_-]*\s*\n(.*)\n```$", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    return text[:MAX_REWRITE_REPLACEMENT_CHARS]


def run_inline_rewrite(runtime, fragment, instruction="", dial="polish",
                       cancel_event=None):
    """One provider call -> replacement fragment. Writes nothing."""
    fragment, instruction, dial = validate_rewrite_request(
        fragment, instruction, dial)
    system = REWRITE_INSTRUCTION + "\n" + _DIAL_DIRECTIVES[dial]
    if instruction:
        system += "\nAuthor instruction: " + instruction
    user = "<fragment>\n%s\n</fragment>" % fragment
    if cancel_event is not None and cancel_event.is_set():
        raise ValueError("rewrite cancelled before provider request")
    profile = dict(getattr(runtime, "profile", {}) or {})
    raw = runtime.client.chat(
        [{"role": "system", "content": system},
         {"role": "user", "content": user}],
        model=runtime.model, profile=profile, stream=False,
        cancel_event=cancel_event)
    if cancel_event is not None and cancel_event.is_set():
        raise ValueError("rewrite cancelled")
    replacement = _clean_replacement(raw)
    if not replacement.strip():
        raise ValueError("provider returned an empty rewrite")
    return {"replacement": replacement, "dial": dial}
