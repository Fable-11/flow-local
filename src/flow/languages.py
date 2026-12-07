"""The languages the speech model knows, the pair the user dictates in, and their writing systems.

The user picks a main language and an optional second one. Within that pair the audio decides,
part by part, which language each piece of speech is in; outside it nothing is ever written, because
Whisper's own guess on short audio wanders into neighbours (Arabic heard as Persian or Urdu, a short
"hello" as Russian) and the text comes out in the wrong language or alphabet.
"""

from __future__ import annotations

import re

DEFAULT_PAIR = ("en", "ar")

# Every language Whisper (large-v3 and turbo) can write, by its code. Names are in English so the
# list sorts the same way for everyone.
WHISPER_LANGUAGES: dict[str, str] = {
    "af": "Afrikaans", "am": "Amharic", "ar": "Arabic", "as": "Assamese", "az": "Azerbaijani",
    "ba": "Bashkir", "be": "Belarusian", "bg": "Bulgarian", "bn": "Bengali", "bo": "Tibetan",
    "br": "Breton", "bs": "Bosnian", "ca": "Catalan", "cs": "Czech", "cy": "Welsh",
    "da": "Danish", "de": "German", "el": "Greek", "en": "English", "es": "Spanish",
    "et": "Estonian", "eu": "Basque", "fa": "Persian", "fi": "Finnish", "fo": "Faroese",
    "fr": "French", "gl": "Galician", "gu": "Gujarati", "ha": "Hausa", "haw": "Hawaiian",
    "he": "Hebrew", "hi": "Hindi", "hr": "Croatian", "ht": "Haitian Creole", "hu": "Hungarian",
    "hy": "Armenian", "id": "Indonesian", "is": "Icelandic", "it": "Italian", "ja": "Japanese",
    "jw": "Javanese", "ka": "Georgian", "kk": "Kazakh", "km": "Khmer", "kn": "Kannada",
    "ko": "Korean", "la": "Latin", "lb": "Luxembourgish", "ln": "Lingala", "lo": "Lao",
    "lt": "Lithuanian", "lv": "Latvian", "mg": "Malagasy", "mi": "Maori", "mk": "Macedonian",
    "ml": "Malayalam", "mn": "Mongolian", "mr": "Marathi", "ms": "Malay", "mt": "Maltese",
    "my": "Burmese", "ne": "Nepali", "nl": "Dutch", "nn": "Norwegian Nynorsk", "no": "Norwegian",
    "oc": "Occitan", "pa": "Punjabi", "pl": "Polish", "ps": "Pashto", "pt": "Portuguese",
    "ro": "Romanian", "ru": "Russian", "sa": "Sanskrit", "sd": "Sindhi", "si": "Sinhala",
    "sk": "Slovak", "sl": "Slovenian", "sn": "Shona", "so": "Somali", "sq": "Albanian",
    "sr": "Serbian", "su": "Sundanese", "sv": "Swedish", "sw": "Swahili", "ta": "Tamil",
    "te": "Telugu", "tg": "Tajik", "th": "Thai", "tk": "Turkmen", "tl": "Tagalog",
    "tr": "Turkish", "tt": "Tatar", "uk": "Ukrainian", "ur": "Urdu", "uz": "Uzbek",
    "vi": "Vietnamese", "yi": "Yiddish", "yo": "Yoruba", "yue": "Cantonese", "zh": "Chinese",
}

