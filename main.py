"""CLI entry point for the Gemini Browser Unlimited Code Generator workflow."""

from __future__ import annotations

import argparse
from pathlib import Path

from browser_client import BrowserMode, GeminiBrowserClient
from config import WorkflowConfig
from workflow import CodeGenerationWorkflow


def read_multiline_input(prompt_header: str) -> str:
    print(prompt_header)
    print("(Apna prompt likhein. Khatam karne ke liye ek khali line par 'END' likh kar Enter dabayein):")
    lines: list[str] = []
    while True:
        line = input()
        if line.strip() == "END":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Modular Gemini Web UI (Pro) browser workflow for generating complete codebases."
    )
    parser.add_argument(
        "--mode",
        choices=["persistent", "cdp"],
        default=None,
        help="Browser mode: 'persistent' opens a saved Chrome/Chromium profile; 'cdp' attaches to Opera/Chrome on port 9222.",
    )
    parser.add_argument(
        "--cdp-url",
        default="http://127.0.0.1:9222",
        help="CDP debugging URL when using --mode cdp (default: http://127.0.0.1:9222).",
    )
    parser.add_argument(
        "--prompt",
        default=None,
        help="Direct project prompt text.",
    )
    parser.add_argument(
        "--spec-file",
        type=Path,
        default=None,
        help="Path to a .txt or .md file containing the full project specification.",
    )
    parser.add_argument(
        "--project-name",
        default=None,
        help="Optional folder name override inside generated_projects/.",
    )
    parser.add_argument(
        "--resume",
        type=Path,
        default=None,
        help="Resume an existing project directory containing .gemini_manifest.json.",
    )
    parser.add_argument(
        "--batch-file",
        type=Path,
        default=None,
        help="Run a file of custom prompts separated by lines containing '---'.",
    )
    parser.add_argument(
        "--files-per-chat",
        type=int,
        default=6,
        help="Open a fresh Gemini chat every N files to keep context clean (default: 6).",
    )
    parser.add_argument(
        "--max-continuations",
        type=int,
        default=4,
        help="Max auto-continue attempts if Gemini truncates a long file (default: 4).",
    )
    return parser.parse_args()


def choose_interactive_mode() -> BrowserMode:
    print("\n=== Gemini Pro Browser Code Generator ===")
    print("Browser connection mode chunein:")
    print("1) Persistent Chrome/Chromium window (ek baar Gemini login karein, session save rahega)")
    print("2) Existing Opera / Chrome se connect karein (CDP port 9222)")
    choice = input("Choice (1 ya 2, default 1): ").strip()
    return "cdp" if choice == "2" else "persistent"


def load_batch_prompts(path: Path) -> list[str]:
    raw = path.read_text(encoding="utf-8")
    parts = [part.strip() for part in raw.split("\n---\n") if part.strip()]
    return parts


def main() -> None:
    args = parse_args()
    mode: BrowserMode = args.mode or choose_interactive_mode()

    config = WorkflowConfig(
        cdp_url=args.cdp_url,
        files_per_chat_session=max(1, args.files_per_chat),
        max_continuations_per_file=max(0, args.max_continuations),
    )

    with GeminiBrowserClient(config=config, mode=mode) as client:
        client.ensure_ready()
        workflow = CodeGenerationWorkflow(client=client, config=config)

        if args.resume:
            workflow.resume_project(args.resume.resolve())
            return

        if args.batch_file:
            prompts = load_batch_prompts(args.batch_file.resolve())
            if not prompts:
                raise SystemExit("Batch file me koi prompt nahi mila.")
            out_dir = config.output_root / (args.project_name or "batch_outputs")
            workflow.run_batch_prompts(prompts, out_dir)
            print(f"\nBatch outputs saved in: {out_dir}")
            return

        if args.spec_file:
            user_prompt = args.spec_file.resolve().read_text(encoding="utf-8").strip()
        elif args.prompt:
            user_prompt = args.prompt.strip()
        else:
            print("\nKya banana hai? (Project, SaaS app, script, bot, API, kuch bhi detail me likhein)")
            user_prompt = read_multiline_input("Apna prompt enter karein:")

        if not user_prompt:
            raise SystemExit("Empty prompt. Exiting.")

        project_dir = workflow.run_new_project(user_prompt, project_name_override=args.project_name)
        print(f"\nDone! Generated codebase ready at: {project_dir}")


if __name__ == "__main__":
    main()
