"""
Tests for whale_alert.py's sighting-report source: which reports alert, how
follow-ups are batched, and that a bad feed never breaks a run. No network.
"""

from datetime import datetime, timedelta, timezone

import pytest

import whale_alert as wa

NOW = datetime(2026, 12, 25, 18, 0, tzinfo=timezone.utc)


def report(entry_id, minutes_ago=10, species="Orca", lat=47.5763, lon=-122.4181, comment="southbound"):
    return {
        "entry_id": entry_id, "type": species, "latitude": str(lat), "longitude": str(lon),
        "created": (NOW - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S"),
        "data_source_comments": comment,
    }


@pytest.fixture()
def check(monkeypatch):
    state, health = {}, {}

    def run(records, now=NOW):
        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return records

        monkeypatch.setattr(wa.requests, "get", lambda *a, **k: Response())
        return wa.check_acartia(wa.SOURCES[0], state, health, now=now)

    run.state, run.health = state, health
    return run


def test_a_fresh_nearby_orca_report_alerts_with_position_and_map_link(check):
    [alert] = check([report("a")])
    assert alert["title"].startswith("Orca 1.8 mi NW of central West Seattle at ")
    assert alert["url"] == "https://www.google.com/maps?q=47.57630,-122.41810"
    assert "southbound" in alert["snippet"]


@pytest.mark.parametrize("record", [
    report("far", lat=48.53, lon=-123.08),
    report("old", minutes_ago=120),
    report("porpoise", species="Dall's Porpoise"),
])
def test_far_old_and_non_whale_reports_do_not_alert(check, record):
    assert check([record]) == []


def test_a_report_alerts_only_once(check):
    records = [report("a")]
    assert check(records)
    assert check(records, now=NOW + timedelta(minutes=30)) == []


def test_follow_ups_wait_out_the_cooldown_and_are_not_lost(check):
    check([report("a")])
    later = [report("a"), report("b", minutes_ago=5), report("c", minutes_ago=2, comment="northbound")]
    assert check(later, now=NOW + timedelta(minutes=5)) == []
    [alert] = check(later, now=NOW + timedelta(minutes=25))
    assert "northbound" in alert["snippet"] and "+1 earlier report" in alert["snippet"]


def test_observer_text_is_escaped_for_the_email(check):
    [alert] = check([report("a", comment="<br>close <script>x</script> & surfacing")])
    assert "<script>" not in alert["snippet"]
    assert "&amp; surfacing" in alert["snippet"]


def test_a_malformed_record_does_not_sink_the_rest(check):
    assert len(check([{"entry_id": "bad"}, report("good")])) == 1


def test_a_feed_error_is_reported_and_not_counted_as_healthy(check):
    assert check({"error": "not a list"}) == []
    assert check.health == {}
