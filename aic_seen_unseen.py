"""Seen and unseen at the Art Institute of Chicago: what is on view, and what isn't.

Every number here is a count of AIC records, split by the museum's own
is_on_view flag. Nothing is inferred about artists. The sections ask what
separates the works on the walls from the ones in storage, using only fields
the AIC itself fills in:

    Departments         department_title, the AIC's curatorial divisions
    Featured            is_boosted: "Whether this document should be boosted in
                        search" (API docs); the search endpoint boosts "artworks
                        in the groups of essentials". has_not_been_viewed_much:
                        "Whether the artwork hasn't been visited on our website
                        very much". The docs give no threshold for either.
    The record          whether description, exhibition_history,
                        publication_history, provenance_text and image_id
                        are filled in at all
    When it came in     fiscal_year, the AIC fiscal year of acquisition
    How it came in      phrases in credit_line ("Gift of", "Purchased", ...),
                        which can overlap: one line can name a gift and a fund

Requests go through request() in aic.py, which spaces them a second apart and
sends the AIC-User-Agent header. The cache is off, so the date printed is the
date of the numbers.
"""

import datetime
import sys

import aic
from aic_representation import pct

ON_VIEW = {"term": {"is_on_view": True}}
OFF_VIEW = {"term": {"is_on_view": False}}
BOOSTED = {"term": {"is_boosted": True}}
RARELY_VIEWED = {"term": {"has_not_been_viewed_much": True}}
EDUCATIONAL = {"term": {"has_educational_resources": True}}

RECORD_FIELDS = {
    "Description": "description",
    "Exhibition history": "exhibition_history",
    "Publication history": "publication_history",
    "Provenance": "provenance_text",
    "Image": "image_id",
}

CREDIT_PHRASES = ["Gift of", "Bequest of", "Purchased", "Fund", "Endowment", "Collection"]

PERIOD = 25  # years per acquisition bucket


def has(field: str) -> dict:
    return {"exists": {"field": field}}


def credit(phrase: str) -> dict:
    return {"match_phrase": {"credit_line": phrase}}


def search(filters: list[dict], must: list[dict] | None = None, aggs: dict | None = None) -> dict:
    """One counting request: no records back, just the total and any aggregations."""
    body: dict = {"query": {"bool": {"filter": filters}}, "limit": 0}
    if must:
        body["query"]["bool"]["must"] = must
    if aggs:
        body["aggregations"] = aggs
    return aic.request("artworks/search", body=body)


def total(*filters: dict, must: list[dict] | None = None) -> int:
    return search(list(filters), must)["pagination"]["total"]


def buckets(name: str, agg: dict, *filters: dict) -> tuple[int, dict]:
    """Total plus {bucket key: count} for one aggregation."""
    result = search(list(filters), aggs={name: agg})
    return result["pagination"]["total"], {
        b["key"]: b["doc_count"] for b in result["aggregations"][name]["buckets"]
    }


def row(label: str, n: int, seen: int, n_all: int, seen_all: int) -> str:
    """A table row: count, share of collection, on view, share of that group on view, share of what's on view."""
    return (f"| {label} | {n:,} | {pct(n, n_all)} | {seen:,} | {pct(seen, n)} | {pct(seen, seen_all)} |")


HEADER = ("| | Works | % of collection | On view | % of these on view | % of what's on view |\n"
          "|---|---:|---:|---:|---:|---:|")


def main() -> None:
    aic.use_cache = False
    sys.stdout.reconfigure(encoding="utf-8")

    n_all, depts = buckets("d", {"terms": {"field": "department_title.keyword", "size": 100}})
    seen_all, depts_seen = buckets("d", {"terms": {"field": "department_title.keyword", "size": 100}}, ON_VIEW)

    print("# AIC collection: seen and unseen\n")
    print(f"Counted {datetime.date.today().isoformat()} from api.artic.edu. Script: `aic_seen_unseen.py`.\n")

    print("## The whole collection\n")
    print("| | Works | % |")
    print("|---|---:|---:|")
    print(f"| In the collection | {n_all:,} | |")
    print(f"| On view | {seen_all:,} | {pct(seen_all, n_all)} |")
    print(f"| Not on view | {n_all - seen_all:,} | {pct(n_all - seen_all, n_all)} |")
    _, galleries = buckets("g", {"terms": {"field": "gallery_title.keyword", "size": 500}}, ON_VIEW)
    print(f"\nWorks on view hang in **{len(galleries)} galleries**.\n")

    print("## By department\n")
    print("Department names are the AIC's.\n")
    print(HEADER)
    for dept in sorted(depts, key=depts.get, reverse=True):
        print(row(dept, depts[dept], depts_seen.get(dept, 0), n_all, seen_all))
    nodept = n_all - sum(depts.values())
    if nodept:
        print(row("(no department)", nodept, seen_all - sum(depts_seen.values()), n_all, seen_all))

    print("\n## What the museum puts forward\n")
    print('*Boosted*: the AIC\'s "essentials", ranked higher in its search results. *Rarely viewed*: '
          'works not "visited on our website very much". Both definitions are from the API docs.\n')
    print(HEADER)
    for label, f in [("Boosted", BOOSTED), ("Rarely viewed online", RARELY_VIEWED),
                     ("Has educational resources", EDUCATIONAL)]:
        print(row(label, total(f), total(f, ON_VIEW), n_all, seen_all))

    print("\n## What the record knows\n")
    print("Whether each field is filled in at all. A work with none of them is tombstone only.\n")
    print("| Field filled in | On view | % of on view | Not on view | % of not on view |")
    print("|---|---:|---:|---:|---:|")
    off_all = n_all - seen_all
    for label, field in RECORD_FIELDS.items():
        s, o = total(has(field), ON_VIEW), total(has(field), OFF_VIEW)
        print(f"| {label} | {s:,} | {pct(s, seen_all)} | {o:,} | {pct(o, off_all)} |")
    bare = {"bool": {"must_not": [has(f) for f in RECORD_FIELDS.values() if f != "image_id"]}}
    s, o = total(bare, ON_VIEW), total(bare, OFF_VIEW)
    print(f"| **None of description, exhibition, publication, provenance** | {s:,} | {pct(s, seen_all)} "
          f"| {o:,} | {pct(o, off_all)} |")

    print("\n## When it came in\n")
    print(f"AIC fiscal year of acquisition, in {PERIOD}-year periods.\n")
    hist = {"histogram": {"field": "fiscal_year", "interval": PERIOD}}
    _, years = buckets("y", hist)
    _, years_seen = buckets("y", hist, ON_VIEW)
    print(HEADER)
    for start in sorted(years):
        end = int(start) + PERIOD - 1
        label = f"{int(start)}–{end}" if end < datetime.date.today().year else f"{int(start)}–now"
        print(row(label, years[start], years_seen.get(start, 0), n_all, seen_all))
    print(row("(no fiscal year recorded)", n_all - sum(years.values()),
              seen_all - sum(years_seen.values()), n_all, seen_all))

    print("\n## How it came in\n")
    print("Phrases in the credit line. One line can match more than one, so the rows overlap.\n")
    print(HEADER)
    for phrase in CREDIT_PHRASES:
        print(row(f'"{phrase}"', total(must=[credit(phrase)]), total(ON_VIEW, must=[credit(phrase)]),
                  n_all, seen_all))
    nocredit = {"bool": {"must_not": has("credit_line")}}
    print(row("(no credit line)", total(nocredit), total(nocredit, ON_VIEW), n_all, seen_all))


if __name__ == "__main__":
    main()
