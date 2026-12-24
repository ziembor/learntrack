"""Development items (ADR-26): rules, starter lists and what managers may see."""

from datetime import date

import pytest

from backend.domain import development as dev
from backend.domain.development_catalog import STARTER_LISTS, STARTERS, suggestions

T = date(2026, 11, 29)
SKILL = {"kind": "skill", "title": "Kubernetes", "perspective": "today", "current_level": 1, "target_level": 3}
PRACTICE = {"kind": "practice", "title": "Read release notes", "perspective": "today", "frequency": "every week"}


def make(data, current=None, corporate=False, today=T):
    return dev.apply_changes(data, current, today, corporate)


def test_gap_and_target():
    item = make(SKILL)
    assert dev.gap(item) == 2 and not dev.is_met(item)
    assert dev.gap(make(SKILL | {"current_level": 4})) == 0
    unrated = make(SKILL | {"current_level": None})
    assert dev.gap(unrated) is None and not dev.is_met(unrated)
    practice = make(PRACTICE)
    assert practice["practice_state"] == "not-started" and practice["target_level"] is None
    assert dev.gap(practice) is None and dev.is_met(make({"practice_state": "regularly"}, practice))


@pytest.mark.parametrize("bad", [{"title": "  "}, {"title": "x" * 201}, {"perspective": "someday"}, {"kind": "hobby"},
                                 {"current_level": 5}, {"target_level": 0}, {"target_level": None},
                                 {"knowledge_area": "Cooking"}, {"starter_code": "made-up"}, {"note": "x" * 4001}])
def test_rejected_values(bad):
    with pytest.raises(ValueError):
        make(SKILL | bad)


def test_kind_is_fixed_and_achieving_needs_the_target():
    item = make(SKILL)
    with pytest.raises(ValueError, match="cannot become"):
        make({"kind": "practice"}, item)
    with pytest.raises(ValueError, match="Reach the target"):
        make({"achieved": True}, item)
    done = make({"current_level": 3, "achieved": True}, item)
    assert done["achieved_on"] == T
    assert make({"note": "x"}, done, today=date(2027, 1, 1))["achieved_on"] == T  # keeps its date
    assert make({"target_level": 4}, done)["achieved_on"] is None  # a higher target opens it again
    assert make({"achieved": False}, done)["achieved_on"] is None


def test_reviews():
    old = make(SKILL | {"perspective": "year"}, today=date(2026, 8, 31))
    assert dev.needs_review(old, T)  # 90 days
    assert not dev.needs_review(old, date(2026, 11, 28))
    assert not dev.needs_review(old | {"perspective": "future"}, T) and not dev.needs_review(old | {"perspective": "today"}, T)
    assert make({"shared": True}, old, corporate=True)["reviewed_on"] == date(2026, 8, 31)  # sharing is not a review
    assert make({"reviewed": True}, old)["reviewed_on"] == T


def test_finished_activity_asks_for_a_new_rating_once():
    activities = {"a": {"status": "done"}, "b": {"status": "planned"}}
    item = make(SKILL) | {"activity_ids": ["a", "b", "gone"], "rated_ids": []}
    assert dev.to_rerate(item, activities) == ["a"]
    assert dev.to_rerate(item | {"rated_ids": ["a"]}, activities) == []


def test_sharing():
    with pytest.raises(ValueError, match="organisation"):
        make(SKILL | {"shared": True})
    shared = make(SKILL | {"shared": True, "note": "secret"}, corporate=True) | {"id": "1", "activity_ids": ["a"]}
    private = make(SKILL | {"title": "Private"}, corporate=True)
    member = {"id": "m", "display_name": "M", "cost_center": None, "email": "m@example.test"}
    view = dev.team_view([{"member": member, "items": [shared, private]}, {"member": member, "items": [private]}])
    assert len(view) == 1 and len(view[0]["items"]) == 1
    assert set(view[0]["items"][0]) == set(dev.SHARED_FIELDS) and "note" not in dev.SHARED_FIELDS
    with pytest.raises(ValueError):
        dev.shared_view(private)


def test_sort_unrated_first_then_largest_gap():
    items = [make(SKILL | {"title": "small", "current_level": 2}), make(SKILL | {"title": "big", "current_level": 0}),
             make(SKILL | {"title": "unrated", "current_level": None})]
    assert [i["title"] for i in sorted(items, key=dev.sort_key)] == ["unrated", "big", "small"]


def test_starter_lists_are_valid():
    assert len(STARTERS) == sum(len(entries) for entries in STARTER_LISTS.values())  # codes are unique
    for item in STARTERS.values():
        saved = make(item)
        assert saved["starter_code"] == item["starter_code"] and len(item["starter_code"]) <= 64
        assert saved["current_level"] is None  # never a made-up gap
    for name in STARTER_LISTS:
        all_of_it = suggestions(name, set())
        assert {i["perspective"] for i in all_of_it} == set(dev.PERSPECTIVE_LABELS)
        assert len(suggestions(name, {all_of_it[0]["starter_code"]})) == len(all_of_it) - 1
