"""Property-based tests and unit tests for the Evolution History Manager.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4**

Property 12: 進化履歴の完全性と時系列順序
  For any history, entries are in chronological order and contain all required fields.

Property 13: ポイントインタイム取得
  For any history and point in time, the latest snapshot at or before that time is retrievable.
"""

from __future__ import annotations

import json

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.history.manager import EvolutionHistoryManager
from src.models import EvolutionEntry


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

safe_text = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-_"),
    min_size=1,
    max_size=20,
)

change_types = st.sampled_from([
    "scaleChange", "cacheAdjustment", "retryOptimization",
    "concurrencyAdjustment", "dependencyUpdate", "schemaChange",
])

evolution_levels = st.sampled_from([1, 2, 3])

results = st.sampled_from(["success", "failed", "rejected"])

non_negative_float = st.floats(
    min_value=0.0, max_value=1e4, allow_nan=False, allow_infinity=False,
)

# Generate ISO timestamps in a controlled range for deterministic ordering
timestamps = st.integers(
    min_value=1_600_000_000, max_value=1_700_000_000,
).map(lambda ts: "2{:03d}-{:02d}-{:02d}T{:02d}:{:02d}:{:02d}+00:00".format(
    # Derive date components from the integer to get valid ISO strings
    # that sort lexicographically == chronologically
    (ts // 10000000) % 100,
    (ts // 100000) % 12 + 1,
    (ts // 1000) % 28 + 1,
    (ts // 100) % 24,
    (ts // 10) % 60,
    ts % 60,
))

simple_dict = st.fixed_dictionaries({
    "key": safe_text,
})

trigger_dict = st.fixed_dictionaries({
    "type": st.sampled_from(["metric", "proposal", "manual"]),
    "detail": safe_text,
})


@st.composite
def evolution_entries(draw):
    """Generate a valid EvolutionEntry for property testing."""
    return {
        "change_type": draw(change_types),
        "evolution_level": draw(evolution_levels),
        "before_snapshot": draw(simple_dict),
        "after_snapshot": draw(simple_dict),
        "trigger": draw(trigger_dict),
        "energy_cost": draw(non_negative_float),
        "result": draw(results),
        "timestamp": draw(timestamps),
    }


@st.composite
def entry_lists(draw, min_size=1, max_size=10):
    """Generate a list of entry kwargs for building a history."""
    n = draw(st.integers(min_value=min_size, max_value=max_size))
    return [draw(evolution_entries()) for _ in range(n)]


# ---------------------------------------------------------------------------
# Property 12: 進化履歴の完全性と時系列順序
# **Validates: Requirements 7.1, 7.2**
# ---------------------------------------------------------------------------

class TestEvolutionHistoryCompletenessAndOrder:
    """Property 12: 進化履歴の完全性と時系列順序

    For any history, entries are in chronological order and each entry
    contains a unique ID, timestamp, change type, content, and trigger info.
    """

    @given(items=entry_lists(min_size=1, max_size=15))
    @settings(max_examples=100)
    def test_entries_are_chronologically_ordered(self, items):
        """All entries must be stored in chronological (timestamp) order."""
        manager = EvolutionHistoryManager()

        for kwargs in items:
            manager.add_entry(**kwargs)

        entries = manager.entries
        for i in range(len(entries) - 1):
            assert entries[i].timestamp <= entries[i + 1].timestamp

    @given(items=entry_lists(min_size=1, max_size=15))
    @settings(max_examples=100)
    def test_entries_contain_required_fields(self, items):
        """Every entry must have unique ID, timestamp, change_type, trigger, and snapshots."""
        manager = EvolutionHistoryManager()

        for kwargs in items:
            manager.add_entry(**kwargs)

        entries = manager.entries
        ids = set()

        for entry in entries:
            # Unique ID starting with "ev-"
            assert entry.id.startswith("ev-")
            assert entry.id not in ids
            ids.add(entry.id)

            # Required fields present and non-empty
            assert len(entry.timestamp) > 0
            assert len(entry.change_type) > 0
            assert isinstance(entry.trigger, dict)
            assert isinstance(entry.before_snapshot, dict)
            assert isinstance(entry.after_snapshot, dict)
            assert entry.evolution_level in (1, 2, 3)
            assert entry.result in ("success", "failed", "rejected")


# ---------------------------------------------------------------------------
# Property 13: ポイントインタイム取得
# **Validates: Requirements 7.3**
# ---------------------------------------------------------------------------

class TestPointInTimeRetrieval:
    """Property 13: ポイントインタイム取得

    For any history and point in time, the latest snapshot at or before
    that time is retrievable.
    """

    @given(items=entry_lists(min_size=1, max_size=10), query_ts=timestamps)
    @settings(max_examples=100)
    def test_snapshot_at_returns_latest_before_or_at_timestamp(self, items, query_ts):
        """get_snapshot_at returns the after_snapshot of the latest entry <= query time."""
        manager = EvolutionHistoryManager()

        for kwargs in items:
            manager.add_entry(**kwargs)

        result = manager.get_snapshot_at(query_ts)
        entries = manager.entries

        # Find expected: latest entry with timestamp <= query_ts
        expected_entry = None
        for entry in entries:
            if entry.timestamp <= query_ts:
                expected_entry = entry

        if expected_entry is None:
            assert result is None
        else:
            assert result == expected_entry.after_snapshot

    @given(items=entry_lists(min_size=1, max_size=10))
    @settings(max_examples=100)
    def test_snapshot_at_far_future_returns_last_entry(self, items):
        """Querying far in the future returns the last entry's snapshot."""
        manager = EvolutionHistoryManager()

        for kwargs in items:
            manager.add_entry(**kwargs)

        far_future = "9999-12-31T23:59:59+00:00"
        result = manager.get_snapshot_at(far_future)

        entries = manager.entries
        assert result == entries[-1].after_snapshot

    @given(items=entry_lists(min_size=1, max_size=10))
    @settings(max_examples=100)
    def test_snapshot_at_far_past_returns_none(self, items):
        """Querying before all entries returns None."""
        manager = EvolutionHistoryManager()

        for kwargs in items:
            manager.add_entry(**kwargs)

        far_past = "1000-01-01T00:00:00+00:00"
        result = manager.get_snapshot_at(far_past)

        assert result is None


# ---------------------------------------------------------------------------
# Unit tests: EvolutionHistoryManager
# ---------------------------------------------------------------------------

class TestEvolutionHistoryManagerUnit:
    """Unit tests for EvolutionHistoryManager core functionality."""

    def test_add_entry_auto_id_and_timestamp(self):
        """add_entry auto-assigns ID and timestamp when not provided."""
        manager = EvolutionHistoryManager()
        entry = manager.add_entry(
            change_type="scaleChange",
            evolution_level=1,
            before_snapshot={"replicas": 3},
            after_snapshot={"replicas": 5},
            trigger={"type": "metric", "detail": "cpu 82%"},
        )

        assert entry.id.startswith("ev-")
        assert len(entry.timestamp) > 0
        assert entry.change_type == "scaleChange"
        assert entry.evolution_level == 1
        assert len(manager) == 1

    def test_add_entry_explicit_id_and_timestamp(self):
        """add_entry uses provided ID and timestamp."""
        manager = EvolutionHistoryManager()
        entry = manager.add_entry(
            change_type="cacheAdjustment",
            evolution_level=1,
            before_snapshot={},
            after_snapshot={"cache": "enabled"},
            trigger={"type": "manual", "detail": "operator"},
            entry_id="ev-custom-001",
            timestamp="2024-01-15T10:00:00+00:00",
        )

        assert entry.id == "ev-custom-001"
        assert entry.timestamp == "2024-01-15T10:00:00+00:00"

    def test_entries_sorted_by_timestamp(self):
        """Entries are always in chronological order regardless of insertion order."""
        manager = EvolutionHistoryManager()

        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={"v": 3},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T12:00:00+00:00",
        )
        manager.add_entry(
            change_type="cacheAdjustment", evolution_level=1,
            before_snapshot={}, after_snapshot={"v": 1},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T08:00:00+00:00",
        )
        manager.add_entry(
            change_type="retryOptimization", evolution_level=1,
            before_snapshot={}, after_snapshot={"v": 2},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T10:00:00+00:00",
        )

        entries = manager.entries
        assert entries[0].after_snapshot == {"v": 1}
        assert entries[1].after_snapshot == {"v": 2}
        assert entries[2].after_snapshot == {"v": 3}

    def test_get_snapshot_at_exact_match(self):
        """get_snapshot_at returns snapshot when timestamp matches exactly."""
        manager = EvolutionHistoryManager()

        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={"replicas": 3},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T10:00:00+00:00",
        )
        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={"replicas": 5},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T12:00:00+00:00",
        )

        result = manager.get_snapshot_at("2024-01-15T10:00:00+00:00")
        assert result == {"replicas": 3}

    def test_get_snapshot_at_between_entries(self):
        """get_snapshot_at returns the latest entry before the query time."""
        manager = EvolutionHistoryManager()

        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={"replicas": 3},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T10:00:00+00:00",
        )
        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={"replicas": 5},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T14:00:00+00:00",
        )

        result = manager.get_snapshot_at("2024-01-15T12:00:00+00:00")
        assert result == {"replicas": 3}

    def test_get_snapshot_at_before_all_entries(self):
        """get_snapshot_at returns None when query is before all entries."""
        manager = EvolutionHistoryManager()

        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={"replicas": 3},
            trigger={"type": "metric", "detail": ""},
            timestamp="2024-01-15T10:00:00+00:00",
        )

        result = manager.get_snapshot_at("2024-01-01T00:00:00+00:00")
        assert result is None

    def test_get_snapshot_at_empty_history(self):
        """get_snapshot_at returns None for empty history."""
        manager = EvolutionHistoryManager()
        result = manager.get_snapshot_at("2024-01-15T10:00:00+00:00")
        assert result is None

    def test_export_import_json_roundtrip(self):
        """export_json/import_json roundtrip preserves all data (Req 7.4)."""
        manager = EvolutionHistoryManager()

        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={"replicas": 3}, after_snapshot={"replicas": 5},
            trigger={"type": "metric", "detail": "cpu 82%"},
            energy_cost=0.05, result="success",
            entry_id="ev-001", timestamp="2024-01-15T10:00:00+00:00",
        )
        manager.add_entry(
            change_type="dependencyUpdate", evolution_level=2,
            before_snapshot={"dep": "v1"}, after_snapshot={"dep": "v2"},
            trigger={"type": "proposal", "detail": "upgrade"},
            energy_cost=0.10, result="success",
            entry_id="ev-002", timestamp="2024-01-15T12:00:00+00:00",
        )

        exported = manager.export_json()

        # Import into a new manager
        restored = EvolutionHistoryManager()
        restored.import_json(exported)

        assert len(restored) == 2

        for orig, rest in zip(manager.entries, restored.entries):
            assert orig.id == rest.id
            assert orig.timestamp == rest.timestamp
            assert orig.change_type == rest.change_type
            assert orig.evolution_level == rest.evolution_level
            assert orig.before_snapshot == rest.before_snapshot
            assert orig.after_snapshot == rest.after_snapshot
            assert orig.trigger == rest.trigger
            assert orig.energy_cost == rest.energy_cost
            assert orig.result == rest.result

    def test_export_json_empty_history(self):
        """export_json on empty history returns empty JSON array."""
        manager = EvolutionHistoryManager()
        exported = manager.export_json()
        assert json.loads(exported) == []

    def test_import_json_replaces_existing(self):
        """import_json replaces any existing entries."""
        manager = EvolutionHistoryManager()

        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={},
            trigger={"type": "metric", "detail": ""},
        )
        assert len(manager) == 1

        # Import different data
        data = [{
            "id": "ev-new",
            "timestamp": "2024-06-01T00:00:00+00:00",
            "change_type": "cacheAdjustment",
            "evolution_level": 1,
            "proposal_ref": "",
            "before_snapshot": {},
            "after_snapshot": {"cache": True},
            "trigger": {"type": "manual", "detail": "test"},
            "energy_cost": 0.0,
            "result": "success",
        }]
        manager.import_json(json.dumps(data))

        assert len(manager) == 1
        assert manager.entries[0].id == "ev-new"

    def test_add_entry_from_object(self):
        """add_entry_from_object inserts an existing EvolutionEntry."""
        manager = EvolutionHistoryManager()

        entry = EvolutionEntry(
            id="ev-ext-001",
            timestamp="2024-03-01T00:00:00+00:00",
            change_type="scaleChange",
            evolution_level=1,
            proposal_ref="p-001",
            before_snapshot={"r": 1},
            after_snapshot={"r": 2},
            trigger={"type": "metric", "detail": "load"},
            energy_cost=0.01,
            result="success",
        )

        returned = manager.add_entry_from_object(entry)
        assert returned is entry
        assert len(manager) == 1
        assert manager.entries[0].id == "ev-ext-001"

    def test_len(self):
        """__len__ returns the number of entries."""
        manager = EvolutionHistoryManager()
        assert len(manager) == 0

        manager.add_entry(
            change_type="scaleChange", evolution_level=1,
            before_snapshot={}, after_snapshot={},
            trigger={"type": "metric", "detail": ""},
        )
        assert len(manager) == 1
