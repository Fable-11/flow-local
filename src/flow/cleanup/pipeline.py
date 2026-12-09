"""Cleanup pipeline: rules -> (optional) LLM -> safety checks -> rules."""

from __future__ import annotations

import difflib
import logging
import re
from collections import Counter
from dataclasses import dataclass, replace

from flow.cleanup.llm import LlmError, OllamaClient
from flow.cleanup.prompts import PromptContext, cleanup_messages
from flow.cleanup.rules import ENTER, SENTINELS, RuleOptions, apply_post, apply_pre, format_lists

log = logging.getLogger(__name__)

MIN_WORDS_FOR_LLM = 4  # tiny utterances gain nothing from the LLM; skip for latency
_PREAMBLE = re.compile(
    r"^\s*(?:sure|certainly|here(?:'s| is)|cleaned(?: text)?|output|of course|"
    r"بالتأكيد|حسنا|إليك|اليك)\b",
    re.IGNORECASE,
)
# Words the model must never delete: they are content, not filler. (A correction such as
# "no wait" legitimately removes words, so the check is skipped when the source has one.)
_PROTECTED = frozenset(
    "hello hi hey hiya greetings thanks thank please goodbye bye welcome "
    "مرحبا مرحباً اهلا أهلا السلام شكرا شكراً".split()
)
_CORRECTION_HINT = re.compile(
    r"no[,.]?\s+wait|wait[,.]?\s+no|no[,.]?\s+no|i\s+mean|i\s+meant|scratch\s+that|"
    r"actually[,.]?\s+no|make\s+that|or\s+rather|sorry|لا\s+لا|لا\s+بل|لا\s+لحظة|قصدي|"
    r"[اأ]قصد|امسح|تجاهل",
    re.IGNORECASE,
)
MAX_INVENTED_WORDS = 3  # a rewrite that adds this many new content words is not a cleanup
MIN_KEPT_IN_ORDER = 0.75  # below this, clauses were moved around: measured on real use, 0.7%
MIN_WORDS_FOR_ORDER = 6
# Small words a tidy-up may add or change without changing what was said.
_NEUTRAL = frozenset(
    "a an the is are was were be been am to of in on at and or but so it its this that these "
    "those i you we he she they me us them as for with do does did have has had will would can "
    "could should shall may might not also then there their ve re ll d s t m don didn doesn "
    "isn aren wasn weren won wouldn couldn shouldn".split()
)
_WORD = re.compile(r"[\w؀-ۿ]+", re.UNICODE)
_LINK_TOKEN = re.compile(r"⟦U\d+⟧")
_LIST_LINE = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*•])\s")
# Who a sentence is about. "they/them" is left out: tidying "merge it" into "merge them" is grammar.
_PERSON = {
    **dict.fromkeys("i i'm i'll i've i'd me my mine myself".split(), "i"),
    **dict.fromkeys("you you're you'll you've you'd your yours yourself".split(), "you"),
    **dict.fromkeys("we we're we'll we've our ours us ourselves".split(), "we"),
    **dict.fromkeys("he he's he'll his him himself".split(), "he"),
    **dict.fromkeys("she she's she'll her hers herself".split(), "she"),
}
_PERSON_WORD = re.compile(r"[a-z]+(?:'[a-z]+)?")
_AR_LETTER = re.compile(r"[ء-ي]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")


@dataclass
class CleanResult:
    text: str
    raw: str
    used_llm: bool
    note: str = ""  # why the LLM was skipped or rejected, for logs/UI
    press_enter: bool = False  # the speaker said "press enter" (experimental)


def style_options(style: str, base: RuleOptions) -> RuleOptions:
    if style == "very_casual":
        return replace(base, capitalize=False, final_period=False)
    if style in ("casual", "excited"):
        return replace(base, final_period=False)
    return base


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _script_ratio(text: str) -> float:
    ar = len(_AR_LETTER.findall(text))
    lat = len(_LATIN_LETTER.findall(text))
    return ar / (ar + lat) if ar + lat else 0.0


