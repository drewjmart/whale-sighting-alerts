"""
Regression tests for whale_alert.py's keyword matching (the live alert
script). Every false-positive case below is real text from an alert that
actually fired and was diagnosed against the source article; every
real-match case is a real title/phrase that must keep alerting.

whale_alert.py is a standalone script, not a package module, but it lives
at the repo root so tests can import it directly.
"""

from types import SimpleNamespace

import pytest

import whale_alert as wa


# ── matches_keywords(): phrase/word-level false positives ─────────────────

FALSE_POSITIVE_TEXT = {
    "Orca K-8 school list (obituary)":
        "elementary schools including Beacon Hill, Roxhill, Orca, and  Concord, Rita became a school nurse",
    "Whale Tail Park": "Community cleanup day planned at Whale Tail Park this Saturday",
    "Orca Half race": "ORCA HALF, DAY 1: Both days this weekend feature runs of the Orca Half, from Lincoln Park",
    "breach of contract + statutory duties":
        "suing Dwellings Seattle, Inc. for breach of contract and breach of statutory and regulatory duties",
    "breach of fiduciary duty (never observed, must generalize)":
        "The board faces a breach of fiduciary duty claim",
    "podiumed": "an entire team and podiumed at their first invite last week",
    "Dolphin fan gear (Denny mascot)":
        "YOU CAN HELP: Discount Sounders tickets, Dolphin fan gear to boost Denny International athletics",
}

REAL_MATCH_TEXT = {
    "WHALE SIGHTING title": "WHALE SIGHTING: Lone transient orca",
    "ORCAS whales in area": "ORCAS: Whales in the area",
    "J-Pod title": "ORCAS: Will J-Pod get this far south today?",
    "plural orcas": "Several orcas were spotted near the lighthouse",
    "plural pods": "Two separate pods were seen traveling south",
    "breaching verb": "the whale was breaching repeatedly",
    "breached verb": "The orca breached twice before diving",
    "bare J pod": "J pod was spotted heading north past Alki Point",
}


@pytest.mark.parametrize("label", FALSE_POSITIVE_TEXT)
def test_known_false_positives_do_not_match(label):
    assert wa.matches_keywords(FALSE_POSITIVE_TEXT[label]) is False


@pytest.mark.parametrize("label", REAL_MATCH_TEXT)
def test_real_sightings_still_match(label):
    assert wa.matches_keywords(REAL_MATCH_TEXT[label]) is True


# ── check_rss(): title-only matching for the general-news main feed ───────

def _feed(*entries):
    return SimpleNamespace(bozo=False, entries=list(entries))


def _entry(url, title, body=""):
    return {"link": url, "title": title, "summary": body, "content": [{"value": body}]}


@pytest.fixture()
def run_check(monkeypatch):
    def _run(entries, *, title_only, seen=None):
        monkeypatch.setattr(wa.feedparser, "parse", lambda url: _feed(*entries))
        source = {"name": "Test Feed", "type": "rss", "url": "http://x", "title_only": title_only}
        seen = set() if seen is None else seen
        alerts = wa.check_rss(source, seen, {})
        return alerts, seen
    return _run


# Real offenders: keyword appears ONLY in the body of a general-news post.
BODY_ONLY_OFFENDERS = [
    _entry(
        "http://wsb/friday", "Here's our list for your West Seattle Friday!",
        "MOBY DICK ON VASHON ISLAND: It's a whale of a tale, and Vashon Center for the Arts is where...",
    ),
    _entry(
        "http://wsb/duwamish", "WEEK AHEAD: You can be part of fall 2026 Duwamish Alive! next Saturday",
        "critical food source for our Southern Resident Orcas; it also supports river otters, beavers",
    ),
    _entry(
        "http://wsb/lawsuit", "IN-DEPTH: Where's the money? Property owners search for answers",
        "suing for breach of contract and breach of statutory and regulatory duties",
    ),
]

# Real sightings: keyword is in the title.
TITLE_MATCH_ENTRIES = [
    _entry("http://wsb/s1", "ORCAS: Whales in the area", "seen off Alki"),
    _entry("http://wsb/s2", "WHALE SIGHTING: Lone transient orca", ""),
    _entry("http://wsb/s3", "ORCAS: Will J-Pod get this far south today?", ""),
]


def test_title_only_ignores_body_only_matches(run_check, capsys):
    alerts, _ = run_check(BODY_ONLY_OFFENDERS, title_only=True)
    assert alerts == []


def test_title_only_still_alerts_on_title_matches(run_check):
    alerts, _ = run_check(TITLE_MATCH_ENTRIES, title_only=True)
    assert [a["url"] for a in alerts] == ["http://wsb/s1", "http://wsb/s2", "http://wsb/s3"]


def test_title_only_logs_suppressed_posts_instead_of_dropping_silently(run_check, capsys):
    run_check(BODY_ONLY_OFFENDERS, title_only=True)
    out = capsys.readouterr().out
    # Friday list ("whale of a tale") and Duwamish Alive ("Southern Resident
    # Orcas") are real body-only keyword matches -> suppressed and logged.
    # The lawsuit post isn't: its only keyword was "breach of ...", which
    # the phrase-level regex already neutralizes, so it never matches even
    # in the body and there's nothing to log.
    assert out.count("suppressed (keyword only in body)") == 2
    assert "Here's our list for your West Seattle Friday!" in out
    assert "Duwamish Alive" in out
    assert "Where's the money" not in out


def test_suppressed_post_is_logged_once_not_every_run(run_check, capsys):
    _, seen = run_check(BODY_ONLY_OFFENDERS, title_only=True)
    capsys.readouterr()
    run_check(BODY_ONLY_OFFENDERS, title_only=True, seen=seen)
    assert "suppressed" not in capsys.readouterr().out


def test_full_text_matching_still_catches_body_matches_when_flag_is_off(run_check):
    # The flag must isolate the behavior change to opted-in sources (e.g.
    # OrcaSound, a whale-specific feed, keeps full title+body matching).
    alerts, _ = run_check([BODY_ONLY_OFFENDERS[1]], title_only=False)
    assert len(alerts) == 1


def test_west_seattle_blog_source_is_configured_title_only():
    wsb = next(s for s in wa.SOURCES if s["name"] == "West Seattle Blog")
    assert wsb.get("title_only") is True
    orcasound = next(s for s in wa.SOURCES if s["name"] == "OrcaSound news")
    assert not orcasound.get("title_only")
