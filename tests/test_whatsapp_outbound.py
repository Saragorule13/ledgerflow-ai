from infer.adapters.whatsapp_outbound import (
    build_approval_message,
    build_text_approval_prompt,
    parse_approval_reply,
    parse_text_approval,
)


def test_builds_approve_reject_buttons():
    message = build_approval_message(
        recipient="919999999999",
        approval_id="reminder-1",
        summary="Approve reminder for DEMO-001?",
    )

    buttons = message["interactive"]["action"]["buttons"]
    assert buttons[0]["reply"]["id"] == "approve:reminder-1"
    assert buttons[1]["reply"]["id"] == "reject:reminder-1"


def test_parses_approval_button_reply():
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "interactive": {
                                        "button_reply": {
                                            "id": "approve:reminder-1"
                                        }
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }

    assert parse_approval_reply(payload) == ("reminder-1", "approve")


def test_builds_text_approval_prompt():
    prompt = build_text_approval_prompt(
        "invoice-abc",
        "Invoice DEMO-001 from Sharma Traders for INR 1180.00 is ready for approval.",
    )

    assert "APPROVE invoice-abc" in prompt
    assert "REJECT invoice-abc" in prompt


def test_parses_text_approval_commands():
    assert parse_text_approval("APPROVE invoice-abc") == ("invoice-abc", "approve")
    assert parse_text_approval("reject reminder-7") == ("reminder-7", "reject")
    assert parse_text_approval("  Approve invoice-DEMO_1  ") == (
        "invoice-DEMO_1",
        "approve",
    )


def test_ignores_non_approval_text():
    assert parse_text_approval("approve this") is None
    assert parse_text_approval("hello") is None
    assert parse_text_approval("APPROVE") is None
