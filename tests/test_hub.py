import pytest

pytest.importorskip("PySide6")

from flow.store.db import Database  # noqa: E402
from flow.store.dictionary import DictionaryStore  # noqa: E402
from flow.store.settings_repo import SettingsRepo  # noqa: E402
from flow.store.snippets import SnippetStore  # noqa: E402
from flow.ui.hub.context import HubContext  # noqa: E402
from flow.ui.hub.dictionary_page import DictionaryPage  # noqa: E402
from flow.ui.hub.settings_page import SettingsPage  # noqa: E402
from flow.ui.hub.snippets_page import SnippetsPage  # noqa: E402
from flow.ui.hub.style_page import StylePage  # noqa: E402
from flow.ui.hub.window import PAGES, HubWindow  # noqa: E402


@pytest.fixture
def ctx():
    db = Database()
    return HubContext(DictionaryStore(db), SnippetStore(db), SettingsRepo(db))


def test_context_persists_and_announces(ctx, qtbot):
    with qtbot.waitSignal(ctx.settingsChanged) as sig:
        ctx.update(language="ar")
    assert sig.args[0].language == "ar"
    db_ctx = HubContext(ctx.dictionary, ctx.snippets, ctx.repo)  # reload from the same DB
    assert db_ctx.settings.language == "ar"


def test_hub_has_all_pages_and_hides_on_close(ctx, qtbot):
    hub = HubWindow(ctx)
    qtbot.addWidget(hub)
    assert [hub.nav.item(i).text() for i in range(hub.nav.count())] == PAGES
    hub.show_page("Dictionary")
    assert hub.stack.currentIndex() == PAGES.index("Dictionary")
    hub.close()
    assert not hub.isVisible()  # window hides, the app keeps running in the tray


def test_dictionary_page_add_search_star_delete(ctx, qtbot):
    page = DictionaryPage(ctx)
    qtbot.addWidget(page)
    page.add_entry("Kubernetes", "cuber nettys", True)
    page.add_entry("NASA")
    assert page.words() == ["Kubernetes", "NASA"]  # starred first
    page.search.setText("nas")
    assert page.words() == ["NASA"]
    page.search.setText("")
    page.toggle_star(1)  # star NASA
    assert ctx.dictionary.get("NASA").starred
    page.table.selectRow(0)
    page.delete_selected()
    assert page.words() == ["NASA"]  # Kubernetes (sorted first among the starred) was deleted


def test_snippets_page_add_and_delete(ctx, qtbot):
    page = SnippetsPage(ctx)
    qtbot.addWidget(page)
    page.add_snippet("my email", "me@example.com\nsecond line")
    assert page.triggers() == ["my email"]
    assert "↵" in page.table.item(0, 1).text()  # multi-line content previewed on one line
    page.table.selectRow(0)
    page.delete_selected()
    assert page.triggers() == []


def test_style_page_saves_choice_and_instructions(ctx, qtbot):
    page = StylePage(ctx)
    qtbot.addWidget(page)
    page.radios["formal"].setChecked(True)
    assert ctx.settings.style == "formal"
    page.custom.setPlainText("  Use British spelling.  ")
    page.save_instructions()
    assert ctx.settings.custom_instructions == "Use British spelling."


