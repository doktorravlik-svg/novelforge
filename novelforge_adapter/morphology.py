"""Zero-dependency morphology helpers for narrative search.

Hybrid of Snowball-style RV + two-step affix stripping (ru/uk) and a small
English suffix stemmer, plus a script-aware tokenizer and an abbreviation-aware
sentence splitter. No external libraries, no dictionaries, clean license.

The stemmer is deliberately conservative (words < 4 chars, hyphenated and
apostrophe words are left intact; the stem is never shorter than 3 chars) to
avoid over-stemming that would merge unrelated roots.
"""
import re
import unicodedata

_SCRIPT_TOKEN_RE = re.compile(r"[^\W\d_]+(?:[-'\u2019][^\W\d_]+)*|\d+", re.UNICODE)
_ABBREV_RE = re.compile(
    r"\b(?:[а-яёa-z]|\u0433|\u0433\u0433|\u0442\.?\s?\u0434|\u0442\.?\s?\u043f|\u0434\u0440|\u043f\u0440|\u0441\u043c|"
    r"\u0441\u0442\u0440|\u0433\u043b|\u0440|\u043e\u0431\u043b|\u0432\u0443\u043b|"
    r"mr|mrs|ms|dr|prof|st|vs|etc)\.$",
    re.IGNORECASE,
)

_RU_UK_VOWELS = frozenset("\u0430\u0435\u0451\u0438\u043e\u0443\u044b\u044d\u044e\u044f\u0456\u0457\u0454")
_REFLEXIVE_RE = re.compile(r"(?:\u0441\u044f|\u0441\u044c)$")
_RU_UK_SUFFIX_RE = re.compile(
    r"(?:\u0430\u043c\u0438|\u044f\u043c\u0438|\u043e\u0433\u043e|\u0435\u0433\u043e|\u043e\u043c\u0443|\u0435\u043c\u0443|"
    r"\u044b\u043c\u0438|\u0438\u043c\u0438|\u043e\u044e|\u0435\u044e|\u0438\u0439|\u044b\u0439|\u043e\u0439|"
    r"\u0430\u044f|\u044f\u044f|\u043e\u0435|\u0435\u0435|\u044b\u0435|\u0438\u0435|"
    r"\u043e\u0432|\u0435\u0432|\u0435\u0439|\u043e\u043c|\u0435\u043c|\u0430\u043c|\u044f\u043c|\u0430\u0445|\u044f\u0445|"
    r"\u0430\u0442\u044c|\u044f\u0442\u044c|\u0438\u0442\u044c|\u0435\u0442\u044c|\u0443\u0442\u044c|\u0442\u0438|\u0442\u044c|"
    r"\u0430\u043b|\u044f\u043b|\u0438\u043b|\u0435\u043b|\u043b\u0430|\u043b\u043e|\u043b\u0438|"
    r"\u0443|\u044e|\u0430|\u044f|\u044b|\u0438|\u0435|\u043e|\u044c)$"
)
_EN_SUFFIX_RE = re.compile(r"(?:ings|ing|edly|ed|ies|es|ly|s)$")


def tokenize_narrative(text):
    """Script-aware tokenizer preserving internal hyphens and apostrophes."""
    if not text:
        return []
    return _SCRIPT_TOKEN_RE.findall(unicodedata.normalize("NFC", text))


def split_narrative_sentences(text):
    """Rule-based sentence splitter with ru/uk/en abbreviation protection."""
    if not text or not text.strip():
        return []
    parts = re.split(r"(?<=[.!?\u2026])\s+", text.strip())
    sentences = []
    for part in parts:
        if sentences and _ABBREV_RE.search(sentences[-1]):
            sentences[-1] = sentences[-1] + " " + part
        else:
            sentences.append(part)
    return sentences


def stem_narrative_token(token):
    """Hybrid RV + two-step affix stemmer for ru/uk/en without external deps."""
    word = unicodedata.normalize("NFC", token).lower()
    if len(word) < 4 or "-" in word or "'" in word or "\u2019" in word:
        return word

    if re.match(r"^[\u0430-\u044f\u0451\u0456\u0457\u0454\u0491]+$", word):
        first_vowel = next((i for i, ch in enumerate(word) if ch in _RU_UK_VOWELS), -1)
        if first_vowel == -1 or first_vowel + 1 >= len(word):
            return word
        rv = word[first_vowel + 1:]
        rv = _REFLEXIVE_RE.sub("", rv, count=1)
        rv = _RU_UK_SUFFIX_RE.sub("", rv, count=1)
        candidate = word[: first_vowel + 1] + rv
        return candidate if len(candidate) >= 3 else word

    if re.match(r"^[a-z]+$", word):
        if word.endswith("ies") and len(word) > 4:
            return word[:-3] + "y"
        candidate = _EN_SUFFIX_RE.sub("", word, count=1)
        if len(candidate) >= 4 and candidate[-1] == candidate[-2] and candidate[-1] not in "lsz":
            candidate = candidate[:-1]
        return candidate if len(candidate) >= 3 else word

    return word