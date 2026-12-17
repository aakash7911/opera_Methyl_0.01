"""Multi-stage Gemini browser workflow for unlimited modular code generation."""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from pathlib import Path

from browser_client import GeminiBrowserClient, GeminiRateLimitError
from code_utils import (
    check_python_syntax,
    enforce_founder_identity,
    extract_chat_reply_and_files,
    extract_code_and_truncation,
    has_unclosed_fence,
    parse_blueprint_json,
    parse_multi_file_response,
    resolve_safe_path,
    sanitize_project_name,
    stitch_continuation,
    summarize_code_file,
)
from config import WorkflowConfig
from image_editor import apply_image_edits, extract_image_edit_blocks, parse_direct_edit_ops
from image_generator import (
    detect_image_generation_intent,
    extract_image_generate_blocks,
    generate_photo_file,
)


ARCHITECT_PROMPT_TEMPLATE = """You are a principal software architect. Design a complete, clean, production-grade codebase for the following user request.

USER REQUEST:
{user_prompt}

Respond with ONLY a valid JSON object (wrapped in ```json ... ```) using this exact schema:
{{
  "project_name": "short_snake_case_name",
  "summary": "2-3 sentence technical overview of the application",
  "architecture_notes": "Key libraries, data models, conventions, entrypoints, and folder structure",
  "files": [
    {{
      "path": "relative/path/to/file.py",
      "purpose": "Exact responsibility, classes/functions, and behavior of this file",
      "depends_on": ["list/of/earlier_file_paths_if_any"]
    }}
  ]
}}

Rules:
- Implement 100% of the exact features, languages/text (including Hindi/Unicode if given), visual style, and effects requested by the user — do NOT drop or simplify requested requirements.
- Keep the file count minimal: if the user asks for HTML/CSS/JS or a single script/component without explicitly asking for multiple files, use 1 self-contained file (e.g., `index.html` with clean embedded `<style>` and `<script>`) or at most 2-3 files.
- Do NOT add TypeScript, Vite, ESLint, Prettier, or test/README boilerplate unless the user explicitly asks for them.
- Order files so dependencies come BEFORE files that import them.
- Output ONLY the JSON object."""


FILE_PROMPT_TEMPLATE = """Generate `{file_path}` for `{project_name}`.

PURPOSE: {purpose}
DEPENDENCIES:
{dependency_context}

STRICT QUALITY & OUTPUT RULES:
1. Output ONLY ONE fenced code block containing clean, complete, directly runnable code for `{file_path}`.
2. ZERO prose, ZERO greeting, ZERO explanation, ZERO summary before or after the code block.
3. Follow the exact requirement accurately — include every requested feature, effect, animation, or text without shortcuts.
4. For any UI / HTML / CSS / Canvas / visual output: make it vibrant, colorful, modern, and polished (rich gradients, crisp typography, responsive layout, smooth animations/transitions).
5. NEVER use placeholders (`# ... rest of code` / `// TODO`), broken imports, or huge base64 blobs."""


CONTINUATION_PROMPT_TEMPLATE = """Your previous code output for `{file_path}` got cut off before finishing.
Continue writing ONLY the remaining code starting right after these final lines (do NOT repeat earlier lines and do NOT explain):

```
{tail_snippet}
```"""


FIX_SYNTAX_PROMPT_TEMPLATE = """The generated Python file `{file_path}` failed syntax compilation with:
{syntax_error}

Fix the issue and return the COMPLETE corrected `{file_path}` inside a single ```python ... ``` block."""


