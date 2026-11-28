"""Deliberately flawed target for the GitHub Actions repair proof."""

def calculate_total(price: float, tax_rate: float) -> float:
    # INTENTIONAL_TEST_BUG: subtracts tax instead of adding it.
    return price - (price * tax_rate)
