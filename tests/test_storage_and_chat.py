"""Unit tests for per-user storage, conversation memory, and GitHub sync."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from code_utils import extract_chat_reply_and_files
from config import WorkflowConfig
from github_sync import GitHubRepoSync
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


if __name__ == "__main__":
    unittest.main()
