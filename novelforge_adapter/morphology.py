"""Zero-dependency multilingual morphology for narrative search.

Implements the staged plan (Unicode NFC + casefold, orthographic variants,
script-aware segmentation, extended affix stemming, suppletive groups,
capitalization guard, stop-words + NEAR) with no external libraries, no
dictionaries and a clean license. Query-time only: the FTS index keeps raw text.
"""
import re
import unicodedata

# ---------- Stage 1: normalization ----------
_SOFT_HYPHEN_RE = re.compile("\u00ad")
_HYPHEN_BREAK_RE = re.compile(r"([\w\u0400-\u04ff])-\s*\n\s*([\w\u0400-\u04ff])")
_INVISIBLE_RE = re.compile("[\u200b\ufeff]")

_APOSTROPHES = "'\u2019\u02bc"


def heal_text(text):
    """Remove soft hyphens / zero-width spaces and rejoin hyphenated line breaks."""
    if not text:
        return ""
    text = _SOFT_HYPHEN_RE.sub("", text)
    text = _HYPHEN_BREAK_RE.sub(r"\1\2", text)
    text = _INVISIBLE_RE.sub("", text)
    return unicodedata.normalize("NFC", text)


def fold_case(text):
    """Unicode casefold (ß->ss, ς->σ, İ->i+dot) with a final NFC recomposition."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())


def fold_diacritics(text):
    """Tier-0 comparison key: NFC + casefold + strip diacritic marks (Mn).

    Comparison-only fallback for fuzzy duplicate detection (e.g. ``café`` vs
    ``cafe``): never used for indexing or display, so ``ё``/``е`` style
    orthography already handled by variants is unaffected. Transliteration
    across scripts/languages is deliberately NOT folded here — distinct
    scripts stay distinct keys; cross-language equivalence requires an
    author-approved alias, never an automatic match.
    """
    decomposed = unicodedata.normalize("NFD", fold_case(text or ""))
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", stripped).strip()


# ---------- Stage 2: script-aware tokenization ----------
_SCRIPT_TOKEN_RE = re.compile(
    r"[^\W\d_]+(?:[-'\u2019\u02bc][^\W\d_]+)*|\d+", re.UNICODE)
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]")
_RTL_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff\u0590-\u05ff]")
_LATIN_RE = re.compile(r"^[a-z\u00c0-\u024f\u1e00-\u1eff\u0300-\u036f]+$")
_CYRILLIC_RE = re.compile(r"^[\u0400-\u04ff\u0500-\u052f]+$")


def tokenize_narrative(text):
    """Script-aware tokenizer preserving internal hyphens and apostrophes."""
    if not text:
        return []
    return _SCRIPT_TOKEN_RE.findall(heal_text(text))


_ABBREV_RE = re.compile(
    r"\b(?:[а-яёa-z]|\u0433|\u0433\u0433|\u0442\.?\s?\u0434|\u0442\.?\s?\u043f|\u0434\u0440|\u043f\u0440|"
    r"\u0441\u043c|\u0441\u0442\u0440|\u0433\u043b|\u0440|\u043e\u0431\u043b|\u0432\u0443\u043b|"
    r"mr|mrs|ms|dr|prof|st|vs|etc|z\.?\s?b)\.$",
    re.IGNORECASE,
)
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?\u2026\u3002\uff01\uff1f\uff0e])\s*")


def split_narrative_sentences(text):
    """Sentence splitter with CJK terminators and abbreviation protection."""
    if not text or not text.strip():
        return []
    parts = [p for p in _SENT_SPLIT_RE.split(text.strip()) if p]
    sentences = []
    for part in parts:
        if sentences and _ABBREV_RE.search(sentences[-1]):
            sentences[-1] = sentences[-1] + " " + part
        else:
            sentences.append(part)
    return sentences


# ---------- Stage 3: suppletive groups (form -> group) ----------
_IRREGULAR_GROUPS = [
    {"дитина", "діти", "дітей", "дітям", "дітьми", "дитини", "дитині"},
    {"людина", "люди", "людей", "людям", "людьми", "людей"},
    {"йти", "іти", "йшов", "йшла", "йшло", "йшли", "пішов", "пішла", "пішло", "пішли"},
    {"добрий", "краще", "кращий", "найкращий", "кращого", "кращі"},
    {"человек", "люди", "людей", "людям", "людьми"},
    {"ребёнок", "ребенок", "дети", "детей", "детям", "детьми", "ребёнка", "ребенка"},
    {"идти", "шёл", "шел", "шла", "шло", "шли", "пошёл", "пошел", "пошла"},
    {"хороший", "лучше", "лучший", "лучшего", "лучшие"},
    {"go", "went", "gone", "goes", "going"},
    {"be", "was", "were", "been", "being", "is", "are", "am"},
    {"gehen", "ging", "gegangen", "geht", "ginge"},
    {"aller", "vais", "va", "vont", "irai", "ira", "allons", "allez", "vont"},
    {"ir", "fui", "fue", "fueron", "voy", "vas", "va", "vamos", "van", "iré"},
]
_IRREGULAR_MAP = {}
for _grp in _IRREGULAR_GROUPS:
    for _form in _grp:
        _IRREGULAR_MAP[_form] = tuple(sorted(_grp))

# ---------- Stage 3: affix rules ----------
_RU_UK_VOWELS = frozenset("аеёиоуыэюяіїєґ")
_REFLEXIVE_RE = re.compile(r"(?:ся|сь)$")
_RU_UK_SUFFIX_RE = re.compile(
    r"(?:ими|ішими|ами|ями|ого|его|ому|ему|ыми|ою|ею|ий|ый|ой|ая|яя|ое|ее|ые|ие|"
    r"ові|еві|єві|істю|естю|ання|ення|іння|увати|ювати|тиме|лося|лися|ими|іших|"
    r"ов|ев|ей|ом|ем|ам|ям|ах|ях|ать|ять|ить|еть|уть|ти|ть|ал|ял|ил|ел|ла|ло|ли|"
    r"у|ю|а|я|ы|и|е|о|ь)$"
)
_PARTICIPLE_RE = re.compile(
    r"(?:ующий|ющий|авший|ивший|енный|ованный|уючий|ючий|вший|нный|ощий|щий)$")
_LATIN_SUFFIX_RE = re.compile(
    r"(?:ings|ing|edly|ed|ies|es|ly|s|"
    r"ungen|ung|heiten|heit|keiten|keit|schaft|"
    r"aciones|ación|amientos|amiento|amente|mente|ations|ation|ement|"
    r"ami|ach|owi|ów|ego|emu)$"
)


def orthography_variants(token):
    """Bounded set of single-substitution orthographic variants (ё/е, ґ/г, ß/ss, ae/ä...)."""
    variants = [token]
    swaps = [("\u0451", "\u0435"), ("\u0435", "\u0451"),
             ("\u0491", "\u0433"), ("\u0433", "\u0491"),
             ("ss", "\u00df"), ("\u00df", "ss"),
             ("ae", "\u00e4"), ("\u00e4", "ae"),
             ("oe", "\u00f6"), ("\u00f6", "oe"),
             ("ue", "\u00fc"), ("\u00fc", "ue"),
             ("\u0153", "oe"), ("\u00e6", "ae")]
    for token0 in list(variants):
        for a, b in swaps:
            if a in token0:
                variants.append(token0.replace(a, b, 1))
    seen = []
    for v in variants:
        if v not in seen:
            seen.append(v)
    return seen


def _light_stem(token):
    """Capitalization guard: strip at most one short case ending."""
    if len(token) >= 5 and token[-1] in "аяукоюыие":
        return token[:-1]
    return token


def stem_narrative_token(token):
    """Hybrid RV + affix stemmer (ru/uk/en/de/romance/pl/cs) with suppletives."""
    word = fold_case(token)
    if word in _IRREGULAR_MAP:
        return _IRREGULAR_MAP[word]
    if len(word) < 4 or "-" in word:
        return word
    # Apostrophe: French/Italian elision (l', d', qu', nell', l’homme) drops the
    # clitic; the Ukrainian apostrophe is part of the root, so drop it and stem.
    if any(ap in word for ap in _APOSTROPHES):
        no_apos = re.sub(r"['\u2019\u02bc]", "", word)
        if _CYRILLIC_RE.match(no_apos):
            word = no_apos
        else:
            stripped = re.sub(r"^(?:l|d|c|j|m|n|s|t|qu|nell|dall|sull)['\u2019\u02bc]", "", word)
            if stripped != word:
                word = stripped
        if len(word) < 4:
            return word
    if _CJK_RE.search(word) or _RTL_RE.search(word):
        return word

    if _CYRILLIC_RE.match(word):
        fv = next((i for i, c in enumerate(word) if c in _RU_UK_VOWELS), -1)
        if fv == -1 or fv + 1 >= len(word):
            return word
        rv = word[fv + 1:]
        rv = _REFLEXIVE_RE.sub("", rv, count=1)
        if len(word) >= 7:
            rv = _PARTICIPLE_RE.sub("", rv, count=1)
        rv = _RU_UK_SUFFIX_RE.sub("", rv, count=1)
        cand = word[: fv + 1] + rv
        return cand if len(cand) >= 3 else word

    if _LATIN_RE.match(word):
        if word.endswith("ies") and len(word) > 4:
            return word[:-3] + "y"
        cand = _LATIN_SUFFIX_RE.sub("", word, count=1)
        if len(cand) >= 4 and cand[-1] == cand[-2] and cand[-1] not in "lsz":
            cand = cand[:-1]
        return cand if len(cand) >= 3 else word

    return word


# ---------- Stage 4: FTS5 query construction ----------
_STOPWORDS = frozenset(
    "и в во не что он на я со как это но для о от к у из за по до же бы был была были быть "
    "the a an and or of to in is are was were be been it its this that with for on as at by "
    "i j k von der die das und oder zu im ein eine einer eines einem einen "
    "le la les des du et ou à en un une dans pour sur avec est sont "
    "el los las del y o de que en un una por para con es son".split())


def _rtl_strip(token):
    """Strip a leading Arabic/Hebrew article/clitic for words >= 5 chars."""
    for clitic in ("\u0627\u0644", "\u0648", "\u05d1", "\u05dc", "\u05d4"):
        if token.startswith(clitic) and len(token) - len(clitic) >= 4:
            return token[len(clitic):]
    return token


def _cjk_bigrams(token):
    """Overlapping bigrams for CJK tokens (prefix search handles short ones)."""
    if len(token) <= 2:
        return [token]
    return [token[i:i + 2] for i in range(len(token) - 1)]


def build_fts5_match_query(raw_query):
    """Build a safe FTS5 MATCH query with stemming, variants, NEAR and guards."""
    raw_query = str(raw_query or "")[:500]
    tokens = tokenize_narrative(raw_query)[:16]
    if not tokens:
        return ""
    # Keep original positions so the capitalization guard is not fooled by a
    # leading stop-word (e.g. "В Вороне" -> "Вороне" is still non-initial).
    indexed = [(i, t) for i, t in enumerate(tokens) if fold_case(t) not in _STOPWORDS]
    if not indexed:
        indexed = list(enumerate(tokens))  # query is all stop-words -> keep them
    meaningful = [t for _, t in indexed]

    clauses = []
    stem_terms = []
    for idx, raw in indexed:
        token = fold_case(raw)
        if _RTL_RE.match(token):
            token = _rtl_strip(token)

        # CJK: unicode61 indexes a whole run as one token, and prefix '*' only
        # matches from the start, so search the whole token as a prefix.
        if _CJK_RE.search(token) and not _LATIN_RE.match(token) and not _CYRILLIC_RE.match(token):
            clauses.append('"' + token.replace('"', '""') + '"*')
            continue

        if len(token) < 3:
            clauses.append('"' + token.replace('"', '""') + '"')
            continue

        if idx > 0 and raw[:1].isupper() and _CYRILLIC_RE.match(token):
            # Capitalization guard (Cyrillic only): light stem for a non-initial
            # capitalized token; German nouns are capitalized, so never here.
            stem = _light_stem(token)
            stem_term = '"' + stem.replace('"', '""') + '"*'
            variants = [stem_term]
        else:
            stem = stem_narrative_token(token)
            variants = []
            if isinstance(stem, tuple):
                variants.extend('"' + f.replace('"', '""') + '"' for f in stem)
                stem_term = variants[-1]
            else:
                stem_term = '"' + stem.replace('"', '""') + '"*'
                variants.append(stem_term)
            for v in orthography_variants(token):
                # Emit the variant as-is (no casefold) so ß/ё/ä survive for the
                # raw-text index; unicode61 folds case at query time.
                variants.append('"' + v.replace('"', '""') + '"*')
            variants.append('"' + token.replace('"', '""') + '"')  # exact form

        uniq = []
        for v in variants:
            if v not in uniq:
                uniq.append(v)
        clauses.append("(" + " OR ".join(uniq) + ")")
        if 2 <= len(meaningful) <= 4:
            stem_terms.append(stem_term)

    primary = " AND ".join(clauses)
    if 2 <= len(stem_terms) <= 4:
        near = "NEAR((" + " ".join(stem_terms) + "), 10)"
        return "(" + primary + ") OR " + near
    return primary