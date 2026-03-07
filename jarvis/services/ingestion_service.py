from __future__ import annotations

from datetime import datetime, timezone

from ..db_sqlite import SQLiteStore
from ..memory_vector import MemoryVectorStore
from ..schemas import ManifestEntry, SyncState


class IngestionService:
    def __init__(self, *, store: SQLiteStore, vector_store: MemoryVectorStore) -> None:
        self.store = store
        self.vector_store = vector_store

    def ingest(self, entries: list[ManifestEntry]) -> list[ManifestEntry]:
        approved_entries = [entry for entry in entries if entry.status == "approved" and entry.summary]
        for entry in approved_entries:
            entry.indexed_at = entry.indexed_at or datetime.now(timezone.utc)
            self.store.save_manifest_entry(entry)
            self.vector_store.add(
                item_id=entry.id,
                document=entry.summary or "",
                metadata={"type": entry.file_type, "wave": entry.wave, "path": entry.path},
            )
        if entries:
            self.store.save_sync_state(
                SyncState(
                    key="scanner:last_run",
                    value={
                        "status": "success",
                        "mode": "ingest",
                        "wave": entries[0].wave,
                        "total_entries": len(entries),
                        "approved_entries": len(approved_entries),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                )
            )
        return approved_entries
