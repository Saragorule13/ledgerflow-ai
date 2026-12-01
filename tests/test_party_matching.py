from infer.rules.party_matching import match_party


KNOWN_PARTIES = [
    "Sharma Traders & Co.",
    "Gupta Wholesale",
]


def test_abbreviated_party_name_matches():
    result = match_party(
        "Sharma Trd",
        KNOWN_PARTIES,
    )

    assert result.status == "matched"
    assert result.matched_party == "Sharma Traders & Co."


def test_unknown_party_is_not_found():
    result = match_party(
        "Rohan Hardware",
        KNOWN_PARTIES,
    )

    assert result.status == "not_found"
    assert result.matched_party is None


def test_similar_parties_require_clarification():
    result = match_party(
        "Sharma",
        [
            "Sharma Traders & Co.",
            "Sharma Trading Company",
        ],
        ambiguity_margin=0.20,
    )

    assert result.status == "needs_clarification"
    assert len(result.candidates) == 2