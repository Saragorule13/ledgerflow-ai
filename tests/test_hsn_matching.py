from infer.rules.hsn_matching import search_hsn


def test_stationery_matches_hsn_4820():
    candidates = search_hsn(
        "Office stationery bundle"
    )

    assert len(candidates) == 3
    assert candidates[0].code == "4820"
    assert candidates[0].score > 0


def test_search_respects_top_k():
    candidates = search_hsn(
        "office furniture",
        top_k=2,
    )

    assert len(candidates) == 2