def _strip_wrappers(text: str) -> str:
    text = re.sub(r"</?transcript>", "", text, flags=re.IGNORECASE).strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'`":
        text = text[1:-1].strip()
    return text


def validate_llm_output(source: str, out: str) -> str | None:
    """Return None if ``out`` is a trustworthy cleanup of ``source``, else the reason."""
    if not out.strip():
        return "empty output"
    if _PREAMBLE.match(out):
        return "preamble"
    if any(source.count(s) != out.count(s) for s in SENTINELS):
        return "markers changed"
    if sorted(_LINK_TOKEN.findall(source)) != sorted(_LINK_TOKEN.findall(out)):
        return "link placeholder changed"
    if not _CORRECTION_HINT.search(source):
        out_words = set(_words(out))
        lost = sorted(w for w in set(_words(source)) & _PROTECTED if w not in out_words)
        if lost:
            return f"dropped {lost[0]!r}"
    ratio = len(out) / max(len(source), 1)
    if not 0.4 <= ratio <= 1.6:
        return f"length ratio {ratio:.2f}"
    if abs(_script_ratio(source) - _script_ratio(out)) > 0.25:
        return "language changed"
    src = set(_words(source))
    out_words = _words(out)
    if out_words and sum(w in src for w in out_words) / len(out_words) < 0.5:
        return "content changed (possible answer or hallucination)"
    if _invented_words(source, out) >= MAX_INVENTED_WORDS:
        return "added words that were not said"
    if not _CORRECTION_HINT.search(source) and _completed_ending(source, out):
        return "finished a sentence that was cut off"
    if not _CORRECTION_HINT.search(source) and _kept_in_order(source, out) < MIN_KEPT_IN_ORDER:
        return "moved the words around"
    if _LIST_LINE.search(out) and not _LIST_LINE.search(format_lists(source)):
        return "made a list that was not dictated"
    if not _CORRECTION_HINT.search(source) and _swapped_person(source, out):
        return "swapped who is speaking or spoken to"
    if not _CORRECTION_HINT.search(source) and _dropped_negation(source, out):
        return "dropped a not or never"
    return None


# Words that turn a sentence around. A cleanup that loses one says the opposite of what was said.
_NEGATION = re.compile(
    r"(?<![\w'])(?:not|never|no|nothing|nobody|none|neither|nor|without|cannot|\w+n't)(?![\w'])"
    r"|(?<!\S)(?:ما|لا|مو|مب|لم|لن|ليس|ليست|مش|بدون)(?!\S)",
    re.IGNORECASE,
)
_OR_NOT = re.compile(r"\bor\s+not\b", re.IGNORECASE)  # "is it done or not": a question
_REPEATED = re.compile(r"\b(\w+(?:'\w+)?)(?:\W+\1\b)+", re.IGNORECASE)  # "not not"


# A lone "no" or "not" between commas is the speaker stopping themself ("Windows 10, no, 11").
_LONE = re.compile(r"(?:^|(?<=[,.;:?!]))\s*(?:no|not)\s*(?=[,.;:?!])", re.IGNORECASE)
# A "no" that opens a sentence is an answer, with or without the comma the cleanup may add:
# "no I don't think so" and "No, I don't think so." must count the same.
_OPENING_NO = re.compile(r"(^|[.!?]\s*)(no)\s*[,!.]?(?=\s+\w)", re.IGNORECASE)
_NOT_WORD = re.compile(r"\bnot\s+(\w+)", re.IGNORECASE)
CORRECTION_REACH = 6  # "not X" right after saying X is a correction ("slide 15, not 15")
_SMALL_WORDS = frozenset(
    "the and for but you our its his her all any one can was are this that".split()
)


def _negations(text: str) -> int:
    text = text.replace("\u2019", "'")
    text = _REPEATED.sub(r"\1", _OR_NOT.sub(" ", text))
    text = _LONE.sub(" ", _OPENING_NO.sub(r"\1\2 ", text))
    count = len(_NEGATION.findall(text))
    for m in _NOT_WORD.finditer(text):
        before = re.findall(r"\w+", text[: m.start()].lower())[-CORRECTION_REACH:]
        word = m.group(1).lower()
        if word in before and (word.isdigit() or (len(word) > 2 and word not in _SMALL_WORDS)):
            count -= 1
    return count


