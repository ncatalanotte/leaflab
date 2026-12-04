from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from zoneinfo import ZoneInfo


class DomainError(ValueError):
    pass


def local_time(value, zone, fold=None):
    try:
        naive = datetime.fromisoformat(value)
        if naive.tzinfo:
            return naive.astimezone(UTC)
        tz = ZoneInfo(zone)
        choices = sorted(
            {
                naive.replace(tzinfo=tz, fold=i).astimezone(UTC)
                for i in (0, 1)
                if naive.replace(tzinfo=tz, fold=i)
                .astimezone(UTC)
                .astimezone(tz)
                .replace(tzinfo=None)
                == naive
            }
        )
        if not choices:
            raise DomainError(
                "This local time does not exist due to daylight saving time"
            )
        if len(choices) == 2 and fold not in (0, 1):
            raise DomainError(
                "Choose the earlier or later occurrence of this local time"
            )
        return choices[fold or 0] if len(choices) == 2 else choices[0]
    except DomainError:
        raise
    except (TypeError, ValueError):
        raise DomainError("Enter a valid date and time") from None


def inches(value, unit="in"):
    try:
        parts = str(value).strip().split()
        if not 1 <= len(parts) <= 2 or unit not in {"in", "cm"}:
            raise ValueError
        amount = sum(Fraction(part) for part in parts)
        result = Decimal(amount.numerator) / Decimal(amount.denominator)
        if unit == "cm":
            result /= Decimal("2.54")
        result = result.quantize(Decimal("0.000001"))
        if not 0 < result < 1_000_000:
            raise ValueError
        return result
    except (ArithmeticError, ValueError):
        raise DomainError("Enter a positive length, such as 6.25 or 6 1/4") from None


def split_at_damage(measurements):
    """Separate intact blade lengths from readings beginning with documented damage."""
    index = next(
        (
            i
            for i, row in enumerate(measurements)
            if row.get("blade_state") == "tip broken"
        ),
        len(measurements),
    )
    return measurements[:index], measurements[index:]
