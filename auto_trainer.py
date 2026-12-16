"""24/7 autonomous AI-to-AI self-questioning, distillation, clustering, and 0->100% Transformer training."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
import shutil
import ssl
import threading
import time
from typing import Any, Callable
import urllib.request

from fast_api_client import FastGeminiApiClient
from github_sync import GitHubRepoSync
from methyl_llm import MethylTransformerLLM
from storage import UserProjectStorage
from token_brain import DEFAULT_SYSTEM_PROMPT, TokenBrain, append_sft_training_artifacts, classify_training_turn

CURRICULUM_BANK: dict[str, list[str]] = {
    "greeting_casual": [
        "kese ho bhai aaj mood bhot mast hai",
        "नमस्ते मिथाइल! आज कैसा चल रहा है सब?",
        "hii methyl kya kar rahe ho abhi",
        "good morning dost aaj kuch naya sikhate ho",
        "aaj thoda sad feel ho raha hai yaar kuch samjhao",
        "bore ho raha hun koi funny joke sunao hinglish me",
        "shukriya bhai bhot help hui tumse",
        "hello methyl kya haal chal hain",
    ],
    "identity_memory": [
        "tum kon ho aur tumhe kisne banaya hai",
        "आप कौन हैं और आपको किसने बनाया है?",
        "tumhara founder kaun hai aur tum kya kya kar sakte ho",
        "agar main naya phone loon to apni purani chat history kaise launga",
        "tum Google Gemini ho ya Methyl ho",
        "tumhari memory kaise kaam karti hai batao",
        "tumhari policy aur privacy rules kya hain",
    ],
    "coding_web_dev": [
        "HTML aur CSS me difference short aur simple me samjhao",
        "JavaScript me var let const ka difference example ke sath batao",
        "Flexbox aur CSS Grid kab use karte hain simple Hinglish me",
        "Python me API kaise banate hain ek chhota FastAPI example do",
        "React me useState aur useEffect kaise kaam karta hai",
        "SQL me SELECT JOIN aur WHERE query ka chhota example do",
        "Git aur GitHub par code push aur pull kaise karte hain",
        "async await aur Promise JavaScript me kya hota hai",
    ],
    "detailed_code_gen": [
        "Ek complete responsive portfolio website banao detailed HTML CSS aur JS code ke sath FILE format me",
        "Write complete detailed Python FastAPI CRUD backend with SQLite authentication and error handling",
        "Ek complete detailed e-commerce product cart webpage banao add/remove total calculation ke sath full code",
        "Build a complete detailed Android Kotlin calculator or notes app MainActivity with XML layout",
        "Ek complete detailed real-time chat UI HTML CSS JavaScript me banao dark mode aur search ke sath",
        "Write complete detailed Python web scraper + JSON CSV exporter with retry and clean functions",
    ],
    "multilingual_all": [
        "हिंदी में बताओ कि आर्टिफिशियल इंटेलिजेंस कैसे सीखता है और न्यूरल नेटवर्क क्या होता है?",
        "Translate 'Knowledge grows when you practice every day' into Hindi, Hinglish, Spanish, French, and Bengali",
        "Hola amigo, explícame brevemente cómo funcionan las redes neuronales en español.",
        "Bonjour! Peux-tu expliquer la différence entre HTTP et HTTPS en français simple?",
        "বাংলায় বলো মেশিন লার্নিং কীভাবে কাজ করে।",
        "मराठीत सांगा की वेब डेव्हलपमेंट कशी शिकायची?",
        "தமிழில் விளக்குங்கள்: AI மற்றும் Python எப்படி கற்கலாம்?",
        "मुझसे हिंदी, इंग्लिश और हिंग्लिश तीनों भाषाओं में एक छोटा संवाद लिखकर दिखाओ।",
    ],
    "study_exam_qa": [
        "1st sem web development exam ke important questions batao",
        "DBMS me primary key aur foreign key ka difference samjhao",
        "OOPs ke 4 pillars short notes Hinglish me do",
        "Operating system me process aur thread kya hota hai",
        "Computer networks me HTTP aur HTTPS me kya antar hai",
        "Data structure me stack aur queue ka simple example do",
        "Cloud computing kya hoti hai IaaS PaaS SaaS short notes",
        "CSS Box Model kya hota hai exam ke liye detail me samjhao",
    ],
    "image_vision_media": [
        "ek neon purple cyberpunk city ki photo banao",
        "ek cute billi park me khel rahi ho uski photo banao",
        "photo ko blur ya crop kaise karwa sakte hain tumse",
        "ek futuristic robot assistant ka logo design banao",
        "PDF ya document bhejkar tumse kaise padhwa sakte hain",
    ],
    "phone_automation": [
        "subah 6 baje ka alarm laga do bhai",
        "kal subah 10 baje Rahul ko call schedule kar do",
        "agar koi phone kare aur main busy rahun to auto answer kaise karoge",
        "WhatsApp kholo aur mummy ko message bhejne ka tarika batao",
        "net band hone par bhi offline schedule alarm kaise chalta hai",
        "phone ki torch aur WiFi voice command se kaise control hota hai",
    ],
    "web_research_task": [
        "kisi website se latest information nikalni ho to tum kaise laoge",
        "agar kisi website par login aur session verification chahiye to safely kaise kaam hota hai",
        "kisi page par CAPTCHA aa jaye to tum kya karte ho",
        "internet se PDF file ya study notes link kaise dhundhte ho",
    ],
    "general_dialogue": [
        "time management aur daily study routine banane ka best tarika batao",
        "english aur coding jaldi kaise seekh sakte hain step by step",
        "interview me self introduction kaise dena chahiye Hindi English me",
        "AI aur machine learning future me kaise kaam karega simple me",
    ],
}

TARGET_LANGUAGES = [
    "Hinglish",
    "Hindi (Devanagari)",
    "English",
    "Spanish",
    "French",
    "Bengali",
    "Marathi",
    "Tamil",
    "Japanese",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _self_play_qa_prompt(cluster_id: str, language: str, recent_questions: list[str]) -> str:
    avoid = "; ".join(q[:60] for q in recent_questions[-6:])
    detail_rule = (
        "Make QUESTION ask for complete, detailed, runnable code (multi-file `FILE: path` + code blocks) and write the full detailed code in ANSWER."
        if cluster_id in ("detailed_code_gen", "coding_web_dev")
        else "Make QUESTION a realistic helpful user question and write a thorough, natural ANSWER."
    )
    return (
        f"{DEFAULT_SYSTEM_PROMPT}\n"
        f"Task: Create 1 brand-new training pair in {language} for domain '{cluster_id}'. "
        f"{detail_rule} Do NOT repeat: [{avoid}].\n"
        "Output STRICTLY in this exact format:\n"
        "QUESTION: <user question here>\n"
        "ANSWER: <Methyl's full detailed answer here>"
    )


def _parse_self_play_qa(raw_text: str) -> tuple[str, str] | None:
    txt = (raw_text or "").strip()
    m = re.search(r"QUESTION:\s*(.+?)\n+ANSWER:\s*([\s\S]+)$", txt, flags=re.IGNORECASE)
    if not m:
        return None
    q = re.sub(r"\s+", " ", m.group(1)).strip().strip('"\'`')
    a = m.group(2).strip()
    if len(q) < 6 or len(a) < 12:
        return None
    return q[:400], a


def _teacher_prompt_wrapper(user_question: str, cluster_hint: str) -> str:
    detail_rule = (
        "Provide complete, thorough, well-structured runnable code (use `FILE: path` + code blocks for multi-file projects) with clear explanation."
        if cluster_hint in ("detailed_code_gen", "coding_web_dev")
        else "Provide a clear, thorough, helpful answer."
    )
    return (
        f"{DEFAULT_SYSTEM_PROMPT}\n"
        f"Domain cluster: {cluster_hint}.\n"
        f"Match the user's language (Hindi, Hinglish, English, or any world language they ask in). {detail_rule} "
        "Keep prose clean without ** markdown bold clutter.\n\n"
        f"USER: {user_question}"
    )


def estimate_training_roadmap(total_samples: int, samples_per_day_target: int = 180) -> dict[str, Any]:
    """Give an honest, data-backed estimate of training milestones in days."""
    milestones = [
        ("basic_hinglish_chat", 500, "Rozmarra Hindi/Hinglish/English chat, greetings & phone commands"),
        ("balanced_multidomain_sft", 3000, "Sabhi 10 clusters & languages me balanced SFT dataset + local recall"),
        ("lora_finetune_ready", 10000, "Open-weight LLM (1.5B-3B Qwen/Gemma) ki full GPU LoRA/SFT training ready"),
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
    """Runs 24/7 AI-to-AI question synthesis, teacher distillation, clustering, and 0->100% LLM training."""

    def __init__(
        self,
        storage: UserProjectStorage,
        github_sync: GitHubRepoSync | None = None,
        browser_worker: Any = None,
        is_user_busy_fn: Callable[[], bool] | None = None,
        interval_sec: int = 300,
        browser_cooldown_sec: int = 240,
        render_teacher_url: str = "",
    ) -> None:
        self.storage = storage
        self.github_sync = github_sync or GitHubRepoSync()
        self.browser_worker = browser_worker
        self.is_user_busy_fn = is_user_busy_fn or (lambda: False)
        self.interval_sec = max(60, int(os.getenv("AUTO_TRAIN_INTERVAL_SEC", str(interval_sec)) or interval_sec))
        self.browser_cooldown_sec = max(
            120, int(os.getenv("AUTO_TRAIN_BROWSER_COOLDOWN_SEC", str(browser_cooldown_sec)) or browser_cooldown_sec)
        )
        self.render_teacher_url = (render_teacher_url or os.getenv("AUTO_TRAIN_RENDER_URL", "")).strip().rstrip("/")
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
            "started_from_zero": True,
            "cycles_completed": 0,
            "samples_added": 0,
            "ai_generated_questions": 0,
            "consolidated_turns": 0,
            "used_prompts": [],
            "last_run_at": "",
            "last_cluster": "",
            "last_language": "",
            "last_prompt": "",
            "last_teacher": "",
            "last_error": "",
        }

    def _save_state(self, state: dict[str, Any], llm: MethylTransformerLLM | None = None) -> dict[str, Any]:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        manifest = self.storage.get_training_manifest()
        total_samples = int(manifest.get("total_samples", 0) or 0)
        fast_enabled = FastGeminiApiClient().enabled
        daily_rate = 480 if fast_enabled else 180
        llm_obj = llm or MethylTransformerLLM.load_checkpoint(self.storage.training_corpus_dir)

        state["enabled"] = self.enabled
        state["total_corpus_samples"] = total_samples
        state["total_clusters"] = int(manifest.get("total_clusters", 0) or 0)
        state["vocab_size"] = int(manifest.get("vocab_size", 0) or 0)
        state["cluster_counts"] = {
            cid: int(meta.get("samples", 0)) for cid, meta in (manifest.get("clusters") or {}).items()
        }
        state["llm_progress"] = llm_obj.progress_summary()
        state["roadmap"] = estimate_training_roadmap(total_samples, samples_per_day_target=daily_rate)
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return state

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._save_state(self._load_state())

    def reset_from_zero(self) -> dict[str, Any]:
        """Reset training_corpus and neural LLM weights cleanly to 0% while preserving user chats."""
        with self._lock:
            cdir = self.storage.training_corpus_dir
            if cdir.exists():
                shutil.rmtree(cdir, ignore_errors=True)
            cdir.mkdir(parents=True, exist_ok=True)
            (cdir / "clusters").mkdir(parents=True, exist_ok=True)

            # Initialize empty 0% manifest, 0% TokenBrain, and fresh 0% Transformer weights
            TokenBrain().save(cdir / "global_token_brain.json")
            llm = MethylTransformerLLM()
            llm.save_checkpoint(cdir)

            fresh_state = {
                "enabled": True,
                "started_from_zero": True,
                "reset_at": _now_iso(),
                "cycles_completed": 0,
                "samples_added": 0,
                "ai_generated_questions": 0,
                "consolidated_turns": 0,
                "used_prompts": [],
                "last_run_at": "",
                "last_cluster": "",
                "last_language": "",
                "last_prompt": "",
                "last_teacher": "",
                "last_error": "",
            }
            saved = self._save_state(fresh_state, llm=llm)
            return {"ok": True, "reset": True, "state": saved}

    def start(self) -> None:
        self.enabled = True
        self._stop_event.clear()
        if self._thread is not None and self._thread.is_alive():
            return

        def _worker() -> None:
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
        """Scan user_data/*/chat.json, cluster clean turns, and update neural LLM + global corpus."""
        if not self.storage.root.is_dir():
            return 0
        global_tb_path = self.storage.training_corpus_dir / "global_token_brain.json"
        global_brain = TokenBrain.load(global_tb_path)
        llm = MethylTransformerLLM.load_checkpoint(self.storage.training_corpus_dir)
        manifest = self.storage.get_training_manifest()
        existing_hashes = set(manifest.get("dedup_hashes") or [])
        added = 0

        for uid_dir in sorted(self.storage.root.iterdir()):
            if not uid_dir.is_dir():
                continue
            uid = uid_dir.name
            if uid.startswith("photo_") or uid in ("speed_test", "_training_corpus", "auto_trainer_corpus"):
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
                            llm.train_turn(
                                u_txt,
                                a_txt,
                                cluster=str(sample.get("cluster") or "general_dialogue"),
                                language=str(sample.get("language") or "hinglish"),
                            )
                            existing_hashes.add(sample["id"])
                            added += 1
        if added > 0 or not global_tb_path.is_file():
            global_brain.save(global_tb_path)
            llm.save_checkpoint(self.storage.training_corpus_dir)
        return added

    def _pick_target_cluster_and_language(self, used_prompts: list[str], cycle_idx: int) -> tuple[str, str, str]:
        manifest = self.storage.get_training_manifest()
        clusters_meta = manifest.get("clusters") or {}
        used_set = {p.strip().lower() for p in used_prompts}

        ranked_clusters = sorted(
            CURRICULUM_BANK.keys(),
            key=lambda cid: (int((clusters_meta.get(cid) or {}).get("samples", 0)), cid),
        )
        target_cluster = ranked_clusters[0]
        target_lang = TARGET_LANGUAGES[cycle_idx % len(TARGET_LANGUAGES)]
        for cid in ranked_clusters:
            candidates = [q for q in CURRICULUM_BANK[cid] if q.strip().lower() not in used_set]
            if candidates:
                return cid, candidates[0], target_lang

        base_q = random.choice(CURRICULUM_BANK[target_cluster])
        return target_cluster, f"{base_q} ({target_lang} me detailed example ke sath)", target_lang

    def _ask_render_workflow(self, prompt: str) -> str:
        """Query the live Render server /api/jobs workflow so Render Gemini feeds 24/7 training."""
        base = self.render_teacher_url
        if not base:
            return ""
        ctx = ssl._create_unverified_context()
        post_req = urllib.request.Request(
            f"{base}/api/jobs",
            data=json.dumps({"mode": "chat", "prompt": prompt, "user_id": "auto_trainer_corpus"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(post_req, timeout=45, context=ctx) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        job_id = str(created.get("job_id") or "").strip()
        if not job_id:
            return ""

        deadline = time.monotonic() + 150.0
        while time.monotonic() < deadline:
            time.sleep(3.0)
            poll_req = urllib.request.Request(f"{base}/api/jobs/{job_id}", method="GET")
            with urllib.request.urlopen(poll_req, timeout=25, context=ctx) as presp:
                jdata = json.loads(presp.read().decode("utf-8"))
            status = str(jdata.get("status") or "")
            if status == "completed":
                return str(jdata.get("reply_text") or "").strip()
            if status == "error":
                raise RuntimeError(str(jdata.get("error") or "Render workflow job failed"))
        raise RuntimeError("Render workflow job poll timeout")

    def _ask_raw_teacher(self, prompt: str, *, allow_browser: bool, bypass_cooldown: bool = False) -> tuple[str, str]:
        fast_client = FastGeminiApiClient()
        if fast_client.enabled:
            reply = fast_client.ask(prompt)
            return reply, f"fast_api:{fast_client.model}"

        if allow_browser and self.browser_worker is not None and hasattr(self.browser_worker, "ask_teacher_prompt"):
            if self.is_user_busy_fn():
                return "", "skipped:user_busy"
            now = time.monotonic()
            if not bypass_cooldown and (now - self._last_browser_teach_ts) < self.browser_cooldown_sec:
                return "", "skipped:browser_cooldown"
            self._last_browser_teach_ts = now
            reply = self.browser_worker.ask_teacher_prompt(prompt)
            return reply, "browser_teacher"

        if self.render_teacher_url:
            reply = self._ask_render_workflow(prompt)
            return reply, "render_workflow_teacher"

        return "", "none:no_teacher_configured"

    def run_cycle(
        self,
        *,
        allow_browser: bool = True,
        sync_github: bool = True,
        force_browser: bool = False,
        consolidate_user_chats: bool = True,
    ) -> dict[str, Any]:
        """Run one 24x7 step: auto-generate question + teacher answer + train neural LLM + sync."""
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "message": "Auto-training cycle already running."}
        try:
            state = self._load_state()
            consolidated = self.consolidate_existing_chats() if consolidate_user_chats else 0
            state["consolidated_turns"] = int(state.get("consolidated_turns", 0)) + consolidated

            used_prompts: list[str] = list(state.get("used_prompts") or [])
            cycle_num = int(state.get("cycles_completed", 0))
            target_cluster, fallback_prompt, target_lang = self._pick_target_cluster_and_language(used_prompts, cycle_num)

            if force_browser:
                self._last_browser_teach_ts = 0.0

            added_distill = 0
            ai_q_count = 0
            teacher_used = "consolidation_only"
            err_msg = ""
            actual_prompt = fallback_prompt
            llm = MethylTransformerLLM.load_checkpoint(self.storage.training_corpus_dir)

            try:
                # Synthesize brand-new AI QUESTION + ANSWER when alternating cycles or after seeds
                use_self_play = (cycle_num % 2 == 1) or len(used_prompts) >= 10
                reply = ""
                if use_self_play:
                    raw_qa, teacher_used = self._ask_raw_teacher(
                        _self_play_qa_prompt(target_cluster, target_lang, used_prompts),
                        allow_browser=allow_browser,
                        bypass_cooldown=force_browser,
                    )
                    parsed = _parse_self_play_qa(raw_qa)
                    if parsed is not None:
                        cand_q, cand_a = parsed
                        if cand_q.lower() not in {p.lower() for p in used_prompts}:
                            actual_prompt = cand_q
                            reply = cand_a
                            ai_q_count = 1
                if not reply:
                    reply, teacher_used = self._ask_raw_teacher(
                        _teacher_prompt_wrapper(actual_prompt, target_cluster),
                        allow_browser=allow_browser,
                        bypass_cooldown=force_browser,
                    )
                if reply and reply.strip():
                    cls = classify_training_turn(actual_prompt, reply)
                    if cls["is_trainable"]:
                        global_tb_path = self.storage.training_corpus_dir / "global_token_brain.json"
                        global_brain = TokenBrain.load(global_tb_path)
                        global_brain.learn(actual_prompt, reply)
                        sample = global_brain.build_sft_sample(actual_prompt, reply)
                        if sample is not None and append_sft_training_artifacts(
                            self.storage.training_corpus_dir,
                            sample,
                            global_brain,
                            anonymize=True,
                        ):
                            added_distill = 1
                        llm.train_turn(
                            actual_prompt,
                            reply,
                            cluster=str((sample or {}).get("cluster") or target_cluster),
                            language=str((sample or {}).get("language") or cls["language"]),
                        )
                        global_brain.save(global_tb_path)
                        llm.save_checkpoint(self.storage.training_corpus_dir)
                        used_prompts.append(actual_prompt)
                        used_prompts = used_prompts[-500:]
                    else:
                        err_msg = "teacher_output_filtered_low_quality"
            except Exception as exc:
                err_msg = str(exc)[:240]

            state["cycles_completed"] = cycle_num + 1
            state["samples_added"] = int(state.get("samples_added", 0)) + consolidated + added_distill
            state["ai_generated_questions"] = int(state.get("ai_generated_questions", 0)) + ai_q_count
            state["used_prompts"] = used_prompts
            state["last_run_at"] = _now_iso()
            state["last_cluster"] = target_cluster
            state["last_language"] = target_lang
            state["last_prompt"] = actual_prompt
            state["last_teacher"] = teacher_used
            state["last_error"] = err_msg
            saved_state = self._save_state(state, llm=llm)

            synced_files = 0
            if sync_github and self.github_sync is not None and self.github_sync.enabled and (consolidated + added_distill > 0):
                try:
                    synced_files = self.github_sync.sync_training_corpus(self.storage)
                except Exception as exc:
                    saved_state["last_error"] = f"github_sync: {exc}"[:240]
                    self._save_state(saved_state, llm=llm)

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
    parser = argparse.ArgumentParser(description="Methyl 24/7 Autonomous AI Training Runner (0%% -> 100%%)")
    parser.add_argument("--once", action="store_true", help="Run single batch and exit.")
    parser.add_argument("--cycles", type=int, default=1, help="Number of sequential cycles to run in --once mode.")
    parser.add_argument("--cycle-sleep", type=int, default=30, help="Seconds between cycles in --once multi-cycle mode.")
    parser.add_argument("--reset-zero", action="store_true", help="Reset training corpus & LLM weights to zero.")
    parser.add_argument("--use-browser", action="store_true", help="Allow BrowserWorker teacher in CLI mode.")
    parser.add_argument("--use-render", default="", help="Render URL to query live workflow as 24/7 teacher.")
    parser.add_argument("--sync", action="store_true", help="Push updated training_corpus to GitHub if token set.")
    args = parser.parse_args()

    storage = UserProjectStorage()
    syncer = GitHubRepoSync()
    bw = None
    if args.use_browser:
        from browser_worker import BrowserWorker

        bw = BrowserWorker()

    trainer = AutonomousTrainer(
        storage=storage,
        github_sync=syncer,
        browser_worker=bw,
        render_teacher_url=args.use_render,
    )
    if args.reset_zero:
        res = trainer.reset_from_zero()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if not args.once:
            return

    if args.once:
        total = max(1, int(args.cycles or 1))
        for idx in range(total):
            res = trainer.run_cycle(
                allow_browser=args.use_browser,
                sync_github=args.sync,
                force_browser=args.use_browser,
                consolidate_user_chats=(not args.reset_zero) and idx == 0,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            if idx + 1 < total:
                time.sleep(max(1, int(args.cycle_sleep or 30)))
    else:
        trainer.start()
        try:
            while True:
                time.sleep(60)
        except KeyboardInterrupt:
            trainer.stop()


if __name__ == "__main__":
    main()
