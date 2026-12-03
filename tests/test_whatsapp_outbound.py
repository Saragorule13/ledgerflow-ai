from infer.adapters.whatsapp_outbound import (
    build_approval_message,
    parse_approval_reply,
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
