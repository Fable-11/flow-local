"""Any language pair: a main language and an optional second one instead of fixed English + Arabic.

The audio still decides part by part which of the two languages each piece of speech is in; with
one language there is nothing to decide and every part is written in it. Labels come from the
alphabet of the written text where the two languages use different ones.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from flow.cleanup.prompts import PromptContext, language_hint, system_prompt
from flow.config import Settings, language_choices, settings_from_dict
from flow.languages import (
    WHISPER_LANGUAGES,
    has_rtl,
    label_language,
    language_name,
    normalize_pair,
    script_of,
)

# -- the pair ---------------------------------------------------------------------------------


def test_pair_is_normalized():
    assert normalize_pair("fr", "de") == ("fr", "de")
    assert normalize_pair("fr", "") == ("fr",)
    assert normalize_pair("fr", None) == ("fr",)
    assert normalize_pair("fr", "fr") == ("fr",)  # the same language twice is one language
    assert normalize_pair("xx", "ar") == ("en", "ar")  # unknown main falls back to English
    assert normalize_pair("en", "klingon") == ("en",)


def test_every_whisper_language_has_a_name_and_a_script():
    assert len(WHISPER_LANGUAGES) >= 99
    for code in WHISPER_LANGUAGES:
        assert language_name(code) and script_of(code)
    assert (script_of("ru"), script_of("fa"), script_of("fr")) == ("cyrillic", "arabic", "latin")


# -- labels from the written text -------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "detected", "pair", "label"),
    [
        ("Привет, как дела?", "en", ("en", "ru"), "ru"),
        ("hello there", "ru", ("en", "ru"), "en"),
        ("שלום מה נשמע", "en", ("en", "he"), "he"),
        ("नमस्ते आप कैसे हैं", "en", ("en", "hi"), "hi"),
        ("こんにちは、元気ですか", "en", ("en", "ja"), "ja"),
        ("안녕하세요", "en", ("en", "ko"), "ko"),
        ("سلام، حالت چطوره؟", "fr", ("fr", "fa"), "fa"),
        # the same alphabet cannot tell French from English: the model's language stands
        ("bonjour tout le monde", "fr", ("en", "fr"), "fr"),
        ("hello everyone", "en", ("en", "fr"), "en"),
        # one language only: always that language
        ("whatever", "de", ("de",), "de"),
        # no letters at all (numbers): the model's language stands
        ("123 456", "ru", ("en", "ru"), "ru"),
    ],
)
def test_label_follows_the_alphabet_of_the_pair(text, detected, pair, label):
    assert label_language(text, detected, pair) == label


def test_english_and_arabic_labels_are_unchanged():
    assert label_language("مرحبا hello", "en") == "ar"  # a tie still goes to Arabic
    assert label_language("hello there my friend مرحبا", "ar") == "en"


def test_right_to_left_covers_hebrew_and_persian():
    assert has_rtl("שלום") and has_rtl("سلام") and not has_rtl("hello")


# -- settings ---------------------------------------------------------------------------------


def test_old_settings_keep_english_and_arabic():
    s = settings_from_dict({"language": "ar"})
    assert s.language_pair() == ("en", "ar") and s.language == "ar"


def test_settings_keep_a_valid_pair_and_lean():
    s = settings_from_dict({"main_language": "fr", "second_language": "de", "language": "de"})
    assert s.language_pair() == ("fr", "de") and s.language_code() == "de"
    # a lean outside the pair (left over from English + Arabic) goes back to automatic
    s = settings_from_dict({"main_language": "fr", "second_language": "de", "language": "ar"})
    assert s.language == "auto"
    # one language: nothing to lean towards
    s = settings_from_dict({"main_language": "fr", "second_language": "", "language": "fr"})
    assert s.language_pair() == ("fr",) and s.language == "auto"
    s = settings_from_dict({"main_language": "fr", "second_language": "fr"})
    assert s.second_language == "" and s.language_pair() == ("fr",)
    s = settings_from_dict({"main_language": "nope", "second_language": 7})
    assert s.language_pair() == ("en", "ar")


def test_language_choices_name_the_pair():
    assert language_choices(("en", "ar")) == {
        "auto": "English and Arabic (automatic)",
        "en": "English first",
        "ar": "Arabic first",
    }
    assert language_choices(("fr", "de"))["auto"] == "French and German (automatic)"
    assert list(language_choices(("fr",))) == ["auto"]
    assert Settings().language_pair() == ("en", "ar")


# -- the AI cleanup is told the languages -----------------------------------------------------


def test_cleanup_prompt_names_other_languages_only():
    assert language_hint(()) == language_hint(("en", "ar")) == language_hint(("en",)) == ""
    hint = language_hint(("fr", "de"))
    assert "French and German" in hint and "never translate" in hint
    assert "French and German" in system_prompt(PromptContext(languages=("fr", "de")))
    assert "Spanish" in system_prompt(PromptContext(languages=("es",)))


# -- insights split by the second language ----------------------------------------------------


def test_insights_split_by_the_second_language():
    from flow.store.db import Database
    from flow.store.history import HistoryStore, compute_insights

    db = Database()
    hist = HistoryStore(db)
    now = datetime(2026, 3, 9, 12, 0)
    hist.add("bonjour à tous", "bonjour à tous", "x.exe", "text", language="fr", now=now)
    hist.add("guten Tag", "guten Tag", "x.exe", "text", language="de", now=now)
    yesterday = now - timedelta(days=1)
    hist.add("guten Morgen", "guten Morgen", "x.exe", "text", language="de", now=yesterday)
    ins = compute_insights(db, now.date(), second="de")
    assert ins.language_by_day[-1][1:] == (3, 2)  # 3 French words, 2 German today
    assert ins.language_by_day[-2][1:] == (0, 2)
    assert compute_insights(db, now.date(), second="").language_by_day[-1][1:] == (5, 0)


# -- the engine with another pair -------------------------------------------------------------

faster_whisper = pytest.importorskip("faster_whisper")

from flow.stt import engine as engine_mod  # noqa: E402
from flow.stt.engine import ModelChoice, SttEngine, choose_language, pick_allowed_language  # noqa: E402

SR = 16_000
FR, RU = 0.1, 0.9  # a chunk of audio is a constant: 0.1 is French speech, 0.9 is Russian speech
TEXT = {"fr": "bonjour tout le monde", "ru": "привет всем"}
WRONG = {"fr": "privet vsem", "ru": "бонжур ту ле монд"}


class FakeModel:
    """Language-ID that, like the real one, also scores languages outside the pair."""

    def __init__(self):
        self.decoded: list[tuple[float, str | None]] = []
        self.detections = 0

    def _truth(self, audio) -> str:
        return "fr" if float(audio[0]) < 0.5 else "ru"

    def detect_language(self, audio, **kwargs):
        self.detections += 1
        truth = self._truth(audio)
        # English wins overall, as it often does on accented speech; the pair must ignore it
        probs = [("en", 0.6), (truth, 0.3), ("ru" if truth == "fr" else "fr", 0.02), ("ar", 0.08)]
        return "en", 0.6, probs

    def transcribe(self, audio, **kwargs):
        lang = kwargs.get("language")
        self.decoded.append((round(float(audio[0]), 1), lang))
        right = lang == self._truth(audio)
        text = TEXT[lang] if right else WRONG[lang]
        seg = SimpleNamespace(text=f" {text} ", avg_logprob=-0.2 if right else -0.9,
                              no_speech_prob=0.01, compression_ratio=1.1)
        return iter([seg]), SimpleNamespace(language=lang)


def speech(*kinds: float, seconds: float = 2.0):
    parts, chunks, pos = [], [], 0
    for kind in kinds:
        n = int(seconds * SR)
        parts += [np.full(n, kind, np.float32), np.zeros(SR // 2, np.float32)]
        chunks.append((pos, pos + n))
        pos += n + SR // 2
    return np.concatenate(parts), chunks


def engine(model, monkeypatch, chunks):
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng._model = model
    monkeypatch.setattr(engine_mod, "split_by_pauses", lambda audio: chunks)
    return eng


def test_choose_language_uses_the_pair():
    assert choose_language(None, 0.9, ("fr", "ru")) == ("fr", False)
    assert choose_language(None, 0.1, ("fr", "ru")) == ("ru", False)
    assert choose_language("ru", 0.6, ("fr", "ru"))[0] == "ru"  # the setting breaks a tie
    assert choose_language("ru", 0.9, ("fr", "ru"))[0] == "fr"  # but not a clear answer
    assert choose_language(None, 0.5, ("fr", "ru"))[1] is True
    assert pick_allowed_language("en", [("en", 0.6), ("ru", 0.3)], ("fr", "ru")) == "ru"


@pytest.mark.parametrize("preferred", [None, "fr", "ru"])
def test_mixed_french_and_russian_are_written_part_by_part(monkeypatch, preferred):
    audio, chunks = speech(FR, RU, FR)
    model = FakeModel()
    text, lang, _ = engine(model, monkeypatch, chunks).transcribe(
        audio, language=preferred, languages=("fr", "ru")
    )
    assert text == "bonjour tout le monde привет всем bonjour tout le monde"
    assert lang == "fr"  # more Latin letters than Cyrillic ones
    assert {lng for _, lng in model.decoded} <= {"fr", "ru"}  # never English, never Arabic


def test_one_language_pass_for_a_pair_when_all_parts_agree(monkeypatch):
    audio, chunks = speech(RU, RU)
    model = FakeModel()
    text, lang, _ = engine(model, monkeypatch, chunks).transcribe(audio, languages=("fr", "ru"))
    assert (text, lang) == ("привет всем", "ru")
    assert [lng for _, lng in model.decoded] == ["ru"]  # decoded once, as a whole


def test_a_single_language_skips_the_language_check(monkeypatch):
    audio, chunks = speech(FR, FR)
    model = FakeModel()
    text, lang, share = engine(model, monkeypatch, chunks).transcribe(
        audio, language="ru", languages=("fr",)
    )
    assert (text, lang, share) == ("bonjour tout le monde", "fr", 1.0)
    assert model.detections == 0 and [lng for _, lng in model.decoded] == ["fr"]
