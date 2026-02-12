"""Evolution History Manager - Tracks all structural changes chronologically.

Manages a list of EvolutionEntry objects, providing:
- add_entry(): Add entries with auto-assigned unique ID and timestamp
- get_snapshot_at(): Retrieve structural state at a specific point in time
- export_json() / import_json(): JSON roundtrip serialization

Requirements: 7.1, 7.2, 7.3, 7.4
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.models import EvolutionEntry


class EvolutionHistoryManager:
    """Manages evolution history entries in chronological order.

    Entries are always kept sorted by timestamp. Each entry gets a unique
    ID (ev-{uuid}) and timestamp if not already provided.
    """

    def __init__(self) -> None:
        self._entries = []  # type: List[EvolutionEntry]

    @property
    def entries(self) -> List[EvolutionEntry]:
        """Return a copy of all entries in chronological order."""
        return list(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def add_entry(
        self,
        change_type: str,
        evolution_level: int,
        before_snapshot: dict,
        after_snapshot: dict,
        trigger: dict,
        energy_cost: float = 0.0,
        result: str = "success",
        proposal_ref: str = "",
        entry_id: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> EvolutionEntry:
        """Add a new entry to the evolution history.

        Auto-assigns a unique ID (ev-{uuid}) and timestamp (UTC ISO format)
        if not provided. The entry is inserted in chronological order.

        Args:
            change_type: Type of change (e.g. "scaleChange").
            evolution_level: Evolution level (1, 2, or 3).
            before_snapshot: Structural state before the change.
            after_snapshot: Structural state after the change.
            trigger: What triggered this change.
            energy_cost: Energy consumed by this change.
            result: Outcome — "success", "failed", or "rejected".
            proposal_ref: Reference to the originating proposal.
            entry_id: Optional explicit ID. Auto-generated if omitted.
            timestamp: Optional explicit timestamp. Auto-generated if omitted.

        Returns:
            The created EvolutionEntry.
        """
        if entry_id is None:
            entry_id = "ev-{}".format(uuid.uuid4().hex[:12])

        if timestamp is None:
            timestamp = datetime.now(timezone.utc).isoformat()

        entry = EvolutionEntry(
            id=entry_id,
            timestamp=timestamp,
            change_type=change_type,
            evolution_level=evolution_level,
            proposal_ref=proposal_ref,
            before_snapshot=before_snapshot,
            after_snapshot=after_snapshot,
            trigger=trigger,
            energy_cost=energy_cost,
            result=result,
        )

        # Insert in chronological order (sorted by timestamp)
        self._insert_sorted(entry)

        return entry

    def add_entry_from_object(self, entry: EvolutionEntry) -> EvolutionEntry:
        """Add an existing EvolutionEntry object to the history.

        Useful when importing or transferring entries from another source.
        The entry is inserted in chronological order.

        Args:
            entry: An EvolutionEntry to add.

        Returns:
            The same EvolutionEntry.
        """
        self._insert_sorted(entry)
        return entry

    def get_snapshot_at(self, timestamp: str) -> Optional[dict]:
        """Get the structural state snapshot at or before the given timestamp.

        Finds the latest entry whose timestamp is <= the given timestamp
        and returns its after_snapshot.

        Args:
            timestamp: ISO format timestamp string.

        Returns:
            The after_snapshot dict of the latest entry at or before the
            timestamp, or None if no entry exists at or before that time.
        """
        candidate = None  # type: Optional[EvolutionEntry]
        for entry in self._entries:
            if entry.timestamp <= timestamp:
                candidate = entry
            else:
                # Entries are sorted, so we can stop early
                break

        if candidate is not None:
            return candidate.after_snapshot
        return None

    def export_json(self) -> str:
        """Export the entire history as a JSON string.

        Returns:
            JSON string containing all entries as a list of dicts.
        """
        data = [entry.to_dict() for entry in self._entries]
        return json.dumps(data, ensure_ascii=False)

    def import_json(self, json_str: str) -> None:
        """Import history from a JSON string, replacing current entries.

        The imported entries are sorted by timestamp after loading.

        Args:
            json_str: JSON string containing a list of entry dicts.
        """
        data = json.loads(json_str)
        self._entries = []
        for item in data:
            entry = EvolutionEntry.from_dict(item)
            self._insert_sorted(entry)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _insert_sorted(self, entry: EvolutionEntry) -> None:
        """Insert an entry maintaining chronological (timestamp) order.

        Uses a simple linear scan since history lists are typically small.
        """
        pos = len(self._entries)
        for i, existing in enumerate(self._entries):
            if entry.timestamp < existing.timestamp:
                pos = i
                break
        self._entries.insert(pos, entry)
