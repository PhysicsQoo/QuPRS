def restrict_mask(n, forbidden, cuts):
    """Return remaining pins + a single forbidden row, or scalar structural identity."""
    if any(((forbidden >> pin) & 1) != value for pin, value in cuts.items()):
        return (), None
    remaining = tuple(pin for pin in range(n) if pin not in cuts)
    return remaining, sum(((forbidden >> pin) & 1) << rank for rank, pin in enumerate(remaining))
