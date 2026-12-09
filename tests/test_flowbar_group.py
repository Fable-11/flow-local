import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from flow.ui.flowbar import FlowBarGroup  # noqa: E402


class FakeScreen:
    """A monitor stand-in: only what FlowBar needs to position itself."""

    def __init__(self, x, w=1920, h=1080, model=""):
        self.rect = QRect(x, 0, w, h - 40)
        self._model = model

    def model(self):
        return self._model

    def name(self):
        return f"\\\\.\\DISPLAY{self.rect.x() // 1920 + 1}"

    def availableGeometry(self):  # noqa: N802
        return self.rect


@pytest.fixture
def two_screens():
    return [FakeScreen(0), FakeScreen(1920)]


def make_group(screens, mode="all"):
    state = {"screens": screens}
    g = FlowBarGroup(mode, screens_provider=lambda: state["screens"])
    g._state_holder = state  # tests change the monitor list through this
    return g


def test_one_bar_per_monitor_centered_at_the_bottom(qtbot, two_screens):
    g = make_group(two_screens)
    assert len(g.bars) == 2
    for screen, bar in zip(two_screens, g.bars, strict=True):
        qtbot.addWidget(bar)
        geo = screen.availableGeometry()
        assert abs(bar.geometry().center().x() - geo.center().x()) <= 1
        assert bar.geometry().bottom() <= geo.bottom() + 1


def test_mirror_mode_shows_the_same_state_on_every_monitor(qtbot, two_screens):
    g = make_group(two_screens)
    g.set_state("recording")
    assert all(b.isVisible() and b.state == "recording" for b in g.bars)
    g.push_level(0.1)
    assert all(b._levels[-1] > 0 for b in g.bars)
    g.set_state("processing")
    assert all(b.state == "processing" for b in g.bars)
    for b in g.bars:
        qtbot.addWidget(b)


def test_active_mode_shows_only_the_screen_with_the_pointer(qtbot, two_screens, monkeypatch):
    import flow.ui.flowbar as fb

    monkeypatch.setattr(fb, "screen_under_cursor", lambda: two_screens[1])
    g = make_group(two_screens, "active")
    g.set_state("recording")
    first, second = g.bars
    assert not first.isVisible() and second.isVisible() and second.state == "recording"
    for b in g.bars:
        qtbot.addWidget(b)
    # the pointer moves to monitor 1; the next dictation follows it
    g.set_state("idle")
    monkeypatch.setattr(fb, "screen_under_cursor", lambda: two_screens[0])
    g.set_state("idle")
    g.set_state("recording")
    assert first.isVisible() and not second.isVisible()


def test_switching_modes_live(qtbot, two_screens, monkeypatch):
    import flow.ui.flowbar as fb

    monkeypatch.setattr(fb, "screen_under_cursor", lambda: two_screens[0])
    g = make_group(two_screens, "all")
    g.set_state("recording")
    assert all(b.isVisible() for b in g.bars)
    g.set_mode("active")
    assert g.bars[0].isVisible() and not g.bars[1].isVisible()
    g.set_mode("all")
    assert all(b.isVisible() for b in g.bars)
    for b in g.bars:
        qtbot.addWidget(b)


def test_plugging_and_unplugging_a_monitor(qtbot, two_screens):
    g = make_group(two_screens[:1])
    assert len(g.bars) == 1
    g.set_state("recording")
    g._state_holder["screens"] = two_screens  # monitor plugged in mid-dictation
    g.sync()
    assert len(g.bars) == 2 and g.bars[1].state == "recording" and g.bars[1].isVisible()
    g._state_holder["screens"] = two_screens[1:]  # first monitor unplugged
    g.sync()
    assert len(g.bars) == 1
    for b in g.bars:
        qtbot.addWidget(b)


def test_click_from_any_bar_is_forwarded(qtbot, two_screens):
    g = make_group(two_screens)
    g.set_state("handsfree")
    clicks = []
    g.clicked.connect(lambda: clicks.append(1))
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.mouseClick(g.bars[1], Qt.MouseButton.LeftButton)
    assert clicks == [1]
    for b in g.bars:
        qtbot.addWidget(b)


