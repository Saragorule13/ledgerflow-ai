from infer.rules.party_matching import PartyCandidate, match_party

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


def test_vector_retrieval_suggests_party():
    result = match_party(
        "WillowBrook Office Supplies",
        KNOWN_PARTIES,
        retrieve=lambda name, top_k=5: [
            PartyCandidate(name="Sharma Traders & Co.", score=0.82)
        ],
    )

    assert result.status == "needs_clarification"
    assert result.candidates[0].name == "Sharma Traders & Co."
    assert "by meaning" in result.reason


def test_vector_retrieval_none_falls_back_to_similarity():
    result = match_party(
        "Rohan Hardware",
        KNOWN_PARTIES,
        retrieve=lambda *args: None,
        similarity=lambda name, parties: {"Gupta Wholesale": 0.88},
    )

    assert result.status == "needs_clarification"
    assert result.candidates[0].name == "Gupta Wholesale"


def test_low_vector_score_is_not_found():
    result = match_party(
        "Rohan Hardware",
        KNOWN_PARTIES,
        retrieve=lambda *args: [PartyCandidate(name="Gupta Wholesale", score=0.40)],
    )

    assert result.status == "not_found"