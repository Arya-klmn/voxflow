"""Language registry verified against the real faster-whisper tables; romanization; translation service logic."""
import asyncio

import pytest

from app.config import get_settings
from app.services import languages, transliteration
from app.services.translation import TranslationUnavailable, Translator, split_sentences
from fakes import FakeTranslationBackend


def test_whisper_support_flags_match_the_installed_whisper_tokenizer():
    from faster_whisper.tokenizer import _LANGUAGE_CODES

    for lang in languages.LANGUAGES:
        assert lang.stt == (lang.code in _LANGUAGE_CODES), lang.code
    assert not languages.get("or").stt  # Odia is not supported by Whisper


def test_all_thirteen_required_languages_present_with_native_labels():
    assert [l.code for l in languages.LANGUAGES] == list("en te hi ta kn ml bn mr gu pa ur or as".split())
    assert languages.get("te").label == "Telugu – తెలుగు"
    assert languages.get("en").label == "English"


@pytest.mark.parametrize(
    "lang,text,expected",
    [
        ("te", "నా పేరు ఆర్య.", "Na peru arya."),
        ("hi", "मेरा नाम आर्य है", "Mera nama arya hai"),
        ("kn", "ನನ್ನ ಹೆಸರು ಆರ್ಯ", "Nanna hesaru arya"),
        ("hi", "Hello, मेरा नाम Arya है", "Hello, mera nama Arya hai"),  # Latin passes through
    ],
)
def test_romanization_is_transliteration_not_translation(lang, text, expected):
    assert transliteration.romanize(text, lang) == expected


def test_romanization_unsupported_cases():
    assert transliteration.romanize("اردو", "ur") is None
    assert transliteration.romanize("hello", "en") is None
    assert not transliteration.supports("ur")


def test_sentence_splitting_handles_indic_danda_and_long_runons():
    assert split_sentences("Hello there. How are you? Fine!") == ["Hello there.", "How are you?", "Fine!"]
    assert split_sentences("नमस्ते। आप कैसे हैं?") == ["नमस्ते।", "आप कैसे हैं?"]
    long = " ".join(["word"] * 400)
    assert all(len(s) <= 600 for s in split_sentences(long))


def _translator():
    backend = FakeTranslationBackend()
    return Translator(get_settings(), backend=backend), backend


def test_translation_is_cached_and_identical_requests_share_one_inference():
    tr, backend = _translator()

    async def go():
        a, b = await asyncio.gather(tr.translate("My name is Arya.", "en", "te"), tr.translate("My name is Arya.", "en", "te"))
        c = await tr.translate("My name is Arya.", "en", "te")
        return a, b, c

    a, b, c = asyncio.run(go())
    assert len(backend.calls) == 1  # no duplicate inference
    assert c.cached and a.text == b.text == c.text
    assert backend.calls[0][0] == ["My name is Arya."] and backend.calls[0][1:] == ("eng_Latn", "tel_Telu")


def test_translation_splits_sentences_and_rejects_bad_pairs():
    tr, backend = _translator()
    out = asyncio.run(tr.translate("Hello. How are you?", "en", "hi"))
    assert backend.calls[0][0] == ["Hello.", "How are you?"]
    assert out.text == "[hin_Deva] Hello. [hin_Deva] How are you?"
    with pytest.raises(TranslationUnavailable):
        asyncio.run(tr.translate("x", "en", "en"))


def test_translator_without_model_reports_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("TRANSLATION_MODEL_DIR", str(tmp_path / "nope"))
    from app.config import Settings

    tr = Translator(Settings.from_env())
    assert tr.state == "missing" and not tr.ready
    with pytest.raises(TranslationUnavailable):
        asyncio.run(tr.translate("hi", "en", "te"))
