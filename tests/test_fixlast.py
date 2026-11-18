from flow.fixlast import suggest_fix


def test_multiword_spoken_form_to_name():
    s = suggest_fix("I joined the cuber nettys bootcamp last year.", "Kubernetes")
    assert (s.heard, s.correct) == ("cuber nettys", "Kubernetes")
    assert s.spoken == "cuber nettys"


def test_single_word_misrecognition():
    s = suggest_fix("We use pie game for the demo.", "Pygame")
    assert s is not None and s.correct == "Pygame"
    assert s.heard in ("pie game", "pie", "game")


def test_case_only_fix_has_no_spoken_form():
    s = suggest_fix("we use pygame for the demo", "Pygame")
    assert s.heard == "pygame" and s.spoken is None


def test_already_correct_returns_none():
    assert suggest_fix("I joined Kubernetes last year.", "Kubernetes") is None


def test_unrelated_or_too_long_returns_none():
    assert suggest_fix("hello there", "Zzzzzzzz") is None
    assert suggest_fix("hello there", "a b c d e") is None
    assert suggest_fix("hello there", "   ") is None
    assert suggest_fix("", "word") is None


def test_arabic_correction():
    s = suggest_fix("انا رايح لجامعة الملك سعود بكرة", "جامعة")
    assert s is not None and s.correct == "جامعة"


def test_punctuation_is_ignored():
    s = suggest_fix("Meet me at the cuber nettys, please.", "Kubernetes.")
    assert s.correct == "Kubernetes" and s.heard == "cuber nettys"


# -- fixing a word in a saved dictation ------------------------------------------------------
def test_apply_fix_swaps_only_the_misheard_word():
    from flow.fixlast import FixSuggestion, apply_fix

    fix = FixSuggestion("implacable", "impeccable")
    assert apply_fix("The layout looks implacable now.", fix) == "The layout looks impeccable now."
    # whole words only, and only the first time it appears
    fix = FixSuggestion("slight", "slide")
    assert apply_fix("A slightly slight change, slight.", fix) == "A slightly slide change, slight."
    assert apply_fix("Nothing to change here.", fix) == "Nothing to change here."


def test_apply_fix_works_on_a_span_and_ignores_case():
    from flow.fixlast import FixSuggestion, apply_fix

    fix = FixSuggestion("bit staffing", "bit stuffing")
    assert apply_fix("Explain Bit staffing again.", fix) == "Explain bit stuffing again."