def _dropped_negation(source: str, out: str) -> bool:
    return _negations(out) < _negations(source)


def _people(text: str) -> Counter:
    return Counter(_PERSON[w] for w in _PERSON_WORD.findall(text.lower()) if w in _PERSON)


def _swapped_person(source: str, out: str) -> bool:
    """True when one person was traded for another: "I have" became "you have", "him" became "me".

    Dropping a repeated "I" or adding the "you" of "can you explain" is ordinary tidying and
    passes; losing one person while gaining a different one changes who did what.
    """
    said, got = _people(source), _people(out)
    return bool(said - got) and bool(got - said)


def _kept_in_order(source: str, out: str) -> float:
    """Of the content words both texts share, the share that kept its order (1.0 = same order).

    Tidying keeps the speaker's order. A rewrite that moves clauses around can change the meaning
    while using only words that were said, which no other check sees.
    """
    a = [_stem(w) for w in _words(source) if w not in _NEUTRAL]
    b = [_stem(w) for w in _words(out) if w not in _NEUTRAL]
    shared = sum((Counter(a) & Counter(b)).values())
    if shared < MIN_WORDS_FOR_ORDER:
        return 1.0  # too short to judge
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return sum(m.size for m in blocks) / shared


def _stem(word: str) -> str:
    return word[:4]


def _invented_words(source: str, out: str) -> int:
    """Count content words in ``out`` never said (other forms of a said word are fine)."""
    said = set(_words(source))
    stems = {_stem(w) for w in said}
    return sum(
        1
        for w in _words(out)
        if w not in said
        and _stem(w) not in stems
        and w not in _NEUTRAL
        and not w.isdigit()
        and len(w) > 1
    )


def _completed_ending(source: str, out: str) -> bool:
    """True when the model added words after the last thing the speaker said."""
    src, got = _words(source), _words(out)
    if len(src) < 4 or not got:
        return False
    if src[-1].isdigit() or got[-1].isdigit():
        return False  # "one" may become "1"
    return _stem(got[-1]) != _stem(src[-1]) and got[-1] not in set(src)


class CleanupPipeline:
    def __init__(
        self,
        llm: OllamaClient | None = None,
        rules: RuleOptions | None = None,
        use_llm: bool = True,
    ) -> None:
        self.llm = llm
        self.rules = rules or RuleOptions()
        self.use_llm = use_llm

    def clean(self, raw: str, ctx: PromptContext | None = None) -> CleanResult:
        ctx = ctx or PromptContext()
        opts = style_options(ctx.style, self.rules)
        pre = apply_pre(raw, opts).strip()
        if not pre:
            return CleanResult("", raw, False, "empty")
        fallback = apply_post(pre, opts)
        enter = ENTER in pre

        if not (self.use_llm and self.llm):
            return CleanResult(fallback, raw, False, "llm off", enter)
        if len(_words(pre)) < MIN_WORDS_FOR_LLM:
            return CleanResult(fallback, raw, False, "short utterance", enter)
        if not self.llm.available():
            return CleanResult(fallback, raw, False, "llm unavailable", enter)
        if not self.llm.is_loaded():  # a load takes 3-10 s and would end in the rules anyway
            self.llm.warm_in_background()
            return CleanResult(fallback, raw, False, "llm cold", enter)
        try:
            out = _strip_wrappers(self.llm.chat(cleanup_messages(pre, ctx)))
        except LlmError as e:
            log.warning("LLM cleanup failed, using rules: %s", e)
            return CleanResult(fallback, raw, False, f"llm error: {e}", enter)
        reason = validate_llm_output(pre, out)
        if reason:
            # the reason may quote a word that was said; the log gets the part before it
            log.warning("LLM output rejected (%s); using rules", reason.split(" '")[0])
            return CleanResult(fallback, raw, False, f"rejected: {reason}", enter)
        return CleanResult(apply_post(out, opts), raw, True, press_enter=enter)
