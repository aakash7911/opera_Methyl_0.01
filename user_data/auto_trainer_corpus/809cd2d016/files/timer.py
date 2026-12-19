import time
from typing import Callable, Optional

class PomodoroTimer:
    def __init__(self, work_minutes: int = 25, break_minutes: int = 5, tick_seconds: int = 1) -> None:
        self.work_seconds = max(1, int(work_minutes * 60))
        self.break_seconds = max(1, int(break_minutes * 60))
        self.tick_seconds = max(1, tick_seconds)

    def run_countdown(
        self,
        total_seconds: int,
        label: str,
        on_tick: Optional[Callable[[int, str], None]] = None,
    ) -> None:
        remaining = total_seconds
        while remaining > 0:
            mins, secs = divmod(remaining, 60)
            formatted = f"{mins:02d}:{secs:02d}"
            if on_tick:
                on_tick(remaining, formatted)
            else:
                print(f"\r[{label}] 残り時間: {formatted}", end="", flush=True)
            sleep_for = min(self.tick_seconds, remaining)
            time.sleep(sleep_for)
            remaining -= sleep_for
        print(f"\r[{label}] 完了しました!          ")

    def start_work_session(self, task_title: str) -> None:
        self.run_countdown(self.work_seconds, f"作業中: {task_title}")

    def start_break_session(self) -> None:
        self.run_countdown(self.break_seconds, "休憩中")