def test_idle_visibility_applies_to_all_bars(qtbot, two_screens):
    g = make_group(two_screens)
    g.set_idle_visible(False)
    assert all(b.idle_visible is False for b in g.bars)
    for b in g.bars:
        qtbot.addWidget(b)


def test_real_screens_work_without_a_stub(qtbot):
    g = FlowBarGroup("all")
    assert len(g.bars) == len(QGuiApplication.screens()) >= 1
    for b in g.bars:
        qtbot.addWidget(b)


def test_primary_mode_shows_only_on_the_main_screen(qtbot, two_screens, monkeypatch):
    import flow.ui.flowbar as fb

    monkeypatch.setattr(fb, "main_screen", lambda: two_screens[0])
    monkeypatch.setattr(fb, "screen_under_cursor", lambda: two_screens[1])  # must be ignored
    g = make_group(two_screens, "primary")
    g.set_state("recording")
    first, second = g.bars
    for b in g.bars:
        qtbot.addWidget(b)
    assert first.isVisible() and first.state == "recording" and not second.isVisible()
    g.set_mode("all")
    assert first.isVisible() and second.isVisible()
    g.set_mode("primary")
    assert first.isVisible() and not second.isVisible()


def test_bar_can_be_pinned_to_a_monitor_by_name(qtbot):
    from flow.ui.screens import screen_key

    screens = [FakeScreen(0, model="Display 24"), FakeScreen(1920, model="Acme G27")]
    assert screen_key(screens[1]) == "Acme G27"
    g = make_group(screens, "screen:Acme G27")
    g.set_state("recording")
    first, second = g.bars
    for b in g.bars:
        qtbot.addWidget(b)
    assert second.isVisible() and second.state == "recording" and not first.isVisible()
    g.set_mode("screen:Gone Monitor")  # unplugged: falls back to the main display
    assert not (first.isVisible() and second.isVisible())


# -- the bar stays put: Windows can hide, move or demote it while nothing is being dictated ------
def test_a_bar_that_windows_hid_comes_back(qtbot, two_screens):
    g = make_group(two_screens)
    for b in g.bars:
        qtbot.addWidget(b)
    first = g.bars[0]
    first.hide()  # what a monitor going to sleep and waking up can leave behind
    assert g.keep_shown() == [first]
    assert first.isVisible() and first.state == "idle"
    assert g.keep_shown() == []  # all fine now: nothing to repair


def test_a_bar_follows_its_monitor_when_the_monitor_changes_size(qtbot, two_screens):
    g = make_group(two_screens)
    for b in g.bars:
        qtbot.addWidget(b)
    two_screens[1].rect = QRect(1920, 0, 2560, 1400)  # resolution changed while idle
    g.keep_shown()
    bar = g.bars[1]
    assert abs(bar.geometry().center().x() - two_screens[1].rect.center().x()) <= 1
    assert bar.geometry().bottom() <= two_screens[1].rect.bottom() + 1


def test_bars_hidden_on_purpose_stay_hidden(qtbot, two_screens, monkeypatch):
    import flow.ui.flowbar as fb

    monkeypatch.setattr(fb, "screen_under_cursor", lambda: two_screens[1])
    g = make_group(two_screens, "active")
    for b in g.bars:
        qtbot.addWidget(b)
    g.keep_shown()
    assert not g.bars[0].isVisible() and g.bars[1].isVisible()