def test_settings_page_toggles_save(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    page.whisper_mode.setChecked(True)
    page.cleanup.setChecked(False)
    page.press_enter.setChecked(True)
    page.days.setValue(14)
    page.language.setCurrentIndex(page.language.findData("ar"))
    s = ctx.settings
    assert (s.whisper_mode, s.cleanup_enabled, s.press_enter) == (True, False, True)
    assert (s.history_days, s.language) == (14, "ar")


def test_settings_rejects_duplicate_shortcut(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    original = dict(ctx.settings.bindings)
    # hands-free tries to take push-to-talk's chord
    assert page.set_binding("hands_free", "Win+Ctrl") is False
    assert "already used" in page.shortcut_warning.text()
    assert ctx.settings.bindings == original
    assert page.chord_edits["hands_free"].text() == original["hands_free"]
    # Esc is reserved for cancel
    assert page.set_binding("fix_last", "esc") is False
    # a free chord is accepted and normalised
    assert page.set_binding("fix_last", "Control+Windows+G") is True
    assert ctx.settings.bindings["fix_last"] == "ctrl+win+g"
    assert page.shortcut_warning.text() == ""


def test_settings_reset_and_record_flow(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    with qtbot.waitSignal(ctx.captureRequested) as sig:
        page.record_buttons["command"].click()
    assert sig.args == ["command"]
    ctx.chordCaptured.emit("command", "ctrl+alt+k")
    assert ctx.settings.bindings["command"] == "ctrl+alt+k"
    page.reset_bindings()
    assert ctx.settings.bindings["command"] == "ctrl+win+alt"


def test_empty_shortcut_rejected(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    assert page.set_binding("fix_last", "  ") is False


def test_settings_page_needs_no_horizontal_scroll(ctx, qtbot):
    hub = HubWindow(ctx)
    qtbot.addWidget(hub)
    hub.show_page("Settings")
    qtbot.wait(100)
    page = hub.pages["Settings"]
    assert page.scroll.horizontalScrollBar().maximum() == 0


# -- phase 8 pages ----------------------------------------------------------------------------
from datetime import datetime  # noqa: E402

from flow.ui.hub.home_page import HomePage, format_time  # noqa: E402
from flow.ui.hub.insights_page import InsightsPage, format_duration  # noqa: E402
from flow.ui.hub.notes_page import NotesPage  # noqa: E402


def test_format_helpers():
    today = datetime(2026, 10, 15, 9, 5)
    assert format_time(today, today.date()) == "09:05"
    assert format_time(datetime(2026, 10, 14, 23, 59), today.date()) == "Oct 14, 23:59"
    assert [format_duration(x) for x in (45, 125, 3900)] == ["45s", "2m 05s", "1h 05m"]


def test_home_lists_history_and_actions(ctx, qtbot, monkeypatch):
    from PySide6.QtWidgets import QApplication

    page = HomePage(ctx)
    qtbot.addWidget(page)
    assert page.empty_note.isVisibleTo(page) and not page.copy_btn.isEnabled()
    first = ctx.history.add("um hello world", "Hello world.", "chrome.exe", audio_s=2)
    ctx.history.add("raw two", "مرحبا بك", "code.exe", "command")
    ctx.historyChanged.emit()
    assert page.table.rowCount() == 2
    assert page.table.item(0, 2).text().startswith("Command: ")  # newest first, kind labelled
    page.table.selectRow(1)
    assert page.selected_id() == first
    page.copy_selected()
    assert QApplication.clipboard().text() == "Hello world."
    ctx.rerun_cleanup = lambda raw: f"CLEANED: {raw}"
    assert page.rerun_selected() == "CLEANED: um hello world"
    assert ctx.history.get(first).final == "CLEANED: um hello world"
    page.search.setText("chrome")
    assert page.table.rowCount() == 1
    page.search.setText("")
    page.table.selectRow(0)
    page.delete_selected()
    assert page.table.rowCount() == 1


@pytest.mark.parametrize("kind", ["translate", "command", "snippet"])
def test_home_rerun_leaves_translations_and_commands_alone(ctx, qtbot, monkeypatch, kind):
    page = HomePage(ctx)
    qtbot.addWidget(page)
    told = []
    monkeypatch.setattr(page, "_tell", lambda text, title="": told.append(text))
    item = ctx.history.add("أريد موعدا يوم الأحد", "I want an appointment on Sunday.", kind=kind)
    ctx.historyChanged.emit()
    page.table.selectRow(0)
    assert page.rerun_selected() is None
    assert ctx.history.get(item).final == "I want an appointment on Sunday."
    assert told  # the user is told why nothing happened


def test_home_fix_a_word_across_punctuation(ctx, qtbot, monkeypatch):
    page = HomePage(ctx)
    qtbot.addWidget(page)
    item = ctx.history.add("send it to clawed code team", "Send it to Clawed. Code team.")
    ctx.historyChanged.emit()
    page.table.selectRow(0)
    monkeypatch.setattr(page, "_confirm_fix", lambda heard, correct: True)
    assert page.fix_selected("Claude Code") is True
    assert ctx.history.get(item).final == "Send it to Claude Code team."


def test_home_rerun_falls_back_to_rules(ctx, qtbot):
    page = HomePage(ctx)
    qtbot.addWidget(page)
    item = ctx.history.add("um so we should meet tomorrow", "old")
    ctx.historyChanged.emit()
    page.table.selectRow(0)
    assert page.rerun_selected() == "So we should meet tomorrow."
    assert ctx.history.get(item).final == "So we should meet tomorrow."


def test_insights_page_numbers(ctx, qtbot):
    ctx.history.add("r", " ".join(["w"] * 120), audio_s=60)
    page = InsightsPage(ctx)
    qtbot.addWidget(page)
    assert page.cards["words"].value.text() == "120"
    assert page.cards["wpm"].value.text() == "120"
    assert page.cards["streak"].value.text() == "1"
    page.show()
    qtbot.wait(50)
    assert not page.chart.grab().isNull()


def test_notes_page_autosave_switch_delete(ctx, qtbot):
    page = NotesPage(ctx)
    qtbot.addWidget(page)
    assert not page.editor.isEnabled()  # nothing yet
    page.new_note()
    page.editor.setPlainText("Shopping list\nmilk")
    page.flush()
    assert ctx.notes.list()[0].title == "Shopping list"
    assert page.listing.item(0).text() == "Shopping list"
    page.new_note()
    page.editor.setPlainText("Second note")
    saved = lambda: any(n.body == "Second note" for n in ctx.notes.list())  # noqa: E731
    qtbot.waitUntil(saved, timeout=2000)  # autosave fires after a short delay
    page.listing.setCurrentRow(1)
    assert page.editor.toPlainText() in ("Shopping list\nmilk", "Second note")
    count = len(ctx.notes.list())
    page.delete_note()
    assert len(ctx.notes.list()) == count - 1


def test_style_page_app_rules(ctx, qtbot):
    page = StylePage(ctx)
    qtbot.addWidget(page)
    assert page.add_app_rule("Code", "casual")
    assert ctx.settings.app_styles == {"code.exe": "casual"}
    assert page.rules.rowCount() == 1
    assert not page.add_app_rule("   ", "casual") and not page.add_app_rule("x", "bogus")
    page.rules.selectRow(0)
    page.remove_selected_rule()
    assert ctx.settings.app_styles == {}


def test_settings_clear_history(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    ctx.history.add("r", "text")
    with qtbot.waitSignal(ctx.historyChanged):
        page.clear_history(confirm=False)
    assert ctx.history.count() == 0


def test_dictionary_suggestions(ctx, qtbot):
    for text in ("I met Kubernetes staff.", "Then Kubernetes called.", "Also Kubernetes again."):
        ctx.history.add("r", text)
    page = DictionaryPage(ctx)
    qtbot.addWidget(page)
    assert page.suggestions.count() == 1 and "Kubernetes" in page.suggestions.item(0).text()
    page.suggestions.setCurrentRow(0)
    page.add_selected_suggestion()
    assert ctx.dictionary.get("Kubernetes") is not None
    assert page.suggestions.count() == 0  # no longer suggested once known


def test_auto_gain_setting_defaults_on_and_saves(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    assert ctx.settings.auto_gain is True and page.auto_gain.isChecked()
    page.auto_gain.setChecked(False)
    assert ctx.settings.auto_gain is False


def test_settings_search_narrows_the_page_and_chips_jump(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    page.resize(900, 650)
    page.show()
    titles = [t for t, _l, _p in page._sections]
    assert "Microphone" in titles and page.jump_bar.isVisible()
    page.search.setText("volume boost")
    shown = [t for t, label, _p in page._sections if label.isVisible()]
    assert shown == ["Microphone"] and not page.jump_bar.isVisible()
    page.search.setText("zzz nothing like this")
    assert page.no_match.isVisible()
    page.search.setText("")
    assert all(label.isVisible() for _t, label, _p in page._sections)
    assert not page.no_match.isVisible()
    _t, label, _p = page._sections[-1]
    page.jump_to(label)
    assert page.scroll.verticalScrollBar().value() > 0


def _wheel(widget, steps: int = -3) -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    pos = QPointF(widget.rect().center())
    event = QWheelEvent(
        pos,
        QPointF(widget.mapToGlobal(pos.toPoint())),
        QPoint(0, 0),
        QPoint(0, 120 * steps),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def test_the_mouse_wheel_scrolls_the_page_and_never_changes_a_setting(ctx, qtbot):
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QSlider

    hub = HubWindow(ctx)
    qtbot.addWidget(hub)
    hub.resize(900, 650)
    hub.show_page("Settings")
    qtbot.wait(50)
    page = hub.pages["Settings"]
    bar = page.scroll.verticalScrollBar()
    controls = (
        page.findChildren(QComboBox)
        + page.findChildren(QAbstractSpinBox)
        + page.findChildren(QSlider)
    )
    assert controls
    before_settings = ctx.settings
    for control in controls:
        value = control.currentIndex() if isinstance(control, QComboBox) else control.value()
        _wheel(control)
        after = control.currentIndex() if isinstance(control, QComboBox) else control.value()
        assert after == value, f"{type(control).__name__} changed under the wheel"
    assert ctx.settings == before_settings
    assert bar.value() > 0  # the page moved instead


def test_the_microphone_section_shows_how_to_speak_from_a_distance(ctx, qtbot):
    from PySide6.QtCore import Qt

    from flow.ui import theme

    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    fig = page.mic_figure
    assert "30 dB" in page.distance_note.text()
    assert fig.pose == "desk" and not fig.current_art().isNull()
    assert fig.accessibleName()  # described for screen readers
    # the chips, a click on the drawing and the arrow keys all change what it shows
    page.pose_chips["laptop"].click()
    assert fig.pose == "laptop" and "laptop" in page.pose_note.text().lower()
    qtbot.mouseClick(fig, Qt.MouseButton.LeftButton)
    assert fig.pose == "desk" and page.pose_chips["desk"].isChecked()
    qtbot.keyClick(fig, Qt.Key.Key_Right)
    assert fig.pose == "aimed" and page.pose_chips["aimed"].isChecked()
    try:
        theme.force_palette(theme.DARK)
        fig.refresh()
        dark_key = fig.current_art().cacheKey()
        theme.force_palette(theme.LIGHT)
        fig.refresh()
        assert fig.current_art().cacheKey() != dark_key  # follows the theme
    finally:
        theme.force_palette(None)


def test_home_shortcuts_play_a_story_of_how_each_one_works(ctx, qtbot):
    from PySide6.QtCore import Qt

    from flow.ui.kit import STORIES

    page = HomePage(ctx)
    qtbot.addWidget(page)
    player = page.story
    assert player.story == "idle" and not player.current_art().isNull()
    # clicking a shortcut plays its story from the first step, with the user's own keys
    qtbot.mouseClick(page.story_rows["hands_free"], Qt.MouseButton.LeftButton)
    assert (player.story, player.step) == ("hands", 0)
    assert page.story_rows["hands_free"].property("selected") is True
    assert "Ctrl" in page.story_caption.text() and "Space" in page.story_caption.text()
    assert page.story_count.text() == f"1 / {len(STORIES['hands'])}"
    for _ in range(10):  # the steps advance on a timer and stop on the last one
        player.advance()
    assert player.step == len(STORIES["hands"]) - 1 and not player.playing
    # the arrow keys step through it by hand
    qtbot.keyClick(player, Qt.Key.Key_Left)
    assert player.step == len(STORIES["hands"]) - 2
    # a changed shortcut shows up in the caption
    bindings = dict(ctx.settings.bindings)
    bindings["push_to_talk"] = "ctrl+shift"
    ctx.update(bindings=bindings)
    qtbot.mouseClick(page.story_rows["push_to_talk"], Qt.MouseButton.LeftButton)
    assert "Shift" in page.story_caption.text()


def test_resting_the_pointer_on_a_shortcut_previews_its_story(ctx, qtbot):
    page = HomePage(ctx)
    qtbot.addWidget(page)
    page.show()
    row = page.story_rows["command"]
    row.hovered.emit()
    assert page.story.story == "idle"  # passing over a row does nothing yet
    qtbot.waitUntil(lambda: page.story.story == "command", timeout=1000)
    page.story_rows["push_to_talk"].hovered.emit()
    page.story_rows["push_to_talk"].left.emit()  # moved on before the delay: no change
    qtbot.wait(400)
    assert page.story.story == "command"


def test_settings_choose_the_translation_language(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    assert page.translate_to.currentData() == "en"  # English by default
    page.translate_to.setCurrentIndex(page.translate_to.findData("ar"))
    assert ctx.settings.translate_to == "ar"
    assert "translate" in page.chord_edits  # its shortcut can be changed like the others


def test_home_fix_a_word_corrects_the_dictation_and_remembers_it(ctx, qtbot, monkeypatch):
    page = HomePage(ctx)
    qtbot.addWidget(page)
    item = ctx.history.add("the design looks implacable now", "The design looks implacable now.")
    ctx.historyChanged.emit()
    page.table.selectRow(0)
    asked = []
    monkeypatch.setattr(
        page, "_confirm_fix", lambda heard, correct: asked.append((heard, correct)) or True
    )
    assert page.fix_selected("impeccable") is True
    assert asked == [("implacable", "impeccable")]  # you see the pair before anything changes
    assert ctx.history.get(item).final == "The design looks impeccable now."
    entry = next(e for e in ctx.dictionary.list() if e.written == "impeccable")
    assert entry.spoken == "implacable" and not entry.auto


def test_home_fix_a_word_changes_nothing_when_declined_or_not_found(ctx, qtbot, monkeypatch):
    page = HomePage(ctx)
    qtbot.addWidget(page)
    item = ctx.history.add("open the second file", "Open the second file.")
    ctx.historyChanged.emit()
    page.table.selectRow(0)
    monkeypatch.setattr(page, "_confirm_fix", lambda heard, correct: False)
    monkeypatch.setattr(page, "_tell", lambda text, title="": None)
    assert page.fix_selected("third") is False  # declined
    assert page.fix_selected("Open") is False  # already written that way
    assert ctx.history.get(item).final == "Open the second file."
    assert ctx.dictionary.list() == []


def test_settings_page_picks_any_language_pair(ctx, qtbot):
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    page.language.setCurrentIndex(page.language.findData("ar"))
    assert ctx.settings.language == "ar"
    page.main_language.setCurrentIndex(page.main_language.findData("fr"))
    page.second_language.setCurrentIndex(page.second_language.findData("de"))
    s = ctx.settings
    assert (s.main_language, s.second_language) == ("fr", "de")
    assert s.language == "auto"  # Arabic is no longer one of the two
    assert [page.language.itemData(i) for i in range(page.language.count())] == ["auto", "fr", "de"]
    page.language.setCurrentIndex(page.language.findData("de"))
    assert ctx.settings.language == "de"
    # one language only: the "which wins" choice has nothing to decide and is hidden
    page.second_language.setCurrentIndex(0)
    assert ctx.settings.language_pair() == ("fr",) and ctx.settings.language == "auto"
    assert page.language_row.isHidden()
    # picking the main language again as the second one means one language
    page.second_language.setCurrentIndex(page.second_language.findData("fr"))
    assert ctx.settings.language_pair() == ("fr",) and page.second_language.currentIndex() == 0
