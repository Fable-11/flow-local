from types import SimpleNamespace

import numpy as np
import pytest

faster_whisper = pytest.importorskip("faster_whisper")

from flow.stt import engine as engine_mod  # noqa: E402
from flow.stt.engine import ModelChoice, ModelNotDownloaded, SttEngine  # noqa: E402


class FakeModel:
    """Stands in for WhisperModel and records how it was opened."""

    opened: list[dict] = []
    fail_cuda = False
    cached = True

    def __init__(self, name, **kwargs):
        FakeModel.opened.append({"name": name, **kwargs})
        if FakeModel.fail_cuda and kwargs.get("device") == "cuda":
            raise RuntimeError("CUDA out of memory")

    detected = "en"
    probs = [("en", 0.99)]
    calls: list = []

    def detect_language(self, audio, **kwargs):
        return FakeModel.detected, 1.0, FakeModel.probs

    def transcribe(self, audio, **kwargs):
        FakeModel.calls.append(kwargs.get("language"))
        lang = kwargs.get("language") or FakeModel.detected
        return iter([SimpleNamespace(text=" hello ")]), SimpleNamespace(
            language=lang, language_probability=0.99, all_language_probs=FakeModel.probs
        )


@pytest.fixture(autouse=True)
def fake_whisper(monkeypatch):
    FakeModel.opened, FakeModel.fail_cuda, FakeModel.cached = [], False, True
    FakeModel.detected, FakeModel.probs, FakeModel.calls = "en", [("en", 0.99)], []
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeModel)
    monkeypatch.setattr(engine_mod, "add_cuda_dll_dirs", lambda: None)
    monkeypatch.setattr(engine_mod, "is_model_cached", lambda name, cache=None: FakeModel.cached)


def test_cached_model_loads_offline():
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load()
    assert eng.loaded
    assert [o.get("local_files_only") for o in FakeModel.opened] == [True]  # no download attempt


def test_missing_model_is_not_downloaded_silently():
    FakeModel.cached = False
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    with pytest.raises(ModelNotDownloaded) as exc:
        eng.load()
    assert exc.value.model_name == "small" and not eng.loaded
    assert FakeModel.opened == []  # never constructed a model, so never went online


def test_explicit_download_allowed():
    FakeModel.cached = False
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load(allow_download=True)
    assert eng.loaded
    assert len(FakeModel.opened) == 1 and "local_files_only" not in FakeModel.opened[0]


def test_cuda_failure_falls_back_to_cpu_small():
    FakeModel.fail_cuda = True
    eng = SttEngine(ModelChoice("large-v3-turbo", "cuda", "float16"))
    eng.load()
    assert eng.loaded and eng.choice == ModelChoice("small", "cpu", "int8")


def test_transcribe_returns_text_and_requires_load():
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    with pytest.raises(RuntimeError, match="not loaded"):
        eng.transcribe(np.zeros(16000, np.float32))
    eng.load()
    text, lang, _share = eng.transcribe(np.zeros(16000, np.float32))
    assert (text, lang) == ("hello", "en")


def test_real_load_failures_are_not_reported_as_missing_model():
    FakeModel.fail_cuda = True
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))

    class Boom(FakeModel):
        def __init__(self, name, **kwargs):
            raise RuntimeError("corrupt weights")

    import faster_whisper as fw

    fw.WhisperModel = Boom
    with pytest.raises(RuntimeError, match="corrupt weights"):
        eng.load()


def test_an_unsupported_detected_language_still_ends_up_english_or_arabic():
    """"Hello" was once detected as Russian; only English and Arabic are weighed up."""
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load()
    FakeModel.calls.clear()
    FakeModel.detected = "ru"
    FakeModel.probs = [("ru", 0.45), ("en", 0.30), ("ar", 0.05)]
    text, lang, _ = eng.transcribe(np.zeros(16000, np.float32))
    assert FakeModel.calls == ["en"]  # never decoded as Russian
    assert (text, lang) == ("hello", "en")
    FakeModel.calls.clear()
    FakeModel.detected = "fa"  # Persian is often what Arabic gets mistaken for
    FakeModel.probs = [("fa", 0.5), ("en", 0.05), ("ar", 0.3)]
    eng.transcribe(np.zeros(16000, np.float32))  # the label follows the text; the decode used "ar"
    assert FakeModel.calls == ["ar"]


def test_the_language_setting_is_a_preference_not_a_command():
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load()
    FakeModel.detected, FakeModel.probs = "en", [("en", 0.99), ("ar", 0.01)]
    FakeModel.calls.clear()
    eng.transcribe(np.zeros(16000, np.float32), language="en")
    assert FakeModel.calls == ["en"]
    FakeModel.calls.clear()  # Arabic speech with an English setting: the audio wins
    FakeModel.detected, FakeModel.probs = "ar", [("ar", 0.97), ("en", 0.01)]
    eng.transcribe(np.zeros(16000, np.float32), language="en")
    assert FakeModel.calls == ["ar"]


