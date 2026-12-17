"""Unit tests for per-user storage, conversation memory, and GitHub sync."""

from __future__ import annotations

import io
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

from PIL import Image

from code_utils import enforce_founder_identity, extract_chat_reply_and_files
from config import WorkflowConfig
from github_sync import GitHubRepoSync
from image_generator import detect_image_generation_intent
from storage import UserProjectStorage
from workflow import CodeGenerationWorkflow


class FakeChatClient:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.responses.pop(0)

    def new_chat(self) -> None:
        return None


class TestStorageAndMemoryChat(unittest.TestCase):
    def test_extract_chat_reply_without_and_with_code(self) -> None:
        prose_only, files_empty = extract_chat_reply_and_files(
            "Bilkul! Main theek hun, batao kya banana hai?\n\n"
            "(Tip: Signing in to a Google Account lets you save your chat history and easily pick up right where you left off later.)"
        )
        self.assertEqual(files_empty, [])
        self.assertIn("Bilkul", prose_only)
        self.assertNotIn("Signing in to a Google Account", prose_only)

        with_code, files = extract_chat_reply_and_files(
            "Ye raha login page:\n\nFILE: index.html\n```html\n<h1>Login</h1>\n```"
        )
        self.assertEqual(files, [("index.html", "<h1>Login</h1>\n")])
        self.assertIn("Ye raha login page", with_code)

    def test_multi_turn_memory_and_single_project_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            cfg = WorkflowConfig(output_root=Path(tmp))
            client = FakeChatClient(
                [
                    "Namaste Akash! Main Methyl hun, kaise madad karun?",
                    "Ye raha aapka page:\n\nFILE: index.html\n```html\n<h1>V1</h1>\n```",
                    "Maine dark mode add kar diya:\n\nFILE: index.html\n```html\n<h1 style='color:#a855f7'>V2</h1>\n```",
                ]
            )
            wf = CodeGenerationWorkflow(client=client, config=cfg)  # type: ignore[arg-type]

            r1, f1 = wf.run_chat_turn("akash", "chat1", "Hi Methyl", storage)
            self.assertIn("Namaste Akash", r1)
            self.assertEqual(f1, [])

            r2, f2 = wf.run_chat_turn("akash", "chat1", "Ek HTML page bnao", storage)
            self.assertEqual(f2, ["index.html"])

            r3, f3 = wf.run_chat_turn("akash", "chat1", "Isme purple color lagao", storage)
            self.assertEqual(f3, ["index.html"])

            # Verify third prompt included previous conversation timestamps & V1 code
            self.assertIn("Hi Methyl", client.prompts[2])
            self.assertIn("<h1>V1</h1>", client.prompts[2])

            # Verify only one unified project file exists and has V2 content
            files = storage.list_project_files("akash", "chat1")
            self.assertEqual(files, ["index.html"])
            content = storage.read_project_file("akash", "chat1", "index.html")
            self.assertIn("V2", content or "")

            chat = storage.get_chat("akash", "chat1")
            self.assertIsNotNone(chat)
            self.assertEqual(len(chat["messages"]), 6)

    def test_github_sync_disabled_without_token(self) -> None:
        sync = GitHubRepoSync(token="", repo="aakash7911/opera_Methyl_0.01")
        self.assertFalse(sync.enabled)
        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            self.assertFalse(sync.sync_chat(storage, "akash", "c1"))

    def test_github_sync_hash_cache_and_conflict_retry(self) -> None:
        import urllib.error
        sync = GitHubRepoSync(token="ghp_test_123456", repo="aakash7911/opera_Methyl_0.01")
        self.assertTrue(sync.enabled)

        calls: list[tuple[str, str]] = []

        def fake_request(method: str, api_path: str, payload: dict | None = None):
            calls.append((method, api_path))
            if method == "GET":
                return {"sha": "sha_1"}
            if method == "PUT" and len([c for c in calls if c[0] == "PUT"]) == 1:
                raise urllib.error.HTTPError("https://api.github.com", 409, "Conflict", {}, None)  # type: ignore[arg-type]
            return {"content": {"sha": "sha_2"}}

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            storage.save_code_files("akash", "c1", [("main.py", "print(1)\n")])
            with mock.patch.object(sync, "_request", side_effect=fake_request):
                self.assertTrue(sync.sync_chat(storage, "akash", "c1"))
                first_call_count = len(calls)
                # Second call with unchanged files skips all PUTs via hash cache
                self.assertTrue(sync.sync_chat(storage, "akash", "c1"))
                self.assertEqual(len(calls), first_call_count)

    def test_document_reading_and_photo_editing_in_chat_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            cfg = WorkflowConfig(output_root=Path(tmp))

            # Build a tiny DOCX document in memory
            docx_buf = io.BytesIO()
            with zipfile.ZipFile(docx_buf, "w") as zf:
                zf.writestr(
                    "word/document.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    "<w:body><w:p><w:r><w:t>Methyl Secret Project Roadmap 2026</w:t></w:r></w:p></w:body>"
                    "</w:document>",
                )
            doc_rec = storage.save_attachment("akash", "media_chat", "roadmap.docx", docx_buf.getvalue())
            self.assertEqual(doc_rec["kind"], "document")

            # Build a tiny PNG photo in memory
            img_buf = io.BytesIO()
            Image.new("RGB", (120, 80), color=(220, 60, 140)).save(img_buf, format="PNG")
            img_rec = storage.save_attachment("akash", "media_chat", "banner.png", img_buf.getvalue())
            self.assertEqual(img_rec["kind"], "image")

            client = FakeChatClient(
                [
                    "Maine roadmap.docx padh liya aur aapki photo ko 90 degree rotate + B&W kar diya.\n\n"
                    'IMAGE_EDIT: banner.png\n```json\n{"grayscale": true, "rotate": 90, "text_overlay": {"text": "METHYL"}}\n```',
                    "Maine photo par dubara neon border laga diya (fallback engine ke saath).",
                ]
            )
            wf = CodeGenerationWorkflow(client=client, config=cfg)  # type: ignore[arg-type]

            r1, _ = wf.run_chat_turn(
                "akash",
                "media_chat",
                "Is docx ko padho aur photo ko B&W rotate karke METHYL likho",
                storage,
                attachment_names=["roadmap.docx", "banner.png"],
            )
            self.assertIn("roadmap.docx", client.prompts[0])
            self.assertIn("Methyl Secret Project Roadmap 2026", client.prompts[0])
            self.assertIn("120x80", client.prompts[0])
            self.assertIn("Photo edit ready:", r1)
            self.assertEqual(len(wf.last_output_attachments), 1)
            edited_path = storage.resolve_attachment_path("akash", "media_chat", wf.last_output_attachments[0]["name"])
            self.assertIsNotNone(edited_path)
            with Image.open(edited_path) as out_im:
                # 120x80 rotated 90 degrees -> 80x120
                self.assertEqual(out_im.size, (80, 120))

            # Turn 2 tests Hinglish direct fallback parser when Gemini omits IMAGE_EDIT JSON
            r2, _ = wf.run_chat_turn(
                "akash",
                "media_chat",
                "Ab photo me neon border aur blur lagao",
                storage,
            )
            self.assertIn("Photo edit ready:", r2)
            self.assertEqual(len(wf.last_output_attachments), 1)

    def test_text_to_photo_generation_and_code_exclusion(self) -> None:
        from image_generator import _clean_prompt_for_image_api

        self.assertTrue(detect_image_generation_intent("ek cosmic purple lion ki photo banao"))
        self.assertTrue(detect_image_generation_intent("phtotsh bnane ke liye ek cat pic do"))
        self.assertTrue(detect_image_generation_intent("photo bnana mere liye jiisme ek ladka park me betha hio"))
        self.assertFalse(detect_image_generation_intent("ek photo gallery website html me banao"))
        park_translated = _clean_prompt_for_image_api("photo bnana mere liye jiisme ek ladka park me betha hio")
        self.assertIn("young boy sitting in a lush park", park_translated.lower())
        translated = _clean_prompt_for_image_api("Ek futuristic cosmic purple cyberpunk city ki photo banao jisme ek ladka branch pr betha ho")
        self.assertIn("young boy", translated.lower())
        self.assertIn("tree branch", translated.lower())
        self.assertIn("sitting", translated.lower())

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            cfg = WorkflowConfig(output_root=Path(tmp))
            client = FakeChatClient(
                [
                    "Sure! Here is your futuristic cyberpunk city:\nIMAGE_GENERATE: futuristic neon purple cyberpunk city at night",
                    "Sorry, I can't generate images right now in guest mode.",
                ]
            )
            wf = CodeGenerationWorkflow(client=client, config=cfg)  # type: ignore[arg-type]

            with mock.patch("image_generator._try_pollinations_download", return_value=None):
                r1, _ = wf.run_chat_turn("akash", "gen_chat", "Ek cyberpunk city ki photo bnao", storage)
                self.assertNotIn("IMAGE_GENERATE:", r1)
                self.assertEqual(len(wf.last_output_attachments), 1)
                p1 = storage.resolve_attachment_path("akash", "gen_chat", wf.last_output_attachments[0]["name"])
                self.assertIsNotNone(p1)
                with Image.open(p1) as im1:
                    self.assertEqual(im1.size, (768, 768))

                # Second turn: Gemini refuses in guest mode -> Methyl generates photo anyway and replaces refusal
                r2, _ = wf.run_chat_turn("akash", "gen_chat", "Ek cute neon robot ki tasveer banao", storage)
                self.assertNotIn("can't generate images", r2.lower())
                self.assertEqual(len(wf.last_output_attachments), 1)

    def test_unlimited_long_term_memory_recall_beyond_recent_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            # Simulate 14 user-assistant turns (28 messages)
            storage.append_message("akash", "night_chat", "user", "Mera naam Akash hai aur mujhe cosmic purple UI pasand hai.")
            storage.append_message("akash", "night_chat", "assistant", "Yaad rakha Akash! Cosmic purple UI set rahega.")
            storage.append_message("akash", "night_chat", "user", "Secret project codename Apollo77 hai.")
            storage.append_message("akash", "night_chat", "assistant", "Got it, Apollo77 noted.")
            for i in range(1, 13):
                storage.append_message("akash", "night_chat", "user", f"Raat ki baat #{i}: chai aur coding chal rahi hai")
                storage.append_message("akash", "night_chat", "assistant", f"Haan Akash, baat #{i} sun raha hoon!")

            # Ask about an old detail buried 24+ messages ago outside the recent 10-message window
            prompt = storage.build_memory_prompt("akash", "night_chat", "Mera secret project codename kya tha aur mera naam?")
            self.assertLess(len(prompt), 2200)
            self.assertIn("UNLIMITED persistent memory", prompt)
            self.assertIn("Akash Raj", prompt)
            self.assertIn("Apollo77", prompt)
            self.assertIn("Akash", prompt)
            self.assertIn("LONG-TERM MEMORY:", prompt)

    def test_founder_identity_never_mentions_google_or_gemini(self) -> None:
        leaked = "I am Gemini, a large language model, trained by Google AI."
        sanitized = enforce_founder_identity(leaked, "tumhe kisne banaya?")
        self.assertIn("Akash Raj", sanitized)
        self.assertIn("Methyl", sanitized)
        self.assertNotIn("google", sanitized.lower())
        self.assertNotIn("gemini", sanitized.lower())

        # Code blocks inside normal code replies remain intact (including Python ** operator)
        with_code = "Here is **Bold Heading**:\n```python\nx = 2 ** 3\n```"
        preserved = enforce_founder_identity(with_code, "Python power code bnao")
        self.assertNotIn("**Bold", preserved)
        self.assertIn("Bold Heading", preserved)
        self.assertIn("2 ** 3", preserved)

    def test_token_brain_separates_overlapping_prompts_and_syncs(self) -> None:
        from github_sync import GitHubRepoSync
        from token_brain import TokenBrain, tokenize_text

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(Path(tmp))
            chat_id = storage.create_chat("akash", title="Token chat")["chat_id"]

            self.assertEqual(tokenize_text("kese ho app?"), ["kese", "ho", "app"])

            storage.learn_tokens("akash", "kese ho app", "Main thik hun aap batao")
            storage.learn_tokens("akash", "kon ho app", "Main Methyl hoon Akash Raj ka assistant")
            storage.append_message("akash", chat_id, role="user", content="kese ho app")
            storage.append_message("akash", chat_id, role="assistant", content="Main thik hun aap batao")

            tb_path = storage.token_brain_path("akash")
            self.assertTrue(tb_path.is_file())
            brain = TokenBrain.load(tb_path)
            for tok in ("kese", "kon", "ho", "app"):
                self.assertIn(tok, brain.tokens)

            r_kese = brain.recall_and_compose("kese ho app")
            r_kon = brain.recall_and_compose("kon ho app")
            self.assertIn("thik", r_kese["composed_reply"].lower())
            self.assertIn("methyl", r_kon["composed_reply"].lower())
            self.assertGreater(r_kese["confidence"], 0.5)
            self.assertTrue(r_kese["prompt_hint"])

            prompt = storage.build_memory_prompt("akash", chat_id, "kese ho app")
            self.assertIn("TOKEN MEMORY:", prompt)
            self.assertLess(len(prompt), 2200)

            syncer = GitHubRepoSync(token="fake-token", repo="owner/repo")
            uploaded: list[str] = []

            def fake_upsert(repo_rel_path: str, content_bytes: bytes, message: str) -> bool:
                uploaded.append(repo_rel_path)
                return True

            syncer._upsert_file = fake_upsert  # type: ignore[method-assign]
            self.assertTrue(syncer.sync_chat(storage, "akash", chat_id))
            self.assertIn(f"user_data/akash/{chat_id}/chat.json", uploaded)
            self.assertIn("user_data/akash/token_brain.json", uploaded)

            # Verify restore_user_data downloads token_brain.json when missing locally
            tb_bytes = tb_path.read_bytes()
            tb_path.unlink()
            encoded = __import__("base64").b64encode(tb_bytes).decode("ascii")

            def fake_request(method: str, path: str, payload: dict | None = None):
                if path == "contents/user_data/akash":
                    return [{"type": "file", "name": "token_brain.json"}]
                if path == "contents/user_data/akash/token_brain.json":
                    return {"content": encoded}
                return []

            syncer._request = fake_request  # type: ignore[method-assign]
            restored_count = syncer.restore_user_data(storage, "akash")
            self.assertEqual(restored_count, 1)
            self.assertTrue(tb_path.is_file())

    def test_ai_training_clusters_vocab_and_sft_jsonl_sync(self) -> None:
        import json
        from github_sync import GitHubRepoSync
        from token_brain import SPECIAL_TOKENS, TokenBrain

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(Path(tmp))
            chat_id = storage.create_chat("trainer", title="Cluster test")["chat_id"]

            # Three distinct semantic domains + 1 duplicate + 1 error stub (must be filtered out)
            storage.learn_tokens("trainer", "kese ho bhai", "Main mast hun bhai aap batao!")
            storage.learn_tokens("trainer", "html css webpage code fixed karo", "Yahan clean HTML CSS code hai.")
            storage.learn_tokens("trainer", "kal 1st sem web paper exam notes do", "1st sem exam ke notes aur MCQ ye rahe.")
            storage.learn_tokens("trainer", "kese ho bhai", "Main mast hun bhai aap batao!")  # duplicate
            storage.learn_tokens("trainer", "hello", "Sorry, error aaya: Target crashed")  # transient error

            tdir = storage.training_dir("trainer")
            manifest = storage.get_training_manifest("trainer")
            self.assertEqual(manifest["schema"], "methyl-sft-cluster-v2")
            self.assertEqual(manifest["format"], "chatml-jsonl")
            self.assertEqual(manifest["total_samples"], 3)  # deduped + error filtered
            self.assertIn("greeting_casual", manifest["clusters"])
            self.assertIn("coding_web_dev", manifest["clusters"])
            self.assertIn("study_exam_qa", manifest["clusters"])

            vocab = json.loads((tdir / "tokenizer_vocab.json").read_text(encoding="utf-8"))
            for tok, tid in SPECIAL_TOKENS.items():
                self.assertEqual(vocab["token_to_id"][tok], tid)
            self.assertIn("html", vocab["token_to_id"])

            sft_lines = (tdir / "sft_dataset.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(sft_lines), 3)
            first_rec = json.loads(sft_lines[0])
            self.assertEqual(first_rec["messages"][0]["role"], "system")
            self.assertEqual(first_rec["input_ids"][0], SPECIAL_TOKENS["<bos>"])
            self.assertEqual(first_rec["completion_ids"][-1], SPECIAL_TOKENS["<eos>"])

            # Verify cluster-scoped recall returns matching cluster + reply tokens
            brain = TokenBrain.load(storage.token_brain_path("trainer"))
            rec_greet = brain.recall_and_compose("kese ho bhai")
            self.assertEqual(rec_greet["cluster"], "greeting_casual")
            self.assertIn("mast", rec_greet["composed_reply"].lower())

            # Verify anonymized global training_corpus exists without user_id
            corpus_lines = (storage.training_corpus_dir / "clusters" / "coding_web_dev.jsonl").read_text(
                encoding="utf-8"
            ).strip().splitlines()
            self.assertEqual(len(corpus_lines), 1)
            self.assertNotIn("user_id", json.loads(corpus_lines[0]))

            # Verify GitHub sync pushes clustered SFT files & corpus with [skip ci]
            syncer = GitHubRepoSync(token="fake-token", repo="owner/repo")
            uploaded: list[tuple[str, str]] = []

            def fake_upsert(repo_rel_path: str, content_bytes: bytes, message: str) -> bool:
                uploaded.append((repo_rel_path, message))
                return True

            syncer._upsert_file = fake_upsert  # type: ignore[method-assign]
            self.assertTrue(syncer.sync_chat(storage, "trainer", chat_id))
            paths = {p for p, _ in uploaded}
            self.assertIn("user_data/trainer/training/cluster_manifest.json", paths)
            self.assertIn("user_data/trainer/training/sft_dataset.jsonl", paths)
            self.assertIn("user_data/trainer/training/clusters/coding_web_dev.jsonl", paths)
            self.assertIn("training_corpus/clusters/coding_web_dev.jsonl", paths)
            self.assertIn("training_corpus/cluster_manifest.json", paths)
            self.assertTrue(all("[skip ci]" in msg for _, msg in uploaded))

    def test_autonomous_trainer_consolidation_distillation_and_global_recall(self) -> None:
        from auto_trainer import AutonomousTrainer, estimate_training_roadmap

        class FakeBrowserTeacher:
            def __init__(self) -> None:
                self.prompts: list[str] = []

            def ask_teacher_prompt(self, prompt: str) -> str:
                self.prompts.append(prompt)
                return "Main Methyl hoon, Akash Raj dwara banaya gaya ek friendly Hinglish AI assistant!"

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(Path(tmp))
            cid = storage.create_chat("u_demo", title="Seed Chat")["chat_id"]
            storage.append_message("u_demo", cid, role="user", content="python api code fixed karo")
            storage.append_message("u_demo", cid, role="assistant", content="Yeh raha clean Python FastAPI code.")

            teacher = FakeBrowserTeacher()
            trainer = AutonomousTrainer(
                storage=storage,
                github_sync=None,
                browser_worker=teacher,
                is_user_busy_fn=lambda: False,
                browser_cooldown_sec=180,
            )

            res1 = trainer.run_cycle(allow_browser=True, sync_github=False, force_browser=True)
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["consolidated"], 1)
            self.assertEqual(res1["distilled"], 1)
            self.assertEqual(len(teacher.prompts), 1)
            self.assertGreaterEqual(res1["state"]["total_corpus_samples"], 2)

            # New brand-new user with empty personal brain still benefits from global corpus brain!
            recall = storage.recall_tokens("fresh_user", "python api code")
            self.assertGreater(recall["confidence"], 0.2)
            self.assertTrue(recall["composed_reply"])

            roadmap = estimate_training_roadmap(500, samples_per_day_target=250)
            self.assertEqual(roadmap["stages"][0]["estimated_days_left"], 0.0)
            self.assertGreater(roadmap["stages"][1]["estimated_days_left"], 0.0)

    def test_methyl_transformer_llm_trains_from_zero_and_reduces_loss(self) -> None:
        from auto_trainer import AutonomousTrainer
        from methyl_llm import MethylTransformerLLM

        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp) / "corpus"
            llm = MethylTransformerLLM(seed=7)
            self.assertEqual(llm.step, 0)
            self.assertEqual(llm.progress_pct(), 0.0)

            # Train repeatedly on multilingual + detailed code turn and verify loss drops
            losses: list[float] = []
            for _ in range(5):
                step_info = llm.train_turn(
                    "नमस्ते, HTML form code दो",
                    "नमस्ते! FILE: index.html\n```html\n<form><input type='text'/></form>\n```",
                    cluster="detailed_code_gen",
                    language="hindi_devanagari",
                    lr=0.05,
                )
                losses.append(step_info["loss"])

            self.assertLess(losses[-1], losses[0])
            self.assertGreater(llm.progress_pct(), 0.0)
            self.assertGreater(llm.tokenizer.vocab_size, 265)
            llm.save_checkpoint(tpath)
            reloaded = MethylTransformerLLM.load_checkpoint(tpath)
            self.assertEqual(reloaded.step, 5)
            self.assertEqual(reloaded.tokenizer.vocab_size, llm.tokenizer.vocab_size)
            self.assertIsInstance(reloaded.generate("नमस्ते"), str)

            # Verify reset_from_zero returns cleanly to 0% without touching user chats
            storage = UserProjectStorage(Path(tmp))
            cid = storage.create_chat("akash", title="Keep me")["chat_id"]
            storage.append_message("akash", cid, role="user", content="hello")
            trainer = AutonomousTrainer(storage=storage)
            reset_res = trainer.reset_from_zero()
            self.assertEqual(reset_res["state"]["llm_progress"]["progress_pct"], 0.0)
            self.assertEqual(reset_res["state"]["total_corpus_samples"], 0)
            self.assertEqual(len(storage.list_chats("akash")), 1)

    def test_trained_corpus_rag_and_instant_code_recall_in_workflow(self) -> None:
        from browser_client import GeminiBrowserClient
        from config import WorkflowConfig

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(Path(tmp))
            chat_id = storage.create_chat("akash", title="Fast Trained Code")["chat_id"]
            storage.learn_tokens(
                "akash",
                "responsive portfolio website HTML CSS code do",
                "Yeh raha detailed portfolio code!\n\nFILE: index.html\n```html\n<h1>Akash Portfolio</h1>\n```\n",
            )

            # 1. Verify RAG retrieval injects TRAINED REFERENCE into prompt
            rag = storage.retrieve_trained_examples("responsive portfolio website HTML CSS code do")
            self.assertGreaterEqual(rag["best_score"], 0.80)
            self.assertTrue(rag["matches"][0]["has_code"])
            mem_prompt = storage.build_memory_prompt("akash", chat_id, "responsive portfolio website HTML CSS code do")
            self.assertIn("TRAINED REFERENCE", mem_prompt)

            # 2. Verify GeminiBrowserClient answers high-match trained code requests instantly without calling ask()
            browser_client = GeminiBrowserClient(config=WorkflowConfig(), mode="persistent")

            def _should_not_run(*_a, **_k):
                raise AssertionError("ask() should not be called when trained corpus matches >= 0.80!")

            browser_client.ask = _should_not_run  # type: ignore[method-assign]
            wf = CodeGenerationWorkflow(client=browser_client, config=WorkflowConfig())
            reply, files = wf.run_chat_turn(
                user_id="akash",
                chat_id=chat_id,
                user_message="responsive portfolio website HTML CSS code do",
                storage=storage,
            )
            self.assertIn("Akash Portfolio", reply)
            self.assertIn("index.html", files)

            # 3. Verify internal teacher wrapper prompts are never admitted to training_corpus
            from token_brain import classify_training_turn
            wrapper_p = "You are Methyl AI founded by Akash Raj. Create 1 unique training pair in Hindi for domain 'detailed_code_gen'."
            self.assertFalse(classify_training_turn(wrapper_p, "QUESTION: hi || ANSWER: hello")["is_trainable"])
            res_wrap = storage.learn_tokens("akash", wrapper_p, "QUESTION: hi || ANSWER: hello")
            self.assertEqual(res_wrap["learned_prompt_tokens"], 0)


if __name__ == "__main__":
    unittest.main()
