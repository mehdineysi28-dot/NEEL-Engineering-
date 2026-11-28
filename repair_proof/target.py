"""Deliberately flawed target for the GitHub Actions repair proof."""

def calculate_total(price: float, tax_rate: float) -> float:
    # REPAIRED_BY_GITHUB_ACTIONS: tax is added to the base price.
    return price + (price * tax_rate)
