from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def to_money(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid monetary amount.") from None
    if not amount.is_finite():
        raise ValueError("Enter a valid monetary amount.")
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_inr(value):
    return f"₹{to_money(value):,.2f}"
