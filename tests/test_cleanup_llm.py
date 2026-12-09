import difflib
import json
from pathlib import Path

import pytest

from fake_ollama import FakeServer
from flow.cleanup.llm import LlmError, OllamaClient
from flow.cleanup.pipeline import CleanupPipeline, validate_llm_output
from flow.cleanup.prompts import PromptContext, app_hint, cleanup_messages, system_prompt
from flow.cleanup.rules import NL


@pytest.fixture
def server():
    s = FakeServer()
    yield s
    s.close()


def test_client_rejects_non_local_host():
    with pytest.raises(ValueError):
        OllamaClient(host="http://example.com:11434")


def test_client_available_and_chat(server):
    c = OllamaClient(host=server.url)
    assert c.available()
    assert c.chat([{"role": "user", "content": "hi"}]) == "Hello world."
    assert server.last_payload["options"]["temperature"] == 0
    assert server.last_payload["keep_alive"] == "30m"


def test_client_falls_back_to_small_model():
    s = FakeServer(models=("qwen2.5:3b",))
    try:
        c = OllamaClient(host=s.url)
        c.chat([{"role": "user", "content": "hi"}])
        assert s.last_payload["model"] == "qwen2.5:3b"
    finally:
        s.close()


def test_client_down_is_graceful():
    c = OllamaClient(host="http://127.0.0.1:1")
    assert not c.available()
    with pytest.raises(LlmError):
        c.chat([{"role": "user", "content": "hi"}])


def test_pipeline_uses_llm_output(server):
    server.reply = "I want to ask about the budget."
    p = CleanupPipeline(OllamaClient(host=server.url))
    r = p.clean("um I want to I want to ask about the budget")
    assert r.used_llm
    assert r.text == "I want to ask about the budget."


def test_pipeline_rejects_answers(server):
    server.reply = "The capital of France is Paris, a city known for the Eiffel Tower."
    p = CleanupPipeline(OllamaClient(host=server.url))
    r = p.clean("what is the capital of france please tell me")
    assert not r.used_llm
    assert "rejected" in r.note
    assert r.text == "What is the capital of france please tell me."


def test_pipeline_rejects_translation(server):
    server.reply = "I am going to the market tomorrow morning."
    p = CleanupPipeline(OllamaClient(host=server.url))
    r = p.clean("انا رايح السوق بكرة الصبح ان شاء الله")
    assert not r.used_llm


def test_pipeline_timeout_falls_back_to_rules():
    s = FakeServer(delay=1.0)
    try:
        p = CleanupPipeline(OllamaClient(host=s.url, timeout_s=0.2))
        r = p.clean("um so we should meet tomorrow at noon")
        assert not r.used_llm
        assert r.text == "So we should meet tomorrow at noon."
    finally:
        s.close()


def test_pipeline_llm_down_and_off():
    down = CleanupPipeline(OllamaClient(host="http://127.0.0.1:1"))
    assert down.clean("um so we should meet tomorrow").text == "So we should meet tomorrow."
    off = CleanupPipeline(None, use_llm=False)
    assert off.clean("uh hello there my friend").note == "llm off"


def test_pipeline_skips_llm_for_short_text(server):
    p = CleanupPipeline(OllamaClient(host=server.url))
    r = p.clean("hello there")
    assert not r.used_llm and server.last_payload is None


def test_pipeline_preserves_sentinels(server):
    p = CleanupPipeline(OllamaClient(host=server.url))
    server.reply = f"Dear John {NL} I hope you are well today."
    r = p.clean("dear John new line I hope you are well today")
    assert r.used_llm and r.text == "Dear John\nI hope you are well today."
    server.reply = "Dear John, I hope you are well today."  # dropped the marker
    r = p.clean("dear John new line I hope you are well today")
    assert not r.used_llm and r.text == "Dear John\nI hope you are well today."


def test_llm_output_that_drops_a_greeting_is_rejected():
    """Reported bug: 'Hello? Can you hear me?' came out as 'Can you hear me?'."""
    assert validate_llm_output("Hello? Can you hear me?", "Can you hear me?") == "dropped 'hello'"
    assert validate_llm_output("hello can you hear me", "Hello, can you hear me?") is None
    assert validate_llm_output("thanks so much see you", "See you.") == "dropped 'thanks'"
    assert validate_llm_output("مرحبا كيف حالك", "كيف حالك؟") is not None  # Arabic greeting too


def test_greeting_may_go_when_the_speaker_corrected_themselves():
    source = "hi no wait hello there my friend"
    assert validate_llm_output(source, "Hello there, my friend.") is None


def test_pipeline_falls_back_to_rules_when_the_model_drops_hello(server):
    server.reply = "Can you hear me?"
    p = CleanupPipeline(OllamaClient(host=server.url))
    r = p.clean("hello can you hear me right now")
    assert not r.used_llm and "dropped" in r.note
    assert r.text == "Hello can you hear me right now."  # nothing lost; rules only


