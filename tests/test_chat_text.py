from infer import chat_text
from infer.chat_text import say
from infer.tally import setup_chat


def test_say_uses_hand_written_templates():
    assert say("english", "queue_clear").startswith("Your review")
    assert "review queue clear" in say("hinglish", "queue_clear")
    assert "समीक्षा" in say("hindi", "queue_clear")


def test_say_formats_values():
    text = say(
        "english",
        "approval_ready",
        number="INV-1",
        supplier="Acme",
        total="1180.00",
    )

    assert "INV-1" in text
    assert "Acme" in text
    assert "1180.00" in text


def test_say_translates_other_languages(monkeypatch):
    chat_text._TRANSLATION_CACHE.clear()
    monkeypatch.setattr(
        chat_text, "translate_text", lambda text, language: f"[{language}] {text}"
    )

    assert say("marathi", "queue_clear").startswith("[marathi] ")


def test_say_falls_back_to_english_when_translation_fails(monkeypatch):
    chat_text._TRANSLATION_CACHE.clear()
    monkeypatch.setattr(chat_text, "translate_text", lambda text, language: None)

    assert say("marathi", "queue_clear").startswith("Your review")


def test_tally_setup_translates_other_languages(monkeypatch):
    monkeypatch.setattr(
        setup_chat, "translate_cached", lambda text, language: f"[{language}] {text}"
    )

    assert setup_chat.t("marathi", "intro").startswith("[marathi] ")


def test_tally_setup_keeps_hand_written_languages():
    assert "TallyPrime" in setup_chat.t("english", "intro")
    assert setup_chat.t("hindi", "intro") != setup_chat.t("english", "intro")