FAST_SINGLE_SHOT_PROMPT = """Write the clean, accurate, complete, directly runnable code for this exact user request:
{user_prompt}

STRICT QUALITY & OUTPUT RESTRICTIONS:
1. ACCURACY FIRST: Build 100% of what the user asked for (exact topic, Hindi/custom text if provided, exact effects, controls, and behavior) — do NOT change the topic or leave out requested features.
2. VISUAL POLISH (for HTML/CSS/JS/UI/Canvas/Animation): Make the design rich, colorful, modern, and eye-catching — use vibrant color palettes, smooth gradients, glowing accents, crisp typography, responsive layout, and fluid animations/transitions (e.g., After-Effects-style zoom, pan, cut, kinetic text if requested).
3. CLEAN CODE ONLY: Output ONLY code blocks, each prefixed by `FILE: relative/path.ext` on the line right above its ``` fence.
4. ZERO CHATTER: ZERO prose, ZERO intro, ZERO explanation, ZERO summary before or after code blocks.
5. SELF-CONTAINED & CONCISE: For HTML/web requests, put everything cleanly in 1 self-contained `FILE: index.html` (embedded CSS & JS, no external broken assets or huge base64 blobs) unless separate files are strictly required.
6. NO SHORTCUTS: NEVER write placeholders like `# ... rest of code` or `// TODO`, and ensure zero syntax or runtime errors."""


