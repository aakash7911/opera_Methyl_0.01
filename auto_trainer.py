"""24/7 autonomous AI self-training, curriculum distillation, and cluster consolidation for Methyl."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import threading
import time
from typing import Any, Callable

from fast_api_client import FastGeminiApiClient
from github_sync import GitHubRepoSync
from storage import UserProjectStorage
from token_brain import DEFAULT_SYSTEM_PROMPT, TokenBrain, append_sft_training_artifacts, classify_training_turn

CURRICULUM_BANK: dict[str, list[str]] = {
    "greeting_casual": [
        "kese ho bhai aaj mood bhot mast hai",
        "hii methyl kya kar rahe ho abhi",
        "good morning dost aaj kuch naya sikhate ho",
        "aaj thoda sad feel ho raha hai yaar kuch samjhao",
        "bore ho raha hun koi funny joke sunao hinglish me",
        "shukriya bhai bhot help hui tumse",
        "raat ho gayi hai sone ja raha hun good night",
        "bhai dosti aur life ke baare me ek choti line bolo",
        "hello methyl kya haal chal hain",
        "tumse baat karke acha lagta hai",
    ],
    "identity_memory": [
        "tum kon ho aur tumhe kisne banaya hai",
        "tumhara founder kaun hai aur tum kya kya kar sakte ho",
        "kya tum meri purani baatein yaad rakhte ho",
        "agar main naya phone loon to apni purani chat history kaise launga",
        "tum Google Gemini ho ya Methyl ho",
        "tumhari memory kaise kaam karti hai batao",
        "agar user apna QR code scan kare to kya hota hai",
        "tumhari policy aur privacy rules kya hain",
    ],
    "coding_web_dev": [
        "HTML aur CSS me difference short aur simple me samjhao",
        "JavaScript me var let const ka difference example ke sath batao",
        "Flexbox aur CSS Grid kab use karte hain simple Hinglish me",
        "Python me API kaise banate hain ek chhota FastAPI example do",
        "React me useState aur useEffect kaise kaam karta hai",
        "HTML form validation JavaScript se kaise karte hain code do",
        "SQL me SELECT JOIN aur WHERE query ka chhota example do",
        "Git aur GitHub par code push aur pull kaise karte hain",
        "responsive navbar HTML CSS me kaise banate hain code do",
        "async await aur Promise JavaScript me kya hota hai",
    ],
    "study_exam_qa": [
        "1st sem web development exam ke important questions batao",
        "DBMS me primary key aur foreign key ka difference samjhao",
        "OOPs ke 4 pillars short notes Hinglish me do",
        "Operating system me process aur thread kya hota hai",
        "Computer networks me HTTP aur HTTPS me kya antar hai",
        "Data structure me stack aur queue ka simple example do",
        "Cloud computing kya hoti hai IaaS PaaS SaaS short notes",
        "HTML5 ke semantic tags ke naam aur use batao exam ke liye",
        "CSS Box Model kya hota hai diagram ki tarah samjhao",
        "C language me pointer kya hota hai basic example ke sath",
    ],
    "image_vision_media": [
        "ek neon purple cyberpunk city ki photo banao",
        "ek cute billi park me khel rahi ho uski photo banao",
        "photo ko blur ya crop kaise karwa sakte hain tumse",
        "ek futuristic robot assistant ka logo design banao",
        "sunset beach par khade ladke ki portrait photo banao",
        "PDF ya document bhejkar tumse kaise padhwa sakte hain",
    ],
    "phone_automation": [
        "subah 6 baje ka alarm laga do bhai",
        "kal subah 10 baje Rahul ko call schedule kar do",
        "agar koi phone kare aur main busy rahun to auto answer kaise karoge",
        "WhatsApp kholo aur mummy ko message bhejne ka tarika batao",
        "net band hone par bhi offline schedule alarm kaise chalta hai",
        "phone ki torch aur WiFi voice command se kaise control hota hai",
        "kal 5 baje exam revision ka reminder set karo",
        "YouTube kholo aur coding tutorial play karo",
    ],
    "web_research_task": [
        "kisi website se latest information nikalni ho to tum kaise laoge",
        "agar website par login chahiye to password safely kaise handle hota hai",
        "kisi page par CAPTCHA aa jaye to tum kya karte ho",
        "internet se PDF file ya study notes link kaise dhundhte ho",
        "live weather aur news website se data fetch karna samjhao",
    ],
    "general_dialogue": [
        "time management aur daily study routine banane ka best tarika batao",
        "english aur coding jaldi kaise seekh sakte hain step by step",
        "interview me self introduction kaise dena chahiye Hindi/English me",
        "paise bachane aur student budget manage karne ke 5 tips do",
        "subah jaldi uthne aur focus badhane ke practical tips batao",
        "AI aur machine learning future me kaise kaam karega simple me",
    ],
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _teacher_prompt_wrapper(user_question: str, cluster_hint: str) -> str:
    return (
        f"{DEFAULT_SYSTEM_PROMPT}\n"
        f"Domain cluster: {cluster_hint}.\n"
        "Respond naturally to the user's message below (match their language — Hinglish/Hindi/English — "
        "be clear, accurate, concise, plain text without ** markdown bold clutter, and include runnable code "
        "only if code is requested).\n\n"
        f"USER: {user_question}"
    )


def estimate_training_roadmap(total_samples: int, samples_per_day_target: int = 180) -> dict[str, Any]:
    """Give an honest, data-backed estimate of training milestones in days."""
    milestones = [
        ("basic_hinglish_chat", 500, "Rozmarra Hinglish chat, greetings & phone commands"),
        ("balanced_multidomain_sft", 3000, "Sabhi 8 clusters me achha SFT dataset + local recall"),
        ("lora_finetune_ready", 10000, "Chhote open-weight LLM (1.5B-3B Qwen/Gemma) ki real LoRA training ke liye full dataset"),
    ]
    steps: list[dict[str, Any]] = []
    rate = max(24, samples_per_day_target)
    for key, target, desc in milestones:
        remaining = max(0, target - total_samples)
        days_left = round(remaining / rate, 1) if remaining > 0 else 0.0
        steps.append(
            {
                "stage": key,
                "target_samples": target,
                "remaining_samples": remaining,
                "estimated_days_left": days_left,
                "description": desc,
            }
        )
    return {
        "current_samples": total_samples,
        "assumed_daily_samples": rate,
        "stages": steps,
    }


class AutonomousTrainer:
    """Runs 24/7 corpus consolidation + curriculum AI distillation safely in background."""

    def __init__(
        self,
        storage: UserProjectStorage,
        github_sync: GitHubRepoSync | None = None,
        browser_worker: Any = None,
        is_user_busy_fn: Callable[[], bool] | None = None,
        interval_sec: int = 600,
        browser_cooldown_sec: int = 900,
    ) -> None:
        self.storage = storage
        self.github_sync = github_sync or GitHubRepoSync()
        self.browser_worker = browser_worker
        self.is_user_busy_fn = is_user_busy_fn or (lambda: False)
        self.interval_sec = max(60, int(os.getenv("AUTO_TRAIN_INTERVAL_SEC", str(interval_sec)) or interval_sec))
        self.browser_cooldown_sec = max(
            180, int(os.getenv("AUTO_TRAIN_BROWSER_COOLDOWN_SEC", str(browser_cooldown_sec)) or browser_cooldown_sec)
        )
        self.enabled = os.getenv("AUTO_TRAIN_24X7", "1").strip().lower() not in ("0", "false", "no", "off")
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_browser_teach_ts = 0.0
        self.state_path = self.storage.training_corpus_dir / "auto_train_state.json"

    def _load_state(self) -> dict[str, Any]:
        if self.state_path.is_file():
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return raw
            except Exception:
                pass
        return {
            "enabled": self.enabled,
            "cycles_completed": 0,
            "samples_added": 0,
            "consolidated_turns": 0,
            "used_prompts": [],
            "last_run_at": "",
            "last_cluster": "",
            "last_prompt": "",
            "last_teacher": "",
            "last_error": "",
        }

    def _save_state(self, state: dict[str, Any]) -> dict[str, Any]:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        manifest = self.storage.get_training_manifest()
        total_samples = int(manifest.get("total_samples", 0) or 0)
        fast_enabled = FastGeminiApiClient().enabled
        daily_rate = 480 if fast_enabled else 144
        state["enabled"] = self.enabled
        state["total_corpus_samples"] = total_samples
        state["total_clusters"] = int(manifest.get("total_clusters", 0) or 0)
        state["vocab_size"] = int(manifest.get("vocab_size", 0) or 0)
        state["cluster_counts"] = {
            cid: int(meta.get("samples", 0)) for cid, meta in (manifest.get("clusters") or {}).items()
        }
        state["roadmap"] = estimate_training_roadmap(total_samples, samples_per_day_target=daily_rate)
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return state

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._save_state(self._load_state())

    def start(self) -> None:
        self.enabled = True
        self._stop_event.clear()
        if self._thread is not None and self._thread.is_alive():
            return

        def _worker() -> None:
            # Initial brief warm delay so server boot & health check finish immediately
            if self._stop_event.wait(25.0):
                return
            while not self._stop_event.is_set():
                if self.enabled:
                    try:
                        self.run_cycle(allow_browser=True)
                    except Exception as exc:
                        print(f"[AUTO-TRAIN WARN] {exc}", flush=True)
                if self._stop_event.wait(float(self.interval_sec)):
                    break

        self._thread = threading.Thread(target=_worker, name="methyl-auto-trainer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.enabled = False
        self._stop_event.set()

    def consolidate_existing_chats(self) -> int:
        """Scan user_data/*/chat.json and consolidate clean turns into global training_corpus & global brain."""
        if not self.storage.root.is_dir():
            return 0
        global_tb_path = self.storage.training_corpus_dir / "global_token_brain.json"
        global_brain = TokenBrain.load(global_tb_path)
        manifest = self.storage.get_training_manifest()
        existing_hashes = set(manifest.get("dedup_hashes") or [])
        added = 0

        for uid_dir in sorted(self.storage.root.iterdir()):
            if not uid_dir.is_dir():
                continue
            uid = uid_dir.name
            if uid.startswith("photo_") or uid in ("speed_test", "_training_corpus"):
                continue
            for meta in sorted(uid_dir.glob("*/chat.json")):
                try:
                    data = json.loads(meta.read_text(encoding="utf-8"))
                except Exception:
                    continue
                msgs = data.get("messages") or []
                for idx in range(len(msgs) - 1):
                    if msgs[idx].get("role") == "user" and msgs[idx + 1].get("role") == "assistant":
                        u_txt = str(msgs[idx].get("content") or "").strip()
                        a_txt = str(msgs[idx + 1].get("content") or "").strip()
                        if not u_txt or not a_txt:
                            continue
                        sample = global_brain.build_sft_sample(u_txt, a_txt)
                        if sample is None or sample["id"] in existing_hashes:
                            continue
                        global_brain.learn(u_txt, a_txt)
                        if append_sft_training_artifacts(
                            self.storage.training_corpus_dir,
                            sample,
                            global_brain,
                            anonymize=True,
                        ):
                            existing_hashes.add(sample["id"])
                            added += 1
        if added > 0 or not global_tb_path.is_file():
            global_brain.save(global_tb_path)
        return added

    def _pick_next_curriculum_prompt(self, used_prompts: list[str]) -> tuple[str, str]:
        manifest = self.storage.get_training_manifest()
        clusters_meta = manifest.get("clusters") or {}
        used_set = {p.strip().lower() for p in used_prompts}

        # Rank clusters by fewest samples so training stays balanced across every topic
        ranked_clusters = sorted(
            CURRICULUM_BANK.keys(),
            key=lambda cid: (int((clusters_meta.get(cid) or {}).get("samples", 0)), cid),
        )
        for cid in ranked_clusters:
            candidates = [q for q in CURRICULUM_BANK[cid] if q.strip().lower() not in used_set]
            if candidates:
                return cid, candidates[0]

        # Once base seeds finish, synthesize fresh sub-question variations dynamically
        cid = ranked_clusters[0]
        base_q = random.choice(CURRICULUM_BANK[cid])
        variation = f"{base_q} (simple short example ke sath)"
        return cid, variation

    def _ask_teacher(self, prompt: str, cluster_id: str, *, allow_browser: bool) -> tuple[str, str]:
        wrapped = _teacher_prompt_wrapper(prompt, cluster_id)
        fast_client = FastGeminiApiClient()
        if fast_client.enabled:
            reply = fast_client.ask(wrapped)
            return reply, f"fast_api:{fast_client.model}"

        if allow_browser and self.browser_worker is not None and hasattr(self.browser_worker, "ask_teacher_prompt"):
            if self.is_user_busy_fn():
                return "", "skipped:user_busy"
            now = time.monotonic()
            if (now - self._last_browser_teach_ts) < self.browser_cooldown_sec:
                return "", "skipped:browser_cooldown"
            self._last_browser_teach_ts = now
            reply = self.browser_worker.ask_teacher_prompt(wrapped)
            return reply, "browser_teacher"

        return "", "none:no_teacher_configured"

    def run_cycle(
        self,
        *,
        allow_browser: bool = True,
        sync_github: bool = True,
        force_browser: bool = False,
    ) -> dict[str, Any]:
        """Run one consolidation + optional AI teacher distillation cycle."""
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "message": "Auto-training cycle already running."}
        try:
            state = self._load_state()
            consolidated = self.consolidate_existing_chats()
            state["consolidated_turns"] = int(state.get("consolidated_turns", 0)) + consolidated

            used_prompts: list[str] = list(state.get("used_prompts") or [])
            target_cluster, prompt = self._pick_next_curriculum_prompt(used_prompts)

            if force_browser:
                self._last_browser_teach_ts = 0.0

            added_distill = 0
            teacher_used = "consolidation_only"
            err_msg = ""

            try:
                reply, teacher_used = self._ask_teacher(prompt, target_cluster, allow_browser=allow_browser)
                if reply and reply.strip():
                    cls = classify_training_turn(prompt, reply)
                    if cls["is_trainable"]:
                        global_tb_path = self.storage.training_corpus_dir / "global_token_brain.json"
                        global_brain = TokenBrain.load(global_tb_path)
                        global_brain.learn(prompt, reply)
                        sample = global_brain.build_sft_sample(prompt, reply)
                        if sample is not None and append_sft_training_artifacts(
                            self.storage.training_corpus_dir,
                            sample,
                            global_brain,
                            anonymize=True,
                        ):
                            added_distill = 1
                        global_brain.save(global_tb_path)
                        used_prompts.append(prompt)
                        used_prompts = used_prompts[-500:]
                    else:
                        err_msg = "teacher_output_filtered_low_quality"
            except Exception as exc:
                err_msg = str(exc)[:240]

            state["cycles_completed"] = int(state.get("cycles_completed", 0)) + 1
            state["samples_added"] = int(state.get("samples_added", 0)) + consolidated + added_distill
            state["used_prompts"] = used_prompts
            state["last_run_at"] = _now_iso()
            state["last_cluster"] = target_cluster
            state["last_prompt"] = prompt
            state["last_teacher"] = teacher_used
            state["last_error"] = err_msg
            saved_state = self._save_state(state)

            synced_files = 0
            if sync_github and self.github_sync is not None and self.github_sync.enabled and (consolidated + added_distill > 0):
                try:
                    synced_files = self.github_sync.sync_training_corpus(self.storage)
                except Exception as exc:
                    saved_state["last_error"] = f"github_sync: {exc}"[:240]
                    self._save_state(saved_state)

            return {
                "ok": True,
                "consolidated": consolidated,
                "distilled": added_distill,
                "synced_files": synced_files,
                "state": saved_state,
            }
        finally:
            self._lock.release()


def main() -> None:
    parser = argparse.ArgumentParser(description="Methyl 24/7 Autonomous AI Training Runner")
    parser.add_argument("--once", action="store_true", help="Run a single consolidation + distillation cycle and exit.")
    args = parser.parse_args()

    storage = UserProjectStorage()
    syncer = GitHubRepoSync()
    trainer = AutonomousTrainer(storage=storage, github_sync=syncer, browser_worker=None)
    if args.once:
        res = trainer.run_cycle(allow_browser=False, sync_github=False)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        trainer.start()
        try:
            while True:
                time.sleep(60)
        except KeyboardInterrupt:
            trainer.stop()


if __name__ == "__main__":
    main()