def test_the_check_does_not_interrupt_a_dictation(qtbot, two_screens):
    g = make_group(two_screens)
    for b in g.bars:
        qtbot.addWidget(b)
    g.set_state("recording")
    g.push_level(0.2)
    levels = list(g.bars[0]._levels)
    g.keep_shown()
    assert all(b.state == "recording" for b in g.bars)
    assert list(g.bars[0]._levels) == levels  # the wave is not reset


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows z-order")
def test_a_bar_that_lost_stay_on_top_gets_it_back():
    """Needs a real window handle, so it runs in a child process on the real Windows platform."""
    import os
    import subprocess
    import sys

    code = "\n".join([
        "import ctypes, sys",
        "from PySide6.QtWidgets import QApplication",
        "app = QApplication([])",
        "from flow.ui.flowbar import FlowBarGroup",
        "g = FlowBarGroup('primary')",
        "app.processEvents()",
        "bar = [b for b in g.bars if b.isVisible()][0]",
        "assert bar.is_on_top(), 'shown on top'",
        "assert g.keep_shown() == [], 'nothing to repair at first'",
        "u = ctypes.WinDLL('user32')",
        "u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p]"
        " + [ctypes.c_int] * 4 + [ctypes.c_uint]",
        "u.SetWindowPos(int(bar.winId()), ctypes.c_void_p(-2), 0, 0, 0, 0, 0x13)",
        "assert not bar.is_on_top(), 'demoted'",
        "assert g.keep_shown() == [bar], 'repaired'",
        "assert bar.is_on_top(), 'back on top'",
    ])
    env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                          timeout=60)
    assert done.returncode == 0, done.stderr[-800:]


# -- a bar that Windows still shows but whose picture is gone is rebuilt ------------------------
def _blank_group(two_screens, results):
    """A group whose on-screen check reports what ``results`` says, one answer per look."""
    g = make_group(two_screens)
    answers = iter(results)
    g.looks_drawn = lambda bar: next(answers, True)
    g.fullscreen_app = lambda: False
    return g


def test_a_bar_without_its_picture_is_repaired_step_by_step(qtbot, two_screens):
    g = _blank_group(two_screens, [False] * 20)
    g._bars = g._bars[:1]  # one monitor keeps the count simple
    first = g.bars[0]
    qtbot.addWidget(first)
    g.keep_shown()  # one blank look can be a moment of bad luck: nothing yet
    assert g.bars[0] is first and g.heals == []
    g.keep_shown()
    g.keep_shown()
    assert [h for h in g.heals] == ["repaint", "hide and show"]
    g.keep_shown()  # still blank: the window is rebuilt
    new = g.bars[0]
    qtbot.addWidget(new)
    assert new is not first and new.isVisible() and new.state == "idle"
    assert g.heals[-1] == "rebuilt"


def test_a_bar_that_is_drawn_is_left_alone(qtbot, two_screens):
    g = _blank_group(two_screens, [True] * 20)
    before = list(g.bars)
    for b in before:
        qtbot.addWidget(b)
    for _ in range(5):
        g.keep_shown()
    assert g.bars == before and g.heals == []


def test_a_blank_look_followed_by_a_good_one_starts_counting_again(qtbot, two_screens):
    g = _blank_group(two_screens, [False, True, False, True, False, True])
    g._bars = g._bars[:1]
    qtbot.addWidget(g.bars[0])
    for _ in range(3):
        g.keep_shown()
    assert g.heals == []


def test_no_picture_checks_during_a_dictation_or_a_full_screen_app(qtbot, two_screens):
    g = _blank_group(two_screens, [False] * 20)
    for b in g.bars:
        qtbot.addWidget(b)
    g.set_state("recording")  # a dark pill over a dark window is not a missing picture
    for _ in range(4):
        g.keep_shown()
    g.set_state("idle")
    g.fullscreen_app = lambda: True  # a game or a video covers the bar on purpose
    for _ in range(4):
        g.keep_shown()
    assert g.heals == []