def test_validate_llm_output_cases():
    assert validate_llm_output("hello there my friend", "Hello there, my friend.") is None
    assert validate_llm_output("hello there", "Sure! Here is the text: hello there") == "preamble"
    assert validate_llm_output("hello there", "") == "empty output"


def test_prompt_contains_glossary_style_and_context():
    ctx = PromptContext(
        style="formal",
        app_process="WhatsApp.exe",
        glossary=["Kubernetes", "NASA"],
        custom_instructions="Use British spelling.",
    )
    sp = system_prompt(ctx)
    for needle in ("Kubernetes", "formal", "chat app", "British spelling", "NEVER answer"):
        assert needle in sp
    msgs = cleanup_messages("hello", ctx)
    assert msgs[0]["role"] == "system"
    assert msgs[-1]["content"] == "<transcript>hello</transcript>"


def test_app_hints():
    assert "email" in app_hint("OUTLOOK.EXE")
    assert "code editor" in app_hint("Code.exe")
    assert app_hint("notepad.exe") == ""


# -- real Ollama (run with: pytest -m llm) ---------------------------------------------------
LLM_CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "cleanup" / "llm_cases.json").read_text("utf-8")
)


@pytest.fixture(scope="module")
def real_pipeline():
    client = OllamaClient()
    if not client.available() or client.resolve_model() is None:
        pytest.skip("Ollama not running or no model installed")
    client.warm_up()
    return CleanupPipeline(client)


@pytest.mark.llm
@pytest.mark.parametrize("case", LLM_CASES, ids=[c["id"] for c in LLM_CASES])
def test_real_llm_cleanup(real_pipeline, case):
    ctx = PromptContext(glossary=["faster-whisper", "Pygame"])
    result = real_pipeline.clean(case["input"], ctx)
    ratio = difflib.SequenceMatcher(None, result.text, case["expected"]).ratio()
    detail = f"{result.text!r} (llm={result.used_llm}, {result.note}) vs {case['expected']!r}"
    assert ratio >= 0.8, detail


def test_a_rewrite_that_adds_new_words_is_rejected():
    source = "i want the report finished by friday and the budget sheet sent to the team"
    tidy = "I want the report finished by Friday and the budget sheet sent to the team."
    assert validate_llm_output(source, tidy) is None
    invented = (
        "I want the full report finished by Friday, covering every detail, "
        "and the budget sheet sent to the team."
    )
    assert validate_llm_output(source, invented) == "added words that were not said"


def test_a_cut_off_sentence_is_not_finished_by_the_model():
    source = "we should move the meeting to tuesday because the room is taken and i don't"
    start = "We should move the meeting to Tuesday because the room is taken, and I don't"
    assert validate_llm_output(source, start + " have the key.") == (
        "finished a sentence that was cut off"
    )
    assert validate_llm_output(source, start + ".") is None


def test_ordinary_tidying_is_still_accepted():
    source = "the first item was one and the second item cost two dollars each"
    out = "The first item was 1, and the second item cost 2 dollars each."
    assert validate_llm_output(source, out) is None
    assert validate_llm_output("she give me three books and I read them",
                               "She gave me three books, and I read them.") is None


def test_a_rewrite_that_moves_the_clauses_around_is_rejected():
    source = (
        "please put the blue folders on the top shelf and send only the red reports "
        "to the finance team before lunch"
    )
    tidy = (
        "Please put the blue folders on the top shelf, and send only the red reports "
        "to the finance team before lunch."
    )
    assert validate_llm_output(source, tidy) is None
    moved = (
        "Before lunch, send the finance team the blue folders, and put only the red reports "
        "on the top shelf, please."
    )
    assert validate_llm_output(source, moved) == "moved the words around"


def test_word_order_is_not_judged_on_short_text_or_after_a_correction():
    assert validate_llm_output("tomorrow we meet at noon", "We meet at noon tomorrow.") is None
    fixed = "send the long report to the whole sales team on monday no wait send it on tuesday"
    out = "Send the long report to the whole sales team on Tuesday."
    assert validate_llm_output(fixed, out) is None


def test_a_list_that_was_not_dictated_is_rejected():
    source = "we need to check the logs then restart the server and then tell the team about it"
    out = "We need to:\n1. Check the logs\n2. Restart the server\n3. Tell the team about it"
    assert validate_llm_output(source, out) == "made a list that was not dictated"


def test_a_dictated_list_may_be_formatted():
    source = "shopping list first eggs second bread and third some cheese"
    out = "Shopping list:\n1. Eggs\n2. Bread\n3. Some cheese"
    assert validate_llm_output(source, out) is None



