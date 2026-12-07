"""Literal quotes must not be silently replaced with plausible evidence."""
import pytest
from alibi.extract import ground_quote


@pytest.mark.parametrize("quote", [
    "Payment approved for 49,900.00 USD",
    "Payment rejected for 49,800.00 USD",
    "Payment approved for 49,800.00 EUR",
])
def test_near_match_is_not_evidence(quote):
    assert ground_quote(quote, ["Payment approved for 49,800.00 USD"]) == (None, False)


def test_normalized_literal_and_multiline_quote():
    lines = ["Header", "Payment approved", "  for 49,800.00 USD"]
    assert ground_quote("payment APPROVED   for 49,800.00 USD", lines) == (2, True)


def test_multiline_repeated_quote_uses_preferred_occurrence():
    lines = ["Payment approved", "for USD", "Payment approved", "for USD"]
    assert ground_quote("Payment approved for USD", lines, prefer=lambda n: n == 3) == (3, True)


def test_empty_quote_is_not_evidence():
    assert ground_quote("   ", ["any line"]) == (None, False)
