from dataclasses import dataclass, asdict
from typing import Any

@dataclass
class Task:
    task_id: int
    title: str
    done: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        return cls(
            task_id=int(data["task_id"]),
            title=str(data["title"]),
            done=bool(data.get("done", False)),
        )