# Letters of each writing system. Only letters count, not digits or punctuation, so a number or a
# comma never decides which language a dictation was in.
_SCRIPTS: dict[str, re.Pattern[str]] = {
    "latin": re.compile(r"[A-Za-zÀ-ÖØ-öø-ɏḀ-ỿ]"),
    "arabic": re.compile(r"[ء-يٮ-ۓۺ-ۿݐ-ݿ]"),
    "cyrillic": re.compile(r"[Ѐ-ӿ]"),
    "greek": re.compile(r"[Ͱ-Ͽ]"),
    "hebrew": re.compile(r"[א-ת]"),
    "devanagari": re.compile(r"[ऀ-ॿ]"),
    "bengali": re.compile(r"[ঀ-৿]"),
    "gurmukhi": re.compile(r"[਀-੿]"),
    "gujarati": re.compile(r"[઀-૿]"),
    "tamil": re.compile(r"[஀-௿]"),
    "telugu": re.compile(r"[ఀ-౿]"),
    "kannada": re.compile(r"[ಀ-೿]"),
    "malayalam": re.compile(r"[ഀ-ൿ]"),
    "sinhala": re.compile(r"[඀-෿]"),
    "thai": re.compile(r"[฀-๿]"),
    "lao": re.compile(r"[຀-໿]"),
    "tibetan": re.compile(r"[ༀ-࿿]"),
    "myanmar": re.compile(r"[က-႟]"),
    "georgian": re.compile(r"[Ⴀ-ჿ]"),
    "armenian": re.compile(r"[԰-֏]"),
    "ethiopic": re.compile(r"[ሀ-፿]"),
    "khmer": re.compile(r"[ក-៿]"),
    "hangul": re.compile(r"[가-힯ᄀ-ᇿ㄰-㆏]"),
    "kana": re.compile(r"[぀-ヿ]"),
    "han": re.compile(r"[一-鿿㐀-䶿]"),
}

_SCRIPT_OF: dict[str, str] = {
    "ar": "arabic", "fa": "arabic", "ur": "arabic", "ps": "arabic", "sd": "arabic",
    "ru": "cyrillic", "uk": "cyrillic", "be": "cyrillic", "bg": "cyrillic", "mk": "cyrillic",
    "sr": "cyrillic", "kk": "cyrillic", "tg": "cyrillic", "tt": "cyrillic", "ba": "cyrillic",
    "mn": "cyrillic",
    "el": "greek", "he": "hebrew", "yi": "hebrew",
    "hi": "devanagari", "mr": "devanagari", "ne": "devanagari", "sa": "devanagari",
    "bn": "bengali", "as": "bengali", "pa": "gurmukhi", "gu": "gujarati", "ta": "tamil",
    "te": "telugu", "kn": "kannada", "ml": "malayalam", "si": "sinhala", "th": "thai",
    "lo": "lao", "bo": "tibetan", "my": "myanmar", "ka": "georgian", "hy": "armenian",
    "am": "ethiopic", "km": "khmer", "ko": "hangul", "ja": "kana", "zh": "han", "yue": "han",
}

RTL_LANGUAGES = frozenset({"ar", "fa", "ur", "ps", "sd", "he", "yi"})


def language_name(code: str) -> str:
    return WHISPER_LANGUAGES.get(code, code)


def script_of(code: str) -> str:
    """The writing system a language is normally written in (Latin unless listed otherwise)."""
    return _SCRIPT_OF.get(code, "latin")


def normalize_pair(main: str, second: str | None) -> tuple[str, ...]:
    """The languages to dictate in: (main,) or (main, second), each one Whisper knows.

    An unknown main language falls back to English; an unknown or repeated second one is dropped.
    """
    main = main if main in WHISPER_LANGUAGES else DEFAULT_PAIR[0]
    if second and second in WHISPER_LANGUAGES and second != main:
        return (main, second)
    return (main,)


def _letters(text: str, script: str) -> int:
    pattern = _SCRIPTS.get(script)
    return len(pattern.findall(text)) if pattern else 0


def label_language(text: str, detected: str, pair: tuple[str, ...] = DEFAULT_PAIR) -> str:
    """The language label of a dictation, taken from what was actually written.

    The speech model can decode words of one language under the other's tag (an accent confuses the
    language check), so the alphabet of the written text is the better witness. When both languages
    use the same alphabet (English and French), the text cannot tell them apart and the model's
    language stands.
    """
    if len(pair) < 2 or script_of(pair[0]) == script_of(pair[1]):
        return detected
    counts = [_letters(text, script_of(lang)) for lang in pair[:2]]
    if sum(counts) == 0:
        return detected
    # ties go to the second language, as before (an Arabic word in an English line is still Arabic)
    return pair[0] if counts[0] > counts[1] else pair[1]


def has_rtl(text: str) -> bool:
    """Whether ``text`` holds right-to-left letters (Arabic or Hebrew script)."""
    return bool(_SCRIPTS["arabic"].search(text) or _SCRIPTS["hebrew"].search(text))
