"""S3.18.02 timing workbench (IOC T01, T03): 7×24 UTC grid and gap statistics per transfer or transaction. Synthetic fixtures only."""
import os
import time
from datetime import datetime, timedelta, timezone

from app.intel import timing


def t(ts, tx="0x1"):
    return {"timestamp": ts, "tx_hash": tx}


def test_grid_has_7x24_cells_and_a_denominator_and_keeps_grains_apart():
    rows = [t("2027-01-04T00:30:00Z", "0xa"), t("2027-01-04T00:30:00Z", "0xa"), t("2027-01-04T23:59:59+00:00", "0xb"), t("2027-01-10T12:00:00Z", "0xc")]
    v = timing.view(rows)
    g = v["transfer"]["grid"]
    assert len(g["counts"]) == 7 and all(len(r) == 24 for r in g["counts"]) and g["denominator"] == 4
    assert g["counts"][0][0] == 2 and g["counts"][0][23] == 1 and g["counts"][6][12] == 1   # Monday 00h twice, Monday 23h, Sunday 12h
    assert v["transaction"]["grid"]["denominator"] == 3 and v["transaction"]["grid"]["counts"][0][0] == 1


def test_times_are_utc_whatever_the_zone_of_the_input_or_the_host():
    rows = [t("2027-01-04T05:30:00+05:30", "0xa"), t("2027-01-03T19:00:00-05:00", "0xb"), t("2027-01-04T00:00:00", "0xc")]   # all 2027-01-04 00:00 UTC
    old = os.environ.get("TZ")
    try:
        for zone in ("Asia/Kolkata", "America/New_York", "UTC"):
            os.environ["TZ"] = zone
            if hasattr(time, "tzset"):
                time.tzset()
            assert timing.view(rows)["transfer"]["grid"]["counts"][0][0] == 3, zone
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        if hasattr(time, "tzset"):
            time.tzset()


def test_gap_statistics_true_median_p90_and_repeated_times():
    base = datetime(2027, 1, 1, tzinfo=timezone.utc)
    moments = [base + timedelta(seconds=s) for s in (0, 10, 10, 40, 100)]   # gaps 10, 0, 30, 60
    g = timing.gap_stats(moments)
    assert (g["min"], g["max"], g["mean"], g["median"], g["p90"], g["gaps"]) == (0, 60, 25.0, 20.0, 60, 4)
    assert g["first_activity"] == base.isoformat() and g["last_activity"] == (base + timedelta(seconds=100)).isoformat()
    assert timing.p90([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]) == 9 and timing.p90([]) is None


def test_one_event_is_not_available_never_zero_and_unreadable_times_are_counted_apart():
    v = timing.view([t("2027-01-04T00:00:00Z"), t("not a time"), {"tx_hash": "0x9"}, "junk"])
    g = v["transfer"]["gaps"]
    assert g["events"] == 1 and g["gaps"] == 0 and g["median"] is None and g["min"] is None and "Fewer than two" in g["not_available"]
    assert v["undated_records_left_out"] == 3
    empty = timing.view([])
    assert empty["transfer"]["grid"]["denominator"] == 0 and empty["transfer"]["gaps"]["first_activity"] is None
    assert "not a quiet wallet" in empty["note"] and "who they are" in empty["note"]


def test_unix_seconds_and_datetimes_are_read():
    assert timing.utc(0) == datetime(1970, 1, 1, tzinfo=timezone.utc)
    assert timing.utc(datetime(2027, 1, 1, 12)) == datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
    assert timing.utc(True) is None and timing.utc("2027-13-01") is None
