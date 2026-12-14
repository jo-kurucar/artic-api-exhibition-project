"""Tests for aic_seen_unseen.py, with aic.request patched out."""

import pytest

import aic
import aic_seen_unseen as su


@pytest.fixture
def sent(monkeypatch):
    bodies = []

    def fake_request(path, params=None, body=None):
        bodies.append(body)
        return {"pagination": {"total": 7},
                "aggregations": {"x": {"buckets": [{"key": "A", "doc_count": 5}, {"key": "B", "doc_count": 2}]}}}

    monkeypatch.setattr(aic, "request", fake_request)
    return bodies


def test_total_requests_no_records_and_puts_phrases_in_must(sent):
    assert su.total(su.ON_VIEW, must=[su.credit("Gift of")]) == 7
    query = sent[0]["query"]["bool"]
    assert sent[0]["limit"] == 0
    assert query["filter"] == [su.ON_VIEW]
    assert query["must"] == [{"match_phrase": {"credit_line": "Gift of"}}]


def test_buckets_maps_keys_to_counts(sent):
    n, counts = su.buckets("x", {"terms": {"field": "f"}})
    assert n == 7
    assert counts == {"A": 5, "B": 2}


def test_row_shares():
    assert su.row("X", 10, 5, 100, 20) == "| X | 10 | 10.00% | 5 | 50.00% | 25.00% |"
