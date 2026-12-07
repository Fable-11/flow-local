import json
from pathlib import Path

import pytest

from flow.cleanup.rules import ENTER, NL, RuleOptions, apply_post, apply_pre, clean_rules

CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "cleanup" / "rule_cases.json").read_text("utf-8")
)


def test_fixture_set_is_big_enough_and_multilingual():
    assert len(CASES) >= 30
    assert {c["lang"] for c in CASES} == {"en", "ar", "mixed"}
    assert len({c["id"] for c in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_rule_cleanup(case):
    assert clean_rules(case["input"]) == case["expected"]


def test_press_enter_experimental_toggle():
    opts = RuleOptions(press_enter=True)
    pre = apply_pre("send message press enter", opts)
    assert ENTER in pre
    assert apply_post(pre, opts) == "Send message"


def test_sentinels_roundtrip_through_pre_post():
    pre = apply_pre("one new line two")
    assert NL in pre
    assert apply_post(pre).startswith("One\nTwo")


def test_options_can_disable_rules():
    opts = RuleOptions(remove_fillers=False, self_corrections=False, final_period=False)
    assert clean_rules("um meet at 3, no wait, 4", opts) == "Um meet at 3, no wait, 4"


def test_idempotent_on_clean_text():
    text = "This is already clean, with punctuation."
    assert clean_rules(text) == text


def test_empty_and_whitespace():
    assert clean_rules("") == ""
    assert clean_rules("   ") == ""


def test_a_trailing_hesitation_is_removed():
    assert clean_rules("Where do you think we should, uh...") == "Where do you think we should."
    assert clean_rules("so we go there uh") == "So we go there."
    assert clean_rules("I think, um, we should go") == "I think we should go."


def test_a_hesitation_with_dots_mid_sentence_does_not_split_it():
    assert clean_rules("the price is uh... ten dollars") == "The price is ten dollars."
    assert clean_rules("I was going to uh... go to the store") == "I was going to go to the store."
    assert clean_rules("I think, um... maybe") == "I think maybe."
    assert clean_rules("I was thinking, uh... Let's go.") == "I was thinking. Let's go."


def test_a_capitalised_um_before_a_name_is_not_a_filler():
    assert clean_rules("we heard Um Kulthum all night") == "We heard Um Kulthum all night."
    assert clean_rules("Um I think we should go") == "I think we should go."  # still a hesitation
    assert clean_rules("Um, Karim is late") == "Karim is late."  # the comma marks the pause
    assert clean_rules("that is it, huh") == "That is it, huh."  # not a filler at all


def test_first_and_second_that_describe_something_are_not_a_list():
    # "the first chapter" is an adjective, not a spoken list marker
    text = "I liked the first chapter, the second chapter and the third chapter"
    assert clean_rules(text) == text[0].upper() + text[1:] + "."
    text = "the kids painted the first wall, my second brush broke, then a third coat dried"
    assert clean_rules(text) == text[0].upper() + text[1:] + "."


def test_talking_about_the_words_is_not_a_list():
    assert clean_rules("the teacher wrote first and second on the board in red chalk") == (
        "The teacher wrote first and second on the board in red chalk."
    )


def test_two_steps_stay_a_sentence():
    assert clean_rules("first we eat, second we sleep") == "First we eat, second we sleep."


def test_three_spoken_items_still_make_a_list():
    assert clean_rules("my tasks are first buy milk second call mom third finish the report") == (
        "My tasks are\n1. Buy milk\n2. Call mom\n3. Finish the report"
    )



def test_a_pause_written_as_dots_is_kept_and_does_not_start_a_new_sentence():
    # "..." became "." and the next word a capital: "the. The machine", a sentence nobody said
    assert clean_rules("I was thinking... maybe tomorrow") == "I was thinking... maybe tomorrow."
    text = "we could try the... the garden later"
    assert clean_rules(text) == "We could try the... the garden later."
    assert clean_rules("so we wait for... Monday then") == "So we wait for... Monday then."


def test_doubled_marks_are_still_tidied():
    assert clean_rules("are you sure?? yes!!") == "Are you sure? Yes!"
    assert clean_rules("that is the end..") == "That is the end."
    assert clean_rules("wait.... what now") == "Wait... what now."
