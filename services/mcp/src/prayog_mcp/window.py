"""Summarises a journal replay window. A busy minute is thousands of book changes, far too much for
a model's context, so frames are folded into a few equal time buckets."""

from typing import Any

from pydantic import BaseModel

from prayog_mcp.formats import average_price, price, when


class Bucket(BaseModel):
    start: str
    trades: int
    volume: int
    open: str | None
    high: str | None
    low: str | None
    close: str | None
    book_changes: int
    best_bid_at_end: str | None
    best_ask_at_end: str | None


class MarketWindow(BaseModel):
    symbol: str
    start: str
    end: str
    truncated: bool
    trades: int
    volume: int
    average_price: str | None
    buckets: list[Bucket]


def summarise(window: dict[str, Any], buckets: int) -> MarketWindow:
    frames = window["frames"]
    start = window["fromSimTime"]
    # A truncated replay stops early: describe only the time it really covers.
    end = frames[-1]["simTime"] if window["truncated"] and frames else window["toSimTime"]
    width = max(1, -(-(end - start + 1) // buckets))  # ceiling, so the last instant fits

    book = {
        "BUY": {level["price"]: level["quantity"] for level in window["bids"]},
        "SELL": {level["price"]: level["quantity"] for level in window["asks"]},
    }
    out: list[Bucket] = []
    total_volume = total_value = total_trades = position = 0
    for index in range(buckets):
        bucket_start = start + index * width
        if bucket_start > end:
            break
        prices: list[int] = []
        volume = changes = 0
        while position < len(frames) and frames[position]["simTime"] < bucket_start + width:
            frame = frames[position]
            position += 1
            for change in frame["changes"]:
                changes += 1
                if change["quantity"]:
                    book[change["side"]][change["price"]] = change["quantity"]
                else:
                    book[change["side"]].pop(change["price"], None)
            for trade in frame["trades"]:
                prices.append(trade["price"])
                volume += trade["quantity"]
                total_value += trade["price"] * trade["quantity"]
        total_volume += volume
        total_trades += len(prices)
        out.append(
            Bucket(
                start=when(bucket_start),
                trades=len(prices),
                volume=volume,
                open=price(prices[0]) if prices else None,
                high=price(max(prices, default=None)),
                low=price(min(prices, default=None)),
                close=price(prices[-1]) if prices else None,
                book_changes=changes,
                best_bid_at_end=price(max(book["BUY"], default=None)),
                best_ask_at_end=price(min(book["SELL"], default=None)),
            )
        )
    return MarketWindow(
        symbol=window["symbol"],
        start=when(start),
        end=when(end),
        truncated=window["truncated"],
        trades=total_trades,
        volume=total_volume,
        average_price=price(average_price(total_value, total_volume)),
        buckets=out,
    )
