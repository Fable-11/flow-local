"""Typed user settings, persisted as one JSON blob in the settings table."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field, fields

from flow.cleanup.llm import DEFAULT_MODEL
from flow.hotkeys.bindings import DEFAULT_BINDINGS, find_conflicts, parse_chord
from flow.languages import DEFAULT_PAIR, language_name, normalize_pair
from flow.store.settings_repo import SettingsRepo

log = logging.getLogger(__name__)

def language_choices(pair: tuple[str, ...] = DEFAULT_PAIR) -> dict[str, str]:
    """Which language wins when the speech is unclear: automatic, or one of the pair first."""
    if len(pair) < 2:
        return {"auto": language_name(pair[0])}
    names = [language_name(code) for code in pair]
    return {"auto": f"{names[0]} and {names[1]} (automatic)"} | {
        code: f"{name} first" for code, name in zip(pair, names, strict=True)
    }


LANGUAGES = language_choices(DEFAULT_PAIR)  # the choices for the default pair (English, Arabic)
STT_MODELS = ["auto", "tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"]
SOUND_STYLES = {
    "soft": "Soft bloop (default)",
    "pop": "Short pop",
    "windows": "Windows speech chime (softened)",
}
LEARN_MODES = {
    "auto": "Add them automatically",
    "ask": "Ask me first (small prompt on the Flow Bar)",
    "suggest": "Only list suggestions in the app (Dictionary page)",
    "off": "Do not learn",
}
BAR_SCREENS = {
    "all": "All screens",
    "primary": "Main screen only",
    "active": "Only the screen I am working on",
}
# name -> (label, minutes before the speech model unloads (0 = never), AI model keep-alive minutes)
MEMORY_MODES = {
    "fast": ("Fastest (keep models loaded)", 0, 30),
    # the speech model (about 1 GB) stays ready: reloading it made the first dictation after a
    # break slow. Balanced only lets the large AI model go after 5 idle minutes.
    "balanced": ("Balanced (speech always ready, AI model freed when idle)", 0, 5),
    "low": ("Lowest memory (unload after 2 idle minutes)", 2, 2),
}
PRECISIONS = {
    "auto": "Automatic (smaller on 8 GB cards)",
    "accurate": "Most exact (uses more video memory)",
    "small": "Smaller (about 1 GB less video memory)",
}
DUCK_MODES = {
    "mute": "Mute them while I dictate",
    "lower": "Lower them while I dictate",
    "off": "Leave them alone",
}
STYLE_NAMES = {
    "default": "Default",
    "formal": "Formal",
    "casual": "Casual",
    "excited": "Excited",
    "very_casual": "Very casual",
}
BINDING_LABELS = {
    "push_to_talk": "Push-to-talk (hold)",
    "hands_free": "Hands-free (toggle)",
    "command": "Command Mode (hold)",
    "translate": "Translate while dictating (hold)",
    "fix_last": "Fix last word",
}
SETTINGS_KEY = "settings"


@dataclass
class Settings:
    language: str = "auto"  # which of the pair wins when unclear: "auto" or one of its codes
    main_language: str = DEFAULT_PAIR[0]
    second_language: str = DEFAULT_PAIR[1]  # "" = dictate in the main language only
    stt_model: str = "auto"
    cleanup_enabled: bool = True
    llm_enabled: bool = True
    llm_model: str = DEFAULT_MODEL
    llm_port: int = 11434  # where your own Ollama listens (this computer only)
    style: str = "default"
    custom_instructions: str = ""
    spoken_commands: bool = True
    smart_terms: bool = True  # fix product names such as Claude, ChatGPT, GitHub by context
    fit_to_text: bool = True  # fit capitals, spaces and the full stop to the text around the cursor
    arabic_phrases: bool = True  # write "Assalamu alaikum", "inshallah" ... in Arabic script
    learn_mode: str = "auto"  # LEARN_MODES: add words silently, ask first, or never
    press_enter: bool = False  # experimental
    whisper_mode: bool = False
    duck_mode: str = "mute"  # what other programs do while recording (see DUCK_MODES)
    auto_gain: bool = True  # boost quiet recordings (speaking far from the microphone)
    mic_device: str | None = None  # device name; None = system default
    bindings: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_BINDINGS))
    double_tap: bool = True
    translate_to: str = "en"  # the translate shortcut pastes in this language: en or ar
    history_enabled: bool = True
    history_days: int = 0  # 0 = keep forever
    launch_at_startup: bool = False
    show_idle_bar: bool = True
    app_styles: dict[str, str] = field(default_factory=dict)  # process name -> style
    sound_effects: bool = True
    sound_volume: int = 40  # percent
    sound_style: str = "soft"  # key of SOUND_STYLES
    bar_screens: str = "all"  # all, primary, active, or "screen:<monitor name>"
    memory_mode: str = "balanced"  # see MEMORY_MODES
    stt_precision: str = "auto"  # key of PRECISIONS
    first_run_done: bool = False

    def language_code(self) -> str | None:
        return None if self.language == "auto" else self.language

    def language_pair(self) -> tuple[str, ...]:
        """The languages to dictate in: (main,) or (main, second)."""
        return normalize_pair(self.main_language, self.second_language)


def _coerce(default, value):  # noqa: ANN001, ANN202
    """Keep ``value`` only if it has the same type as the default; otherwise use the default."""
    if isinstance(default, bool):
        return value if isinstance(value, bool) else default
    if isinstance(default, int):
        return value if isinstance(value, int) and not isinstance(value, bool) else default
    if isinstance(default, str):
        return value if isinstance(value, str) else default
    if isinstance(default, dict):
        return value if isinstance(value, dict) else default
    return value


def settings_from_dict(data: dict) -> Settings:
    base = Settings()
    kwargs = {}
    for f in fields(Settings):
        default = getattr(base, f.name)
        if f.name in data:
            kwargs[f.name] = _coerce(default, data[f.name]) if default is not None else data[f.name]
    s = Settings(**kwargs)
    pair = s.language_pair()
    s.main_language, s.second_language = pair[0], (pair[1] if len(pair) > 1 else "")
    if s.language != "auto" and (len(pair) < 2 or s.language not in pair):
        s.language = "auto"
    if s.style not in STYLE_NAMES:
        s.style = "default"
    s.history_days = max(0, s.history_days)
    s.sound_volume = max(0, min(100, s.sound_volume))
    if s.sound_style not in SOUND_STYLES:
        s.sound_style = "soft"
    if s.bar_screens not in BAR_SCREENS and not s.bar_screens.startswith("screen:"):
        s.bar_screens = "all"
    if s.duck_mode not in DUCK_MODES:
        s.duck_mode = "mute"
    if s.memory_mode not in MEMORY_MODES:
        s.memory_mode = "balanced"
    if s.stt_precision not in PRECISIONS:
        s.stt_precision = "auto"
    if s.translate_to not in ("en", "ar"):
        s.translate_to = "en"
    # keep only known, parseable bindings; fill gaps with defaults
    clean = dict(DEFAULT_BINDINGS)
    saved: set[str] = set()
    for name, chord in s.bindings.items():
        if name in DEFAULT_BINDINGS and isinstance(chord, str):
            try:
                parse_chord(chord)
                clean[name] = chord
                saved.add(name)
            except ValueError:
                pass
    s.bindings = _without_new_clashes(clean, saved)
    s.app_styles = {
        str(k).lower(): v
        for k, v in s.app_styles.items()
        if isinstance(v, str) and v in STYLE_NAMES
    }
    if s.mic_device is not None and not isinstance(s.mic_device, str):
        s.mic_device = None
    return s


# Chords a newly added shortcut falls back to when its default is already one of the user's own.
SPARE_CHORDS = ("ctrl+win+t", "ctrl+win+shift+t", "ctrl+win+alt+shift", "ctrl+win+alt+t")


def _without_new_clashes(bindings: dict[str, str], saved: set[str]) -> dict[str, str]:
    """A shortcut added in an update (so not in ``saved``) must not take a chord the user chose
    for another shortcut: the first match wins, so one of the two would silently stop working."""
    taken = {parse_chord(bindings[n]) for n in saved}
    for name in bindings:
        if name in saved or parse_chord(bindings[name]) not in taken:
            taken.add(parse_chord(bindings[name]))
            continue
        spare = next((c for c in SPARE_CHORDS if parse_chord(c) not in taken), None)
        if spare is None:
            continue  # Settings shows the clash when the user opens the shortcut list
        log.info("shortcut %s moved to %s: its default is already in use", name, spare)
        bindings[name] = spare
        taken.add(parse_chord(spare))
    return bindings


def load_settings(repo: SettingsRepo) -> Settings:
    data = repo.get(SETTINGS_KEY, {})
    return settings_from_dict(data if isinstance(data, dict) else {})


def save_settings(repo: SettingsRepo, settings: Settings) -> None:
    repo.set(SETTINGS_KEY, asdict(settings))


def binding_conflicts(bindings: dict[str, str]) -> list[tuple[str, str]]:
    return find_conflicts(bindings)
