from dataclasses import dataclass, asdict
from typing import Dict, Any

VALID_STATUSES = ("unread", "reading", "completed")

@dataclass
class Book:
    book_id: int
    title: str
    author: str
    status: str = "unread"
    rating: int | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Book":
        return cls(
            book_id=int(data["book_id"]),
            title=str(data["title"]),
            author=str(data["author"]),
            status=str(data.get("status", "unread")),
            rating=data.get("rating"),
        )
