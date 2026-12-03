"""The hard gate is the tool's one piece of enforced policy — test it directly (no DB needed)."""
from watchline_or.review.gate import apply_gate

_ALL = {"entity_identity": True, "successor_reality": True, "restructuring_not_sale": True}


def test_deed_only_same_needs_all_three_checks():
    assert apply_gate("SAME", ["T1"], _ALL) == "SAME"
    assert apply_gate("SAME", ["T1"], {**_ALL, "successor_reality": False}) == "INDETERMINATE"
    assert apply_gate("SAME", ["T1"], None) == "INDETERMINATE"


def test_cross_source_same_is_not_gated():
    # a SAME with corroboration beyond the deed is untouched, checks or not
    assert apply_gate("SAME", ["T1", "T2"], None) == "SAME"
    assert apply_gate("SAME", ["T3"], None) == "SAME"


def test_different_and_indeterminate_pass_through():
    assert apply_gate("DIFFERENT", ["T1"], None) == "DIFFERENT"
    assert apply_gate("INDETERMINATE", [], None) == "INDETERMINATE"


def test_address_unconfirmed_t3_is_not_gated():
    # A SAME on a T3 whose shared name is address-unconfirmed is NOT downgraded — the address_match
    # signal is advisory (the verifier's t3_not_address_confirmed flag), never a hard gate (P0214).
    assert apply_gate("SAME", ["T3"], None) == "SAME"
