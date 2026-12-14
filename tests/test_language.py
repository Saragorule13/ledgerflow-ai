from infer.language import (
    LANGUAGE_OPTIONS,
    is_language_menu_request,
    language_menu,
    parse_language_command,
    parse_language_option,
)


def test_parses_explicit_language_commands():
    assert parse_language_command("hindi") == "hindi"
    assert parse_language_command("Hinglish") == "hinglish"
    assert parse_language_command("english please") == "english"
    assert parse_language_command("in hindi") == "hindi"
    assert parse_language_command("switch to marathi") == "marathi"
    assert parse_language_command("hindi mein reply karo") == "hindi"
    assert parse_language_command("मराठी में बोलो") == "marathi"
    assert parse_language_command("हिंदी") == "hindi"


def test_does_not_hijack_normal_messages():
    assert parse_language_command("payment batao") is None
    assert parse_language_command("hindi invoice bhejo") is None
    assert parse_language_command("what is pending?") is None
    assert parse_language_command("") is None


def test_language_menu_lists_every_option():
    menu = language_menu()

    assert "1. English" in menu
    assert "2. हिंदी" in menu
    assert f"{len(LANGUAGE_OPTIONS)}. اردو" in menu
    assert "number or the language name" in menu


def test_parses_menu_answers():
    assert parse_language_option("2") == "hindi"
    assert parse_language_option("option 4") == "marathi"
    assert parse_language_option("5") == "gujarati"
    assert parse_language_option("Hindi") == "hindi"
    assert parse_language_option("मराठी") == "marathi"
    assert parse_language_option("skip") == "english"
    assert parse_language_option("99") is None
    assert parse_language_option("what?") is None


def test_language_menu_requests():
    assert is_language_menu_request("language")
    assert is_language_menu_request("change language")
    assert is_language_menu_request("भाषा")
    assert not is_language_menu_request("payment status")
