import numpy as np

from flow.audio.capture import SAMPLE_RATE, Recorder


def feed(rec, n_blocks, value=0.1, block=800):
    for _ in range(n_blocks):
        rec._callback(np.full((block, 1), value, np.float32), block, None, None)


def test_preroll_is_bounded_and_prepended_on_start():
    rec = Recorder(preroll_s=0.5)
    feed(rec, 50)  # 2.5 s of idle audio
    assert rec._preroll_len <= int(0.5 * SAMPLE_RATE) + 800  # about half a second kept
    rec._recording = True  # what start() does, minus the real stream
    rec._chunks = list(rec._preroll)
    rec._preroll.clear()
    feed(rec, 5, value=0.5)
    audio = rec.snapshot()
    assert abs(len(audio) - (0.5 * SAMPLE_RATE + 5 * 800)) <= 800
    assert audio[-1] == np.float32(0.5) and audio[0] == np.float32(0.1)


def test_levels_reported_only_while_recording():
    levels = []
    rec = Recorder(on_level=levels.append)
    feed(rec, 10)
    assert levels == []  # idle: the UI must not be woken up
    rec._recording = True
    feed(rec, 3, value=0.2)
    assert len(levels) == 3 and abs(levels[0] - 0.2) < 1e-6


def test_gain_applied_and_clipped():
    rec = Recorder(gain=5.0)
    rec._recording = True
    feed(rec, 1, value=0.4)
    assert rec.snapshot().max() == 1.0  # 0.4 * 5 clipped to 1.0


def test_stop_without_start_returns_empty():
    assert Recorder().stop().size == 0


def test_speech_before_the_key_press_does_not_leak_in():
    from flow.audio.capture import select_preroll

    rng = np.random.default_rng(1)
    quiet = (0.002 * rng.standard_normal(4000)).astype(np.float32)
    voice = (0.2 * rng.standard_normal(4000)).astype(np.float32)
    said_earlier = np.concatenate([quiet, voice, quiet, quiet])
    assert select_preroll(said_earlier).size == 0
    still_speaking = np.concatenate([quiet, quiet, voice])  # speaking at the key press
    kept = select_preroll(still_speaking)
    assert 0 < kept.size <= int(0.3 * SAMPLE_RATE) and float(np.abs(kept[-1000:]).max()) > 0.05
    assert select_preroll(np.zeros(0, np.float32)).size == 0


def test_recorder_start_drops_earlier_speech_but_keeps_ongoing_speech():
    rec = Recorder(preroll_s=0.5)
    rng = np.random.default_rng(2)
    for chunk in np.split((0.2 * rng.standard_normal(4000)).astype(np.float32), 5):
        rec._preroll.append(chunk)
    for _ in range(5):  # then a pause before the key press
        rec._preroll.append((0.002 * rng.standard_normal(800)).astype(np.float32))
    rec._preroll_len = sum(len(c) for c in rec._preroll)
    rec.open = lambda: None
    rec.start()
    assert rec.snapshot().size == 0  # the earlier word is not part of this dictation


def test_a_far_voice_inside_the_cue_window_is_kept():
    """From across the desk a voice is quieter than any fixed level: compare it with the room."""
    from flow.audio.capture import blank_cue

    rng = np.random.default_rng(3)
    room = (0.0004 * rng.standard_normal(8000)).astype(np.float32)
    far_voice = (0.006 * rng.standard_normal(3200)).astype(np.float32)
    audio = np.concatenate([room, room[:1600].copy(), far_voice])
    blank_cue(audio, 8000, 4800)
    assert float(np.abs(audio[8000:9600]).max()) == 0.0  # the quiet part of the cue is muted
    assert float(np.sqrt(np.mean(audio[9700:12800] ** 2))) > 0.004  # the far voice is kept


def test_a_far_voice_at_the_key_press_keeps_its_pre_roll():
    from flow.audio.capture import select_preroll

    rng = np.random.default_rng(4)
    room = (0.0004 * rng.standard_normal(4000)).astype(np.float32)
    far_voice = (0.004 * rng.standard_normal(4000)).astype(np.float32)
    assert select_preroll(np.concatenate([room, room, far_voice])).size > 0
    assert select_preroll(np.concatenate([room, far_voice, room, room])).size == 0


def test_a_word_started_before_the_key_press_is_not_muted_by_the_cue():
    """The kept pre-roll is the start of the word itself: its level is not the room's level."""
    from flow.audio.capture import blank_cue

    rng = np.random.default_rng(5)
    room = (0.0004 * rng.standard_normal(1600)).astype(np.float32)
    voice = (0.004 * rng.standard_normal(4800 + 3200)).astype(np.float32)
    audio = np.concatenate([room, voice])  # pre-roll: a little room, then the far voice begins
    blank_cue(audio, 4800, 3200)
    assert float(np.sqrt(np.mean(audio[4800:8000] ** 2))) > 0.003  # the word goes on
