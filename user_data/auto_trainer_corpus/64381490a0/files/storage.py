import json
from pathlib import Path
from typing import Any

class BookmarkStore:
    def __init__(self, filepath: str = "bookmarks_data.json") -> None:
        self.path = Path(filepath)
        if not self.path.exists():
            self._write([])

    def _read(self) -> list[dict[str, Any]]:
        with self.path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _write(self, records: list[dict[str, Any]]) -> None:
        with self.path.open("w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, ensure_ascii=False)

    def add_item(self, title: str, url_or_note: str, tags: list[str]) -> dict[str, Any]:
        records = self._read()
        next_id = max((item["id"] for item in records), default=0) + 1
        entry = {
            "id": next_id,
            "title": title.strip(),
            "content": url_or_note.strip(),
            "tags": [t.strip().lower() for t in tags if t.strip()],
        }
        records.append(entry)
        self._write(records)
        return entry

    def list_items(self) -> list[dict[str, Any]]:
        return self._read()

    def search_by_tag(self, tag: str) -> list[dict[str, Any]]:
        target = tag.strip().lower()
        return [item for item in self._read() if target in item.get("tags", [])]

    def delete_item(self, item_id: int) -> bool:
        records = self._read()
        updated = [item for item in records if item["id"] != item_id]
        if len(updated) == len(records):
            return False
        self._write(updated)
        return True
