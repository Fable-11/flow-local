"""The text goes where the keyboard focus is when the dictation is ready, not where it started."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from test_enhance import _worker, speechlike

pytest.importorskip("PySide6")

import flow.app as app_mod  # noqa: E402


def window(process, hwnd):
    return SimpleNamespace(hwnd=hwnd, process=process, title="")


def test_the_paste_follows_the_speaker_to_the_window_they_moved_to(monkeypatch):
    w, states, _heard = _worker(monkeypatch)
    seen = {"paste": [], "probe": [], "spacing": []}
    windows = iter([window("chrome.exe", 1), window("mintty.exe", 2)])  # at start, then when ready
    monkeypatch.setattr(app_mod, "get_active_app", lambda: next(windows))
    monkeypatch.setattr(
        app_mod, "paste_text", lambda text, method="clipboard", **k: seen["paste"].append(method)
    )
    monkeypatch.setattr(app_mod, "read_around", lambda process: seen["probe"].append(process))
    w.spacing = SimpleNamespace(
        prefix_for=lambda hwnd, text: seen["spacing"].append(hwnd) or "", record=lambda *a: None
    )
    w._finish(speechlike(peak=0.4, noise_rms=0.0005))
    # the terminal the speaker moved to, not the browser it started in, decided all three
    assert seen["probe"] == ["mintty.exe"]
    assert seen["paste"] == ["shift"]  # mintty needs Ctrl+Shift+V
    assert seen["spacing"] == [2]
    assert states[-1][0] == "done"  # and it is never reported as a failure


def test_text_is_never_withheld_because_the_window_changed(monkeypatch):
    w, states, _heard = _worker(monkeypatch)
    pasted = []
    windows = iter([window("chrome.exe", 1), window("slack.exe", 9)])
    monkeypatch.setattr(app_mod, "get_active_app", lambda: next(windows))
    monkeypatch.setattr(app_mod, "paste_text", lambda text, *a, **k: pasted.append(text))
    monkeypatch.setattr(app_mod, "read_around", lambda process: None)
    w._finish(speechlike(peak=0.4, noise_rms=0.0005))
    assert pasted == ["hello there my friend"]
    assert not any(s == "error" for s, _t in states)


def _translate_run(monkeypatch, translator):
    w, states, _heard = _worker(monkeypatch)
    pasted, recorded = [], []
    monkeypatch.setattr(app_mod, "get_active_app", lambda: window("claude.exe", 1))
    monkeypatch.setattr(app_mod, "paste_text", lambda text, *a, **k: pasted.append(text))
    monkeypatch.setattr(app_mod, "read_around", lambda process: None)
    monkeypatch.setattr(app_mod, "translate", translator)
    w._record = lambda raw, final, app, kind, *a: recorded.append((final, kind))
    w._finish(speechlike(peak=0.4, noise_rms=0.0005), translate_to="ar")
    return pasted, recorded, states


def test_the_translation_is_what_gets_pasted_and_kept(monkeypatch):
    from flow.translate import Translation

    pasted, recorded, states = _translate_run(
        monkeypatch, lambda text, target, llm: Translation("مرحبا يا صديقي", True)
    )
    assert pasted[-1].endswith("مرحبا يا صديقي")
    assert recorded == [("مرحبا يا صديقي", "translate")]
    assert states[-1][0] == "done"


def test_a_failed_translation_still_pastes_what_was_said(monkeypatch):
    from flow.translate import TranslateError

    def broken(text, target, llm):
        raise TranslateError("The AI model did not respond")

    pasted, recorded, states = _translate_run(monkeypatch, broken)
    assert pasted == ["hello there my friend"]  # your words are never lost
    assert recorded == [("hello there my friend", "text")]
    assert states[-1] == ("error", "The AI model did not respond: pasted as said")


def test_the_ai_model_makes_room_before_the_speech_model_reloads(monkeypatch):
    """On an 8 GB card, loading the speech model next to the AI model pushed both into slow
    shared memory (a 15 s recording took 23 s). The AI model steps aside first."""
    w, _states, _heard = _worker(monkeypatch)
    calls = []
    w.llm = SimpleNamespace(release=lambda: calls.append("release") or True)

    class Engine:
        loaded = False

        def load(self, allow_download=True):
            calls.append("load speech")
            self.loaded = True

    w.engine = Engine()
    w.unloaded_for_idle = True
    monkeypatch.setattr(app_mod, "gpu_free_mb", lambda: 900)  # too little room for speech
    w._reload_in_background()
    w._reload_thread and w._reload_thread.join(5)
    assert calls == ["release", "load speech"]
    assert w.engine.loaded


def test_with_room_on_the_card_the_ai_model_stays_when_speech_loads(monkeypatch):
    w, _states, _heard = _worker(monkeypatch)
    calls = []
    w.llm = SimpleNamespace(release=lambda: calls.append("release") or True)
    monkeypatch.setattr(app_mod, "gpu_free_mb", lambda: 6000)
    w._make_room_for_speech()
    monkeypatch.setattr(app_mod, "gpu_free_mb", lambda: None)  # no NVIDIA card: speech on the CPU
    w._make_room_for_speech()
    assert calls == []


def _gpu_worker(monkeypatch, free_mb):
    w, _states, _heard = _worker(monkeypatch)
    calls = []
    w.pipeline = SimpleNamespace(use_llm=True)
    w.llm = SimpleNamespace(
        release=lambda: calls.append("release") or True,
        available=lambda: True,
        is_loaded=lambda: False,
        warm_in_background=lambda: calls.append("warm"),
        pause=lambda s: calls.append(f"pause {s:.0f}"),
    )
    monkeypatch.setattr(app_mod, "gpu_free_mb", lambda: free_mb)
    return w, calls


def test_a_nearly_full_video_card_gives_the_speech_model_priority(monkeypatch):
    """With a game on the card, speech and the AI model no longer fit together and both crawled
    (a 15 s recording took 23 s). The AI model steps out; this dictation uses the rules."""
    w, calls = _gpu_worker(monkeypatch, 250)
    w._balance_gpu()
    assert calls == ["release", f"pause {app_mod.MEMORY_PAUSE_S}"]  # and it stays out a while


def test_an_ordinary_desktop_with_both_models_loaded_is_not_full(monkeypatch):
    w, calls = _gpu_worker(monkeypatch, 900)  # measured on the owner's PC with both loaded
    w._balance_gpu()
    assert "release" not in calls


def test_with_room_on_the_card_the_ai_model_is_woken_as_before(monkeypatch):
    w, calls = _gpu_worker(monkeypatch, 3000)
    w._balance_gpu()
    assert calls == ["warm"]
    w, calls = _gpu_worker(monkeypatch, None)  # no NVIDIA card or no driver: as before
    w._balance_gpu()
    assert calls == ["warm"]


def test_a_translation_or_command_keeps_the_ai_model_on_a_full_card(monkeypatch):
    """Translate and Command Mode need the AI model: sending it away would only make the request
    load it straight back into the full card."""
    w, calls = _gpu_worker(monkeypatch, 250)
    w._balance_gpu(needs_llm=True)
    assert "release" not in calls and calls == ["warm"]


def test_speech_on_the_cpu_does_not_send_the_ai_model_away(monkeypatch):
    """Freeing video memory gains nothing when the speech model runs on the processor."""
    w, calls = _gpu_worker(monkeypatch, 250)
    w.engine = SimpleNamespace(choice=SimpleNamespace(device="cpu"))
    w._balance_gpu()
    assert "release" not in calls


def test_the_ai_model_waits_for_the_speech_model_to_finish_loading(monkeypatch):
    import threading

    w, calls = _gpu_worker(monkeypatch, 3000)
    loading = threading.Event()

    def load():
        loading.wait(5)
        calls.append("speech loaded")

    w._reload_thread = threading.Thread(target=load)
    w._reload_thread.start()
    threading.Timer(0.1, loading.set).start()
    w._balance_gpu()
    assert calls == ["speech loaded", "warm"]