def test_pick_allowed_language_helper():
    from flow.stt.engine import pick_allowed_language

    assert pick_allowed_language("en", [("en", 1.0)]) is None
    assert pick_allowed_language("ru", None) is None
    assert pick_allowed_language("de", [("de", 0.5), ("ar", 0.2), ("en", 0.1)]) == "ar"


def test_precision_follows_the_graphics_memory():
    from flow.stt.engine import choose_compute_type

    assert choose_compute_type("auto", 8192) == "int8_float16"  # 8 GB card: save memory
    assert choose_compute_type("auto", 12288) == "float16"  # roomy card: most exact
    assert choose_compute_type("auto", None) == "float16"  # unknown: do not guess
    assert choose_compute_type("accurate", 8192) == "float16"  # the user's choice wins
    assert choose_compute_type("small", 24576) == "int8_float16"


def test_an_unsure_short_result_from_near_silence_is_dropped(monkeypatch):
    """Background noise alone can come back as "Thank you." with low confidence."""
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load()
    unsure = SimpleNamespace(text=" Thank you. ", avg_logprob=-0.6, no_speech_prob=0.0)
    monkeypatch.setattr(
        FakeModel, "transcribe", lambda self, audio, **kw: (iter([unsure]), SimpleNamespace())
    )
    audio = np.zeros(16000, np.float32)
    assert eng.transcribe(audio, noisy=True)[0] == ""
    assert eng.transcribe(audio)[0] == "Thank you."  # a clear recording is trusted


def test_near_silence_keeps_a_confident_or_longer_result(monkeypatch):
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load()
    audio = np.zeros(16000, np.float32)
    sure = SimpleNamespace(text=" Thank you. ", avg_logprob=-0.15, no_speech_prob=0.0)
    monkeypatch.setattr(
        FakeModel, "transcribe", lambda self, audio, **kw: (iter([sure]), SimpleNamespace())
    )
    assert eng.transcribe(audio, noisy=True)[0] == "Thank you."
    longer = SimpleNamespace(
        text=" please call the office tomorrow morning ", avg_logprob=-0.6, no_speech_prob=0.0
    )
    monkeypatch.setattr(
        FakeModel, "transcribe", lambda self, audio, **kw: (iter([longer]), SimpleNamespace())
    )
    assert eng.transcribe(audio, noisy=True)[0] == "please call the office tomorrow morning"


# -- the dictionary list read back: Whisper can continue the prompt instead of hearing speech ----
PROMPT = "Ahmed, Python, Claude Code, PDF, Notion"


@pytest.mark.parametrize(
    "text",
    [
        "Python, PDF, PDF, PDF,",  # a looped entry
        "Notion,",  # a short piece left on the list's comma
        "Ahmed, Python, Claude Code",  # three entries in the list's own order
    ],
)
def test_a_recited_dictionary_list_is_spotted(text):
    assert engine_mod.prompt_echo(text, PROMPT)


@pytest.mark.parametrize(
    "text",
    [
        "Ahmed",  # one word the user said
        "Claude Code",
        "Python and PDF",
        "Python, PDF",  # two entries are a short list people really say
        "no, no, no, no",  # a stutter, not dictionary words
        "it is very, very, very likely",
        "send the PDF to Ahmed, Ahmed knows Python",
        "",
    ],
)
def test_real_speech_is_not_taken_for_the_list(text):
    assert not engine_mod.prompt_echo(text, PROMPT)


def test_an_echo_is_decoded_again_without_the_list(monkeypatch):
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load()
    seen = []

    def fake(self, audio, **kw):
        seen.append(kw.get("initial_prompt"))
        text = " Python, PDF, PDF, PDF, " if kw.get("initial_prompt") else " open the file "
        return iter([SimpleNamespace(text=text, avg_logprob=-0.3)]), SimpleNamespace()

    monkeypatch.setattr(FakeModel, "transcribe", fake)
    audio = np.zeros(16000, np.float32)
    assert eng.transcribe(audio, initial_prompt=PROMPT)[0] == "open the file"
    assert seen == [PROMPT, None]


def test_an_echo_with_nothing_behind_it_gives_nothing(monkeypatch):
    eng = SttEngine(ModelChoice("small", "cpu", "int8"))
    eng.load()
    def fake(self, audio, **kw):
        text = " Python, PDF, PDF, PDF, " if kw.get("initial_prompt") else ""
        return iter([SimpleNamespace(text=text)]), SimpleNamespace()

    monkeypatch.setattr(FakeModel, "transcribe", fake)
    assert eng.transcribe(np.zeros(16000, np.float32), initial_prompt=PROMPT)[0] == ""


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="NVIDIA driver library")
def test_free_video_memory_is_read_from_the_driver_quickly():
    import time

    from flow.stt.engine import gpu_free_mb, gpu_memory_mb

    total = gpu_memory_mb()
    if not total:
        pytest.skip("no NVIDIA card")
    t = time.perf_counter()
    free = gpu_free_mb()
    took = time.perf_counter() - t
    assert free is not None and 0 <= free <= total
    assert took < 0.05  # read from the driver, no helper program started on every shortcut