def test_rebuilding_is_rate_limited(qtbot, two_screens):
    g = _blank_group(two_screens, [False] * 40)
    g._bars = g._bars[:1]
    for _ in range(12):
        g.keep_shown()
        for b in g.bars:
            qtbot.addWidget(b)
    assert g.heals.count("rebuilt") == 1  # at most one rebuild a minute


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="real windows and screen")
def test_a_blank_bar_on_real_windows_is_seen_and_rebuilt():
    """Runs on the real Windows platform in a child process: the bars are read back from the
    screen, one is made invisible the way Windows can lose it (cloaked), and the group repairs
    it."""
    import os
    import subprocess
    import sys

    code = "\n".join([
        "import ctypes, time",
        "from PySide6.QtWidgets import QApplication",
        "app = QApplication([])",
        "from flow.ui.flowbar import FlowBarGroup, FlowBar",
        "g = FlowBarGroup('primary')",
        "g.fullscreen_app = lambda: False",
        "def settle(s=0.6):",
        "    end = time.time() + s",
        "    while time.time() < end: app.processEvents()",
        "settle(1.0)",
        "bar = [b for b in g.bars if b.isVisible()][0]",
        "assert bar.pill_on_screen() is True, 'a fresh idle bar is seen on the screen'",
        "dwm = ctypes.WinDLL('dwmapi')",
        "on = ctypes.c_int(1)",
        "dwm.DwmSetWindowAttribute(int(bar.winId()), 13, ctypes.byref(on), 4)",
        "settle()",
        "if bar.pill_on_screen():",
        "    raise SystemExit(3)  # this desktop still shows cloaked windows in a screen grab",
        "for _ in range(5):",
        "    g.keep_shown(); settle()",
        "assert 'rebuilt' in g.heals, g.heals",
        "new = [b for b in g.bars if b.isVisible()][0]",
        "assert new is not bar and new.pill_on_screen() is True, 'the rebuilt bar is back'",
    ])
    env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                          timeout=90)
    if done.returncode == 3:
        # GitHub's Windows runners have no real display session: a cloaked window stays in the
        # screen grab, so a lost picture cannot be faked there. The repair steps themselves are
        # covered by the tests above; this one needs a real desktop.
        pytest.skip("cloaking a window does not hide it from screen grabs on this desktop")
    assert done.returncode == 0, done.stderr[-1200:]


def test_a_reading_that_stays_blank_after_rebuilds_backs_off(qtbot, two_screens):
    """A grey window behind the bar can make a drawn pill look blank. Rebuilding then fixes
    nothing, so each rebuild doubles the wait instead of rebuilding every minute forever."""
    g = _blank_group(two_screens, [False] * 400)
    g._bars = g._bars[:1]
    clock = [0.0]
    g._now = lambda: clock[0]
    for _ in range(60):  # an hour of looks, one a minute
        clock[0] += 61
        g.keep_shown()
        for b in g.bars:
            qtbot.addWidget(b)
    assert 3 <= g.heals.count("rebuilt") <= 7  # not ~15 (one per streak of four looks)


def test_a_good_reading_resets_the_rebuild_wait(qtbot, two_screens):
    g = _blank_group(two_screens, [False] * 4 + [True] + [False] * 4)
    g._bars = g._bars[:1]
    clock = [0.0]
    g._now = lambda: clock[0]
    for _ in range(9):
        clock[0] += 61
        g.keep_shown()
        for b in g.bars:
            qtbot.addWidget(b)
    assert g.heals.count("rebuilt") == 2


def test_active_mode_idle_bar_does_not_follow_the_pointer_around(qtbot, two_screens, monkeypatch):
    """While idle the pointer passing over another monitor must not leave a bar there too."""
    import flow.ui.flowbar as fb

    monkeypatch.setattr(fb, "screen_under_cursor", lambda: two_screens[0])
    g = make_group(two_screens, "active")
    for b in g.bars:
        qtbot.addWidget(b)
    g.set_state("recording")
    g.set_state("idle")
    assert g.bars[0].isVisible() and not g.bars[1].isVisible()
    monkeypatch.setattr(fb, "screen_under_cursor", lambda: two_screens[1])
    for _ in range(3):
        g.keep_shown()
    assert sum(b.isVisible() for b in g.bars) == 1


def test_a_good_screen_does_not_reset_another_screens_back_off(qtbot, two_screens):
    """Monitor A reads fine, monitor B always reads blank: B is still rebuilt rarely."""
    g = make_group(two_screens)
    g.fullscreen_app = lambda: False
    good = g.bars[0]
    g.looks_drawn = lambda bar: bar is good
    clock = [0.0]
    g._now = lambda: clock[0]
    for _ in range(60):  # two minutes of looks, one every 2 s
        clock[0] += 2
        g.keep_shown()
        for b in g.bars:
            qtbot.addWidget(b)
    assert g.heals.count("rebuilt") <= 2  # not one every 8 s
