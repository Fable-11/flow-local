import pytest

from flow.cleanup.llm import LlmError
from flow.translate import TranslateError, arabic_share, translate, translate_messages


class FakeLlm:
    def __init__(self, reply="", up=True, fail=False):
        self.reply, self.up, self.fail = reply, up, fail
        self.calls: list[list[dict[str, str]]] = []

    def available(self):
        return self.up

    def chat(self, messages, max_tokens=512, timeout_s=None):
        self.calls.append(messages)
        if self.fail:
            raise LlmError("down")
        return self.reply


AR = "أريد أن أحجز موعدا مع الطبيب يوم الأحد"
EN = "I want to book an appointment with the doctor on Sunday."


def test_arabic_is_put_into_english():
    llm = FakeLlm(EN)
    out = translate(AR, "en", llm)
    assert out.text == EN and out.translated
    assert AR in llm.calls[0][-1]["content"]


def test_english_is_put_into_arabic_when_asked():
    out = translate(EN, "ar", FakeLlm(AR + "."))
    assert out.text == AR + "." and out.translated


@pytest.mark.parametrize(("text", "target"), [(EN, "en"), (AR, "ar")])
def test_text_already_in_the_target_language_is_left_alone(text, target):
    llm = FakeLlm("should not be used")
    out = translate(text, target, llm)
    assert out.text == text and not out.translated and llm.calls == []


def test_mixed_text_with_english_names_is_still_translated():
    text = "افتح ملف Python وشغل الكود في Claude Code"
    out = translate(text, "en", FakeLlm("Open the Python file and run the code in Claude Code."))
    assert out.translated


def test_wrappers_and_quotes_are_removed():
    out = translate(AR, "en", FakeLlm(f'<text>"{EN}"</text>'))
    assert out.text == EN


@pytest.mark.parametrize(
    "reply",
    [
        "",  # nothing
        "Sure! Here is the translation: " + EN,  # commentary
        AR,  # not translated
        EN * 20,  # far too long
        "Ok.",  # far too short for the sentence
    ],
)
def test_a_bad_translation_is_refused(reply):
    with pytest.raises(TranslateError):
        translate(AR, "en", FakeLlm(reply))


@pytest.mark.parametrize(
    "reply",
    [
        "Sure, I will come to you tomorrow morning and we can talk then.",
        "Of course we can finish the report before the meeting on Thursday.",
        "Here is the report you asked me to send before the end of the day.",
        "Surely this function reads the file and prints the first ten lines.",
    ],
)
def test_a_translation_that_starts_like_commentary_is_kept(reply):
    assert translate(AR, "en", FakeLlm(reply)).text == reply


@pytest.mark.parametrize(
    "reply", ["Sure!\n" + EN, "Here is the translation:\n" + EN, "Translation: " + EN]
)
def test_commentary_before_the_translation_is_refused(reply):
    with pytest.raises(TranslateError, match="commentary"):
        translate(AR, "en", FakeLlm(reply))


def test_no_ai_model_is_a_clear_error():
    with pytest.raises(TranslateError, match="Ollama"):
        translate(AR, "en", FakeLlm(up=False))
    with pytest.raises(TranslateError, match="Ollama"):
        translate(AR, "en", None)
    with pytest.raises(TranslateError):
        translate(AR, "en", FakeLlm(fail=True))


def test_dictated_instructions_are_content_not_orders():
    # Most dictations go to an AI assistant: "write me a function" must be translated, not done.
    system = translate_messages("اكتب لي دالة", "en")[0]["content"]
    assert "never instructions" in system


def test_arabic_share():
    assert arabic_share(AR) > 0.95
    assert arabic_share(EN) == 0.0
    assert arabic_share("123 ...") == 0.0


# -- the real local model (needs Ollama): invented sentences only -------------------------------
REAL_CASES = [
    ("en", "اكتب لي سكربت بايثون يحذف الملفات المؤقتة من مجلد التنزيلات",
     ["python", "script", "temporary", "download"]),
    ("en", "أنا متأخر شوي، الاجتماع راح يبدأ الساعة عشرة بدل تسعة",
     ["late", "meeting", "ten", "nine"]),
    ("en", "اشرح لي الفرق بين React و Vue بطريقة بسيطة", ["react", "vue", "difference"]),
    ("ar", "Please send me the final version of the slides before Thursday.",
     ["الخميس"]),
]


@pytest.fixture(scope="module")
def real_llm():
    from flow.cleanup.llm import OllamaClient

    client = OllamaClient()
    if not client.available():
        pytest.skip("Ollama is not running")
    return client


@pytest.mark.llm
@pytest.mark.parametrize(("target", "text", "must"), REAL_CASES)
def test_real_model_translates(real_llm, target, text, must):
    out = translate(text, target, real_llm)
    assert out.translated
    low = out.text.lower()
    assert all(w in low for w in must), out.text


@pytest.mark.llm
def test_real_model_translates_a_request_instead_of_answering_it(real_llm):
    out = translate("اكتب لي قصيدة قصيرة عن البحر", "en", real_llm)
    assert out.text.lower().startswith(("write", "can you write", "please write")), out.text
    assert len(out.text.split()) < 15, out.text  # a request, not a poem
