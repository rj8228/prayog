from prayog_mcp.window import summarise

SECOND = 1_000_000


def level(price, quantity):
    return {"price": price, "quantity": quantity, "orders": 1}


def change(side, price, quantity):
    return {"side": side, "price": price, "quantity": quantity, "orders": 1}


def trade(price, quantity):
    return {"tradeId": 1, "price": price, "quantity": quantity, "aggressor": "BUY"}


def frame(second, changes=(), trades=()):
    return {"simTime": second * SECOND, "changes": list(changes), "trades": list(trades)}


def window(frames, truncated=False, to=10):
    return {
        "symbol": "INFY",
        "fromSimTime": 0,
        "toSimTime": to * SECOND - 1,
        "bids": [level(100, 5), level(95, 5)],
        "asks": [level(110, 5)],
        "frames": frames,
        "truncated": truncated,
    }


def test_trades_fall_into_their_time_bucket():
    result = summarise(
        window([frame(1, trades=[trade(110, 2), trade(120, 1)]), frame(7, trades=[trade(105, 3)])]),
        buckets=2,
    )
    first, second = result.buckets
    assert (first.open, first.high, first.low, first.close) == ("1.10", "1.20", "1.10", "1.20")
    assert (first.trades, first.volume, second.trades, second.volume) == (2, 3, 1, 3)
    assert (result.trades, result.volume) == (3, 6)


def test_the_book_is_carried_forward_and_removed_levels_leave_it():
    result = summarise(
        window([frame(1, [change("BUY", 100, 0)]), frame(7, [change("SELL", 105, 4)])]), buckets=2
    )
    first, second = result.buckets
    assert (first.best_bid_at_end, first.best_ask_at_end) == ("0.95", "1.10")
    assert (second.best_bid_at_end, second.best_ask_at_end) == ("0.95", "1.05")


def test_average_price_is_volume_weighted_in_whole_paise():
    result = summarise(window([frame(1, trades=[trade(100, 1), trade(101, 1)])]), buckets=1)
    assert result.average_price == "1.01"  # 100.5 paise, halves up


def test_a_frame_on_the_last_instant_is_counted():
    last = window([])
    last["frames"] = [{"simTime": last["toSimTime"], "changes": [], "trades": [trade(100, 1)]}]
    for buckets in (1, 3, 7, 30):
        assert summarise(last, buckets).trades == 1


def test_a_truncated_window_ends_where_its_data_ends():
    result = summarise(window([frame(2, trades=[trade(100, 1)])], truncated=True), buckets=4)
    assert result.truncated and result.end == "1970-01-01T05:30:02.000+05:30"
    assert result.trades == 1


def test_an_empty_window_has_no_prices():
    empty = window([]) | {"bids": [], "asks": []}
    result = summarise(empty, buckets=1)
    assert result.average_price is None
    assert result.buckets[0].best_bid_at_end is None and result.buckets[0].high is None