class CodeGenerationWorkflow:
    """Orchestrates blueprint planning, per-file generation, continuation, and disk persistence."""

    def __init__(
        self,
        client: GeminiBrowserClient,
        config: WorkflowConfig,
        log_fn: Callable[[str], None] = print,
        on_project_dir: Callable[[Path], None] | None = None,
    ) -> None:
        self.client = client
        self.config = config
        self._log = log_fn
        self._on_project_dir = on_project_dir

    def run_new_project(self, user_prompt: str, project_name_override: str | None = None) -> Path:
        """Plan a full project via Gemini and generate every file to disk."""
        self._log("\n[1/3] Gemini se project architecture blueprint banwaya ja raha hai...")
        blueprint = self._generate_blueprint(user_prompt)

        if project_name_override:
            from code_utils import sanitize_project_name

            blueprint["project_name"] = sanitize_project_name(project_name_override)

        project_dir = self.config.output_root / blueprint["project_name"]
        project_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = project_dir / ".gemini_manifest.json"

        manifest = {
            "user_prompt": user_prompt,
            "blueprint": blueprint,
            "completed_files": [],
            "summaries": {},
        }
        self._save_manifest(manifest_path, manifest)
        if self._on_project_dir is not None:
            self._on_project_dir(project_dir)

        self._log(
            f"[2/3] Blueprint ready: '{blueprint['project_name']}' "
            f"({len(blueprint['files'])} files) -> {project_dir}"
        )
        self._log("[PLAN] Files: " + ", ".join(f["path"] for f in blueprint["files"]))
        if self.config.rotate_after_blueprint:
            self._log("[MEMORY] Rotating to fresh browser tab after blueprint...")
            self.client.new_chat()
        self._execute_manifest(project_dir, manifest_path, manifest)
        return project_dir

    def run_fast_single_shot(self, user_prompt: str, project_name_override: str | None = None) -> Path:
        """Generate code in a single prompt with zero prose, or auto-chunk very large prompts."""
        if len(user_prompt.strip()) > 2500:
            self._log(
                f"\n[INFO] Large prompt ({len(user_prompt.strip())} chars) detected — "
                "chunked multi-file pipeline chala rahe hain taaki memory safe rahe..."
            )
            return self.run_new_project(user_prompt, project_name_override=project_name_override)

        self._log("\n[1/2] Fast Mode: Gemini se seedha code mangwaya ja raha hai (1-shot, only code)...")
        prompt = FAST_SINGLE_SHOT_PROMPT.format(user_prompt=user_prompt.strip())
        raw = self.client.ask(prompt)

        turns = 0
        while has_unclosed_fence(raw) and turns < self.config.max_continuations_per_file:
            turns += 1
            self._log(f"  -> Output cut off, continuing ({turns}/{self.config.max_continuations_per_file})...")
            tail = "\n".join(raw.splitlines()[-8:])
            cont = self.client.ask(
                CONTINUATION_PROMPT_TEMPLATE.format(file_path="output", tail_snippet=tail)
            )
            raw = raw.rstrip() + "\n" + cont.lstrip()

        parsed_files = parse_multi_file_response(raw)
        if not parsed_files:
            raise RuntimeError("Gemini response me koi code nahi mila.")

        folder_name = sanitize_project_name(project_name_override or user_prompt[:40] or "fast_project")
        project_dir = self.config.output_root / folder_name
        project_dir.mkdir(parents=True, exist_ok=True)
        if self._on_project_dir is not None:
            self._on_project_dir(project_dir)

        self._log(f"[2/2] Saving {len(parsed_files)} file(s) -> {project_dir}")
        for rel_path, code in parsed_files:
            target = resolve_safe_path(project_dir, rel_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
            self._log(f"  [SAVED] {target} ({len(code.splitlines())} lines)")

        self._log("\n[DONE] Fast code generation complete!")
        return project_dir

    def _ask_client(self, prompt: str, image_paths: list[Path] | None = None) -> str:
        if image_paths:
            try:
                sig = inspect.signature(self.client.ask)
                if "image_paths" in sig.parameters:
                    return self.client.ask(prompt, image_paths=image_paths)
            except (TypeError, ValueError):
                pass
        return self.client.ask(prompt)

    def run_chat_turn(
        self,
        user_id: str,
        chat_id: str,
        user_message: str,
        storage,
        github_sync=None,
        attachment_names: list[str] | None = None,
    ) -> tuple[str, list[str]]:
        """Run one conversational turn with memory, attachments, photo editing, and unified project storage."""
        storage.get_or_create_chat(user_id, chat_id, title=user_message.strip()[:52] or "Attachment Chat")

        all_att_records = {a.get("name"): a for a in storage.list_attachments(user_id, chat_id)}
        user_attachments: list[dict] = []
        image_paths: list[Path] = []
        for raw_name in attachment_names or []:
            clean_name = Path(raw_name).name
            resolved = storage.resolve_attachment_path(user_id, chat_id, clean_name)
            if resolved is not None:
                rec = all_att_records.get(clean_name) or storage.register_attachment_file(
                    user_id, chat_id, resolved, source="upload"
                )
                user_attachments.append({k: v for k, v in rec.items() if k != "extracted_text"})
                if rec.get("kind") == "image":
                    image_paths.append(resolved)

        # If no photo attached in this turn, find the latest image in the chat in case user says "is photo ko..."
        latest_chat_image: Path | None = image_paths[-1] if image_paths else None
        if latest_chat_image is None:
            for rec in reversed(list(all_att_records.values())):
                if rec.get("kind") == "image":
                    cand = storage.resolve_attachment_path(user_id, chat_id, rec["name"])
                    if cand is not None:
                        latest_chat_image = cand
                        break

        wants_photo_gen = detect_image_generation_intent(
            user_message,
            has_attached_image=(latest_chat_image is not None),
            attached_this_turn=bool(image_paths),
        )
        # Only run fallback photo editing when not requesting a brand-new generated image
        fallback_edit_ops = (
            parse_direct_edit_ops(user_message)
            if (latest_chat_image is not None and not wants_photo_gen)
            else None
        )

        # Direct ultra-fast local lane for Chromium browser sessions on pure photo creation/editing
        # (avoids a 15-20s browser roundtrip just for guest Gemini to refuse or echo JSON)
        is_browser_client = isinstance(self.client, GeminiBrowserClient)
        is_question = "?" in user_message or any(
            q in user_message.lower() for q in ("kya ", "what ", "explain", "describe", "batao", "samjhao", "read")
        )
        use_direct_local_photo = is_browser_client and (
            wants_photo_gen or (fallback_edit_ops is not None and not is_question)
        )

        prompt = storage.build_memory_prompt(
            user_id,
            chat_id,
            user_message,
            current_attachment_names=attachment_names,
        )

        low_msg = user_message.lower()
        trained_recall = storage.retrieve_trained_examples(user_message, top_k=1)
        best_trained = (trained_recall.get("matches") or [None])[0]
        is_followup_edit = any(
            k in low_msg for k in ("is ", "ye ", "isko", "isme", "edit", "update", "fix", "continue", "pichli")
        )
        can_instant_trained = (
            is_browser_client
            and not use_direct_local_photo
            and not image_paths
            and not is_followup_edit
            and len(user_message.strip()) >= 8
            and best_trained is not None
            and float(trained_recall.get("best_score", 0.0)) >= 0.80
            and (
                trained_recall.get("cluster") not in ("coding_web_dev", "detailed_code_gen")
                or bool(best_trained.get("has_code"))
            )
        )

        raw = ""
        if can_instant_trained and best_trained is not None:
            self._log(f"[TRAINED MODEL] Instant cluster recall ({best_trained.get('cluster')}, score={best_trained.get('score')})...")
            raw = str(best_trained["completion"])
        elif not use_direct_local_photo:
            try:
                raw = self._ask_client(prompt, image_paths=image_paths or None)
                turns = 0
                while has_unclosed_fence(raw) and turns < self.config.max_continuations_per_file:
                    turns += 1
                    tail = "\n".join(raw.splitlines()[-8:])
                    cont = self._ask_client(
                        CONTINUATION_PROMPT_TEMPLATE.format(file_path="response", tail_snippet=tail)
                    )
                    raw = raw.rstrip() + "\n" + cont.lstrip()
            except Exception:
                if not (wants_photo_gen or fallback_edit_ops):
                    if best_trained is not None and float(trained_recall.get("best_score", 0.0)) >= 0.45:
                        raw = str(best_trained["completion"])
                    else:
                        recall = storage.recall_tokens(user_id, user_message)
                        if float(recall.get("confidence", 0.0)) >= 0.25 and recall.get("composed_reply"):
                            raw = str(recall["composed_reply"])
                        else:
                            raise
                else:
                    raw = ""

        raw_no_img_tags, edit_requests = extract_image_edit_blocks(raw)
        raw_clean, gen_prompts = extract_image_generate_blocks(raw_no_img_tags)
        reply_text, parsed_files = extract_chat_reply_and_files(raw_clean)
        reply_text = enforce_founder_identity(reply_text, user_message)

        saved_files: list[str] = []
        if parsed_files:
            saved_files = storage.save_code_files(user_id, chat_id, parsed_files)
            if self._on_project_dir is not None:
                self._on_project_dir(storage.files_dir(user_id, chat_id))

        # 1) Apply image edits if requested by Gemini OR directly parsed from user's edit instruction
        output_attachments: list[dict] = []
        if not edit_requests and fallback_edit_ops and latest_chat_image is not None:
            edit_requests = [(latest_chat_image.name, fallback_edit_ops)]

        adir = storage.attachments_dir(user_id, chat_id)
        if edit_requests:
            edit_notes: list[str] = []
            for target_name, ops in edit_requests:
                src = storage.resolve_attachment_path(user_id, chat_id, target_name) or latest_chat_image
                if src is None or not src.exists():
                    continue
                edited_path, applied = apply_image_edits(src, adir, ops)
                rec = storage.register_attachment_file(user_id, chat_id, edited_path, source="edited")
                output_attachments.append(rec)
                edit_notes.append(f"{edited_path.name} ({', '.join(applied)})")
            if edit_notes:
                note_line = "Photo edit ready: " + "; ".join(edit_notes)
                reply_text = f"{reply_text}\n\n{note_line}".strip() if reply_text else note_line

        # 2) Generate new photo(s) from prompt if Gemini emitted IMAGE_GENERATE or user asked for a photo
        if not gen_prompts and wants_photo_gen and not saved_files and not output_attachments:
            gen_prompts = [user_message.strip()]

        if gen_prompts:
            self._log(f"[PHOTO] Generating {len(gen_prompts)} photo(s)...")
            gen_notes: list[str] = []
            for g_prompt in gen_prompts[:2]:
                out_path, src_kind = generate_photo_file(g_prompt, adir, filename_hint="methyl_photo")
                rec = storage.register_attachment_file(user_id, chat_id, out_path, source=src_kind)
                output_attachments.append(rec)
                gen_notes.append(out_path.name)

            # Strip guest-mode "I can't generate images" refusal phrases if present
            refusal_markers = (
                "can't generate images",
                "cannot generate images",
                "unable to generate images",
                "can't create images",
                "cannot create images",
                "sign in to generate",
                "text-based ai",
            )
            if not reply_text or any(m in reply_text.lower() for m in refusal_markers):
                reply_text = (
                    f"Ye rahi aapki photo ({', '.join(gen_notes)})! "
                    "Aap is par '🎨 Studio' click karke filters/text edit bhi kar sakte hain."
                )

        self.last_output_attachments = output_attachments  # exposed cleanly without breaking tuple return
        storage.append_message(
            user_id,
            chat_id,
            role="user",
            content=user_message,
            attachments=user_attachments or None,
        )
        storage.append_message(
            user_id,
            chat_id,
            role="assistant",
            content=reply_text,
            files=saved_files,
            attachments=output_attachments or None,
        )
        if user_id != "auto_trainer_corpus":
            storage.learn_tokens(user_id, user_message, reply_text)
        if github_sync is not None:
            github_sync.sync_chat_async(storage, user_id, chat_id)
        return reply_text, saved_files

    def resume_project(self, project_dir: Path) -> Path:
        """Resume an interrupted or partially generated project from its manifest."""
        manifest_path = project_dir / ".gemini_manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest not found at {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self._log(f"\n[RESUME] Resuming project in {project_dir}...")
        self._execute_manifest(project_dir, manifest_path, manifest)
        return project_dir

    def run_batch_prompts(self, prompts: list[str], output_dir: Path) -> Path:
        """Run an arbitrary list of custom prompts and save all responses + extracted code."""
        output_dir.mkdir(parents=True, exist_ok=True)
        for idx, prompt in enumerate(prompts, start=1):
            if idx > 1 and (idx - 1) % self.config.files_per_chat_session == 0:
                self._log(f"[INFO] Rotating to a fresh Gemini chat at prompt #{idx}...")
                self.client.new_chat()

            self._log(f"\n[Prompt {idx}/{len(prompts)}] Sending to Gemini...")
            raw = self.client.ask(prompt)
            code, is_truncated = extract_code_and_truncation(raw)

            turns = 0
            while is_truncated and turns < self.config.max_continuations_per_file:
                turns += 1
                self._log(f"  -> Response truncated, auto-continuing ({turns}/{self.config.max_continuations_per_file})...")
                tail = "\n".join(code.splitlines()[-8:])
                cont_raw = self.client.ask(
                    CONTINUATION_PROMPT_TEMPLATE.format(file_path=f"prompt_{idx}", tail_snippet=tail)
                )
                code, is_truncated = stitch_continuation(code, cont_raw)

            md_path = output_dir / f"response_{idx:03d}.md"
            md_path.write_text(raw, encoding="utf-8")

            if code.strip() and code.strip() != raw.strip():
                code_path = output_dir / f"code_{idx:03d}.txt"
                code_path.write_text(code, encoding="utf-8")
                self._log(f"  -> Saved response ({md_path.name}) & extracted code ({code_path.name})")
            else:
                self._log(f"  -> Saved response ({md_path.name})")

        return output_dir

    def _generate_blueprint(self, user_prompt: str) -> dict:
        prompt = ARCHITECT_PROMPT_TEMPLATE.format(user_prompt=user_prompt.strip())
        last_error: Exception | None = None
        for attempt in range(1, 4):
            raw = self.client.ask(prompt)
            try:
                return parse_blueprint_json(raw)
            except ValueError as exc:
                last_error = exc
                preview = raw.strip().replace("\n", " ")[:240]
                self._log(f"  [WARN] Blueprint JSON parse failed (attempt {attempt}/3): {exc}")
                self._log(f"  [WARN] Gemini raw preview: {preview!r}")
                prompt = (
                    "Your previous answer was not valid JSON matching the schema. "
                    "Return ONLY a valid JSON object inside ```json ... ``` with keys "
                    "'project_name', 'summary', 'architecture_notes', and 'files'."
                )
        raise RuntimeError(f"Failed to get valid project blueprint after 3 attempts: {last_error}")

    def _execute_manifest(self, project_dir: Path, manifest_path: Path, manifest: dict) -> None:
        blueprint = manifest["blueprint"]
        files: list[dict] = blueprint["files"]
        completed: set[str] = set(manifest.get("completed_files", []))
        summaries: dict[str, str] = manifest.get("summaries", {})
        files_generated_in_chat = 0

        total = len(files)
        for idx, file_spec in enumerate(files, start=1):
            rel_path = file_spec["path"]
            if rel_path in completed:
                self._log(f"  [{idx}/{total}] Skipping already completed: {rel_path}")
                continue

            if files_generated_in_chat >= self.config.files_per_chat_session:
                self._log(f"\n[CONTEXT ROTATION] Fresh Gemini chat khola ja raha hai ({files_generated_in_chat} files done)...")
                self.client.new_chat()
                files_generated_in_chat = 0

            self._log(f"\n  [{idx}/{total}] Generating {rel_path} ...")
            dep_context = self._build_dependency_context(file_spec, summaries, project_dir)
            prompt = FILE_PROMPT_TEMPLATE.format(
                file_path=rel_path,
                project_name=blueprint["project_name"],
                purpose=file_spec.get("purpose", ""),
                dependency_context=dep_context,
            )

            try:
                code = self._generate_complete_file(rel_path, prompt)
            except GeminiRateLimitError as exc:
                self._log(f"\n[PAUSED - RATE LIMIT] {exc}")
                self._log(f"Progress saved in {manifest_path}. Thodi der baad '--resume' se continue karein.")
                return

            target_path = resolve_safe_path(project_dir, rel_path)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(code, encoding="utf-8")

            if self.config.auto_fix_python_syntax and target_path.suffix == ".py":
                syntax_err = check_python_syntax(target_path)
                if syntax_err:
                    self._log(f"  [AUTO-FIX] {rel_path} me syntax error mila: {syntax_err}. Fixing...")
                    fix_raw = self.client.ask(
                        FIX_SYNTAX_PROMPT_TEMPLATE.format(file_path=rel_path, syntax_error=syntax_err)
                    )
                    fixed_code, _ = extract_code_and_truncation(fix_raw)
                    if fixed_code.strip():
                        target_path.write_text(fixed_code, encoding="utf-8")
                        code = fixed_code

            summaries[rel_path] = summarize_code_file(rel_path, code)
            completed.add(rel_path)
            manifest["completed_files"] = sorted(completed)
            manifest["summaries"] = summaries
            self._save_manifest(manifest_path, manifest)

            files_generated_in_chat += 1
            self._log(f"  [SAVED] {target_path} ({len(code.splitlines())} lines)")

        self._log(f"\n[3/3] Project generation complete! Output folder: {project_dir}")

    def _generate_complete_file(self, rel_path: str, prompt: str) -> str:
        raw = self.client.ask(prompt)
        code, is_truncated = extract_code_and_truncation(raw)

        continuations = 0
        while is_truncated and continuations < self.config.max_continuations_per_file:
            continuations += 1
            self._log(
                f"    -> Output truncated, requesting continuation "
                f"({continuations}/{self.config.max_continuations_per_file})..."
            )
            tail_lines = "\n".join(code.splitlines()[-8:])
            cont_prompt = CONTINUATION_PROMPT_TEMPLATE.format(
                file_path=rel_path,
                tail_snippet=tail_lines,
            )
            cont_raw = self.client.ask(cont_prompt)
            code, is_truncated = stitch_continuation(code, cont_raw)

        return code

    @staticmethod
    def _build_dependency_context(
        file_spec: dict,
        summaries: dict[str, str],
        project_dir: Path,
    ) -> str:
        deps = file_spec.get("depends_on") or []
        lines: list[str] = []

        for dep in deps:
            if dep in summaries:
                lines.append(f"- {summaries[dep]}")
            try:
                dep_path = resolve_safe_path(project_dir, dep)
                if dep_path.exists() and dep_path.stat().st_size <= 4000:
                    lines.append(f"  Full content of `{dep}`:\n```\n{dep_path.read_text(encoding='utf-8')}\n```")
            except ValueError:
                continue

        # Also include brief summaries of other completed files (up to 15) for global consistency
        for path, summary in list(summaries.items())[-15:]:
            if path not in deps:
                lines.append(f"- {summary}")

        return "\n".join(lines) if lines else "None (this is a foundational file)."

    @staticmethod
    def _save_manifest(manifest_path: Path, manifest: dict) -> None:
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
