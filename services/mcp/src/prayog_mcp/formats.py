"""How values look to an assistant. Prices leave as rupee strings and times as IST timestamps, so a
model never has to divide paise or epoch microseconds itself. All arithmetic stays in integers."""

from datetime import UTC, datetime, timedelta, timezone

from prayog_sdk import to_rupees

IST = timezone(timedelta(hours=5, minutes=30))
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def money(paise: int) -> str:
    return to_rupees(paise)


def price(paise: int | None) -> str | None:
    """The exchange writes 0 where there is no price (an empty side, a market order)."""
    return to_rupees(paise) if paise else None


def when(epoch_micros: int) -> str:
    moment = _EPOCH + timedelta(microseconds=epoch_micros)
    return moment.astimezone(IST).isoformat(timespec="milliseconds")


def average_price(value: int, quantity: int) -> int | None:
    """``value / quantity`` in whole paise, halves rounded up."""
    return (2 * value + quantity) // (2 * quantity) if quantity else None


def label(text: str | None, limit: int = 64) -> str | None:
    """Text another user chose (an account name, a client order id): printable, short, one line.
    It is still untrusted; the server's instructions tell the assistant to treat it as data."""
    if text is None:
        return None
    return "".join(c if c.isprintable() else " " for c in text)[:limit]