def test_a_cleanup_that_swaps_who_is_speaking_is_rejected():
    reason = "swapped who is speaking or spoken to"
    cases = [
        (
            "please use any tool I have to write the weekly summary",
            "Please use any tool you have to write the weekly summary.",
        ),
        (
            "ask him to send the files before the meeting starts",
            "Ask me to send the files before the meeting starts.",
        ),
    ]
    for source, out in cases:
        assert validate_llm_output(source, out) == reason, source


def test_grammar_fixes_that_touch_pronouns_are_kept():
    ok = [
        (
            "can explain the third chart in a few words",
            "Can you explain the third chart in a few words?",
        ),
        (
            "the two charts look messy can you merge it into one table",
            "The two charts look messy. Can you merge them into one table?",
        ),
        (
            "I I want to finish the report before lunch today",
            "I want to finish the report before lunch today.",
        ),
    ]
    for source, out in ok:
        assert validate_llm_output(source, out) is None, source


# -- a dropped "not" or "never" turns the meaning around --------------------------------------
NEGATION_DROPPED = "dropped a not or never"


@pytest.mark.parametrize(
    ("source", "out"),
    [
        ("i do not want you to change the second file", "I do want you to change the second file."),
        ("you should never push the main branch without asking me",
         "You should push the main branch without asking me."),
        ("it is not working when i click the button", "It is working when I click the button."),
        ("i don't think we need this function anymore", "I think we need this function anymore."),
        ("how does the layout look not write me a long summary", "How does the layout look?"),
        ("انا ما ابغى اغير الملف الثاني", "انا ابغى اغير الملف الثاني"),
        ("هذا الحل لا يعمل على الويندوز", "هذا الحل يعمل على الويندوز"),
    ],
)
def test_a_cleanup_that_drops_a_negation_is_rejected(source, out):
    assert validate_llm_output(source, out) == NEGATION_DROPPED


@pytest.mark.parametrize(
    ("source", "out"),
    [
        ("i do not want you to change the second file",
         "I don't want you to change the second file."),
        ("we can not use the old version", "We cannot use the old version."),
        ("i don't want the red one", "I do not want the red one."),
        ("the blue button is not not a problem", "The blue button is not a problem."),  # a stutter
        ("is the file missing or is it in another folder or not",
         "Is the file missing, or is it in another folder?"),
        ("i don't i mean i do want the green one", "I do want the green one."),  # a correction
        ("i like swimming with my brother not swimming i mean running",
         "I like running with my brother."),
        ("it never works on monday", "It never works on Monday."),
        # an opening "no" keeps counting when the cleanup adds a comma after it
        ("no I don't think we should go there today",
         "No, I don't think we should go there today."),
        ("no we can't do that", "No, we can't do that."),
        ("okay. no we should wait", "Okay. No. We should wait."),
        # spoken self-corrections without "I mean"
        ("we use office 2019, no, office 2021 on every lab machine",
         "We use Office 2021 on every lab machine."),
        ("open the slide fifteen, not fifteen, sixteen and read it",
         "Open slide sixteen and read it."),
        ("show me the nested loop, well not nested, a single loop example",
         "Show me a single loop example."),
    ],
)
def test_negations_that_are_kept_or_rightly_removed_pass(source, out):
    assert validate_llm_output(source, out) is None


def test_not_before_a_small_word_is_still_a_negation():
    source = "give me a quiz with a short answer and not a long essay this time"
    assert validate_llm_output(source, "Give me a quiz with a short answer this time.") == (
        NEGATION_DROPPED
    )


# -- the speech model has first claim on video memory -----------------------------------------
def test_release_frees_the_ai_model_from_video_memory(server):
    c = OllamaClient(host=server.url)
    assert c.release() is True
    assert server.last_path == "/api/generate"
    assert server.last_payload == {"model": "qwen2.5:7b-instruct", "keep_alive": 0}
    assert server.loaded == []


def test_release_does_nothing_when_the_model_is_not_loaded(server):
    server.loaded = []
    c = OllamaClient(host=server.url)
    assert c.release() is False
    assert server.last_payload is None


def test_release_never_fails_when_ollama_is_down():
    assert OllamaClient(host="http://127.0.0.1:1").release() is False



def test_a_paused_model_is_not_woken_again(server, monkeypatch):
    """After stepping out for a full video card, the model stays out for a while instead of being
    reloaded after every dictation (load, release, load...)."""
    import flow.cleanup.llm as llm_mod

    clock = [1000.0]
    monkeypatch.setattr(llm_mod.time, "monotonic", lambda: clock[0])
    c = OllamaClient(host=server.url)
    c.pause(600)
    assert c.paused
    server.last_payload = None
    c.warm_in_background()
    assert server.last_payload is None  # no load request while paused
    clock[0] += 601
    assert not c.paused
