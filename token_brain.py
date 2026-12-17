"""Word-by-word token training, semantic clustering, tokenizer vocab, and SFT dataset export for Methyl."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TOKEN_RE = re.compile(
    r"[\u4e00-\u9fff\u3040-\u30ff]|[\w\u0900-\u0d7f\u0e00-\u0e7f\u0600-\u06ff\u0400-\u04ff\u00c0-\u024f']+"
)
CODE_FENCE_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
FILE_MARKER_RE = re.compile(r"(?:^|\n)FILE:\s*[^\n]+")
IMAGE_EDIT_RE = re.compile(r"IMAGE_EDIT:[\s\S]*$")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")

MAX_TRACKED_TOKENS = 2000
MAX_LINKS_PER_TOKEN = 24
MAX_TRANSITIONS_PER_TOKEN = 14
MAX_START_TOKENS = 12
MAX_CENTROID_TOKENS = 40
MAX_DEDUP_HASHES = 5000

SPECIAL_TOKENS: dict[str, int] = {
    "<pad>": 0,
    "<bos>": 1,
    "<eos>": 2,
    "<unk>": 3,
    "<sep>": 4,
}

DEFAULT_SYSTEM_PROMPT = (
    "You are Methyl, an intelligent AI assistant founded by Akash Raj with long-term memory, "
    "multilingual Hinglish/Hindi/English fluency, coding skills, and phone/web automation."
)

_COMMON_STOP_TOKENS = frozenset(
    {
        "the",
        "is",
        "am",
        "are",
        "a",
        "an",
        "to",
        "of",
        "in",
        "on",
        "for",
        "and",
        "or",
        "me",
        "hai",
        "hain",
        "he",
        "ke",
        "ka",
        "ki",
        "ko",
        "se",
        "ne",
        "ye",
        "wo",
        "vo",
    }
)

_HINGLISH_MARKERS = frozenset(
    {
        "kya",
        "kiya",
        "kaise",
        "kese",
        "hai",
        "he",
        "hain",
        "hun",
        "hoon",
        "mera",
        "meri",
        "mere",
        "tera",
        "aap",
        "app",
        "bhai",
        "kar",
        "kr",
        "kro",
        "karo",
        "bnao",
        "banao",
        "bnana",
        "banana",
        "nhi",
        "nahi",
        "haan",
        "han",
        "mujhe",
        "muuje",
        "samjha",
        "samjho",
        "btao",
        "batao",
        "kl",
        "kal",
        "aaj",
        "abhi",
        "thik",
        "mast",
    }
)

_SENSITIVE_MARKERS = (
    "password",
    "passcode",
    "ghp_",
    "github_pat_",
    "sk-",
    "aiza",
    "bearer ",
    "secret_key",
)

_ERROR_STUB_MARKERS = (
    "sorry, error",
    "error aaya",
    "target crashed",
    "session refresh",
    "stalled with 0 chars",
    "local ai ready mode",
    "response timeout",
    "having a hard time fulfilling your request",
    "encountered an error doing what you asked",
)

_WRAPPER_NOISE_MARKERS = (
    "you are methyl ai founded by akash raj",
    "you are methyl, an intelligent ai assistant founded by",
    "task: create 1 brand-new training pair",
    "create 1 unique training pair in",
    "generate one unique user prompt/question",
    "format strictly as -> question:",
)

CLUSTER_KEYWORDS: dict[str, frozenset[str]] = {
    "greeting_casual": frozenset(
        {
            "hello",
            "hii",
            "hiii",
            "hi",
            "hey",
            "hrllo",
            "kese",
            "kaise",
            "haal",
            "mast",
            "thik",
            "morning",
            "night",
            "bye",
            "thanks",
            "shukriya",
            "bhai",
            "dost",
            "bro",
            "yar",
            "yaar",
            "funny",
            "joke",
        }
    ),
    "identity_memory": frozenset(
        {
            "kon",
            "kaun",
            "naam",
            "name",
            "founder",
            "akash",
            "raj",
            "methyl",
            "mithayl",
            "bnaya",
            "banaya",
            "made",
            "creator",
            "owner",
            "policy",
            "yaad",
            "remember",
            "memory",
            "who",
        }
    ),
    "coding_web_dev": frozenset(
        {
            "code",
            "coding",
            "html",
            "css",
            "js",
            "javascript",
            "python",
            "react",
            "node",
            "api",
            "bug",
            "error",
            "fix",
            "git",
            "github",
            "render",
            "app",
            "website",
            "webpage",
            "server",
            "database",
            "sql",
            "devlopment",
            "development",
            "script",
            "function",
            "program",
            "project",
        }
    ),
    "study_exam_qa": frozenset(
        {
            "exam",
            "paper",
            "pepr",
            "sem",
            "semester",
            "question",
            "qution",
            "answer",
            "mcq",
            "notes",
            "syllabus",
            "study",
            "padh",
            "explain",
            "difference",
            "samjhao",
            "samjha",
            "topic",
            "college",
            "1st",
            "2nd",
            "3rd",
        }
    ),
    "image_vision_media": frozenset(
        {
            "photo",
            "phto",
            "pic",
            "picture",
            "image",
            "img",
            "bnao",
            "banao",
            "bnana",
            "banana",
            "edit",
            "filter",
            "studio",
            "draw",
            "portrait",
            "tasveer",
            "cyberpunk",
            "wallpaper",
            "logo",
        }
    ),
    "phone_automation": frozenset(
        {
            "call",
            "phone",
            "alarm",
            "reminder",
            "schedule",
            "whatsapp",
            "message",
            "sms",
            "open",
            "kholo",
            "baja",
            "uthana",
            "torch",
            "wifi",
            "bluetooth",
            "volume",
            "setting",
            "battery",
        }
    ),
    "web_research_task": frozenset(
        {
            "web",
            "search",
            "link",
            "url",
            "login",
            "download",
            "site",
            "google",
            "online",
            "news",
            "price",
            "weather",
            "fetch",
        }
    ),
    "multilingual_all": frozenset(
        {
            "hindi",
            "english",
            "translate",
            "translation",
            "anuvad",
            "bhasha",
            "bhasa",
            "language",
            "spanish",
            "french",
            "bengali",
            "tamil",
            "marathi",
            "urdu",
            "arabic",
            "japanese",
            "german",
            "gujarati",
            "punjabi",
        }
    ),
    "detailed_code_gen": frozenset(
        {
            "complete",
            "full",
            "detailed",
            "detail",
            "diitelsh",
            "production",
            "architecture",
            "fullstack",
            "ecommerce",
            "portfolio",
            "chatbot",
            "authentication",
            "crud",
            "kotlin",
            "android",
            "fastapi",
            "typescript",
        }
    ),
}


def tokenize_text(text: str, *, max_tokens: int = 80) -> list[str]:
    """Break text into clean lowercase word tokens preserving Hinglish/ASCII/Devanagari."""
    if not text:
        return []
    cleaned = CODE_FENCE_RE.sub(" ", text)
    cleaned = FILE_MARKER_RE.sub(" ", cleaned)
    cleaned = IMAGE_EDIT_RE.sub(" ", cleaned)
    tokens: list[str] = []
    for match in TOKEN_RE.findall(cleaned.lower()):
        tok = match.strip("'_")
        if not tok:
            continue
        tokens.append(tok[:40])
        if len(tokens) >= max_tokens:
            break
    return tokens


def _extract_prose_for_learning(text: str) -> str:
    """Keep natural conversational text while stripping fenced code and tool markers."""
    cleaned = CODE_FENCE_RE.sub(" ", text or "")
    cleaned = FILE_MARKER_RE.sub(" ", cleaned)
    cleaned = IMAGE_EDIT_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:500]


def _increment_capped(bucket: dict[str, int], key: str, delta: int = 1, limit: int = MAX_LINKS_PER_TOKEN) -> None:
    bucket[key] = bucket.get(key, 0) + delta
    if len(bucket) > limit:
        sorted_items = sorted(bucket.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
        bucket.clear()
        bucket.update(sorted_items)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def detect_language_tag(text: str, tokens: list[str] | None = None) -> str:
    """Identify dataset language shard across Hindi, Hinglish, regional, world scripts, and English."""
    txt = text or ""
    if DEVANAGARI_RE.search(txt):
        return "hindi_devanagari"
    if re.search(r"[\u0980-\u09ff]", txt):
        return "bengali"
    if re.search(r"[\u0b80-\u0bff\u0c00-\u0c7f\u0c80-\u0cff\u0d00-\u0d7f]", txt):
        return "indic_regional"
    if re.search(r"[\u0600-\u06ff]", txt):
        return "arabic_urdu"
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", txt):
        return "cjk_japanese"
    if re.search(r"[áéíóúñçüößàèù]", txt.lower()):
        return "european_latin"
    toks = tokens if tokens is not None else tokenize_text(txt, max_tokens=48)
    if any(t in _HINGLISH_MARKERS for t in toks):
        return "hinglish"
    return "english"


def classify_training_turn(prompt_text: str, reply_text: str = "") -> dict[str, Any]:
    """Classify a prompt/reply pair into semantic cluster, subcluster, language, and quality score."""
    p_prose = _extract_prose_for_learning(prompt_text)
    r_prose = _extract_prose_for_learning(reply_text)
    p_tokens = tokenize_text(p_prose, max_tokens=48)
    r_tokens = tokenize_text(r_prose, max_tokens=48)
    has_code_blocks = "```" in (reply_text or "") or "FILE:" in (reply_text or "")
    if not r_tokens and has_code_blocks:
        r_tokens = tokenize_text(re.sub(r"```|FILE:", " ", reply_text or ""), max_tokens=48)

    combined_set = set(p_tokens) | set(r_tokens[:24])
    best_cluster = "general_dialogue"
    best_hits = 0
    for cid, kw_set in CLUSTER_KEYWORDS.items():
        p_hits = len(set(p_tokens) & kw_set) * 2
        r_hits = len(set(r_tokens[:24]) & kw_set)
        score = p_hits + r_hits
        if score > best_hits:
            best_hits = score
            best_cluster = cid

    if best_cluster == "general_dialogue" and combined_set and has_code_blocks:
        best_cluster = "coding_web_dev"

    anchor_tok = next((t for t in p_tokens if t not in _COMMON_STOP_TOKENS and len(t) >= 3), "")
    subcluster = f"{best_cluster}/{anchor_tok[:20]}" if anchor_tok else best_cluster

    low_prompt = (prompt_text or "").strip().lower()
    low_all = f"{prompt_text}\n{reply_text}".lower()
    has_sensitive = any(m in low_all for m in _SENSITIVE_MARKERS) or "********" in low_all
    is_error_stub = any(err in low_all for err in _ERROR_STUB_MARKERS)
    is_wrapper_noise = any(w in low_prompt for w in _WRAPPER_NOISE_MARKERS)

    # Quality heuristic (0.0 .. 1.0) mirroring pre-training/SFT curation filtering
    if not p_tokens or (not r_tokens and not has_code_blocks) or has_sensitive or is_error_stub or is_wrapper_noise:
        quality = 0.0
    else:
        len_score = min(1.0, max(len(r_tokens), 12 if has_code_blocks else 0) / 14.0)
        diversity = len(set(r_tokens)) / max(1, len(r_tokens)) if r_tokens else 0.7
        has_code = 0.2 if has_code_blocks else 0.0
        quality = round(min(1.0, 0.35 + 0.4 * len_score + 0.25 * diversity + has_code), 3)

    lang = detect_language_tag(f"{p_prose} {r_prose}", p_tokens + r_tokens)
    return {
        "cluster": best_cluster,
        "subcluster": subcluster,
        "language": lang,
        "quality": quality,
        "is_trainable": quality >= 0.35 and not has_sensitive and not is_error_stub and not is_wrapper_noise,
    }


def _sample_hash(cluster: str, prompt_text: str, reply_text: str) -> str:
    norm_p = re.sub(r"\s+", " ", (prompt_text or "").strip().lower())
    norm_r = re.sub(r"\s+", " ", (reply_text or "").strip().lower())
    raw = f"{cluster}\n{norm_p}\n{norm_r}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:24]


class TokenBrain:
    """Persistent tokenized, clustered AI training memory mapping prompt tokens & clusters to replies."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        raw = data if isinstance(data, dict) else {}
        self.version: int = int(raw.get("version", 2) or 2)
        self.updated_at: str = str(raw.get("updated_at") or _now_iso())
        self.total_turns: int = int(raw.get("total_turns", 0) or 0)
        self.tokens: dict[str, dict[str, Any]] = dict(raw.get("tokens") or {})
        self.transitions: dict[str, dict[str, int]] = dict(raw.get("transitions") or {})
        self.vocab: dict[str, int] = dict(SPECIAL_TOKENS)
        if isinstance(raw.get("vocab"), dict):
            for k, v in raw["vocab"].items():
                if isinstance(k, str) and isinstance(v, int) and k not in SPECIAL_TOKENS:
                    self.vocab[k] = v
        self.clusters: dict[str, dict[str, Any]] = dict(raw.get("clusters") or {})
        self.dedup_hashes: list[str] = [str(x) for x in (raw.get("dedup_hashes") or []) if isinstance(x, str)][
            -MAX_DEDUP_HASHES:
        ]

    @classmethod
    def load(cls, path: Path) -> "TokenBrain":
        if not path.is_file():
            return cls()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return cls(payload)
        except Exception:
            pass
        return cls()

    def register_token_id(self, tok: str) -> int:
        if tok in self.vocab:
            return self.vocab[tok]
        next_id = max(self.vocab.values(), default=len(SPECIAL_TOKENS) - 1) + 1
        self.vocab[tok] = next_id
        return next_id

    def encode_tokens(self, tokens: list[str], *, register: bool = False) -> list[int]:
        ids = [SPECIAL_TOKENS["<bos>"]]
        unk_id = SPECIAL_TOKENS["<unk>"]
        for tok in tokens:
            if register:
                ids.append(self.register_token_id(tok))
            else:
                ids.append(self.vocab.get(tok, unk_id))
        ids.append(SPECIAL_TOKENS["<eos>"])
        return ids

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._prune_if_needed()
        self.updated_at = _now_iso()
        payload = {
            "version": 2,
            "schema": "methyl-clustered-token-brain-v2",
            "updated_at": self.updated_at,
            "total_turns": self.total_turns,
            "vocab_size": len(self.vocab),
            "vocab": self.vocab,
            "clusters": self.clusters,
            "tokens": self.tokens,
            "transitions": self.transitions,
            "dedup_hashes": self.dedup_hashes[-MAX_DEDUP_HASHES:],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    def _prune_if_needed(self) -> None:
        if len(self.tokens) > MAX_TRACKED_TOKENS:
            keep = sorted(
                self.tokens.items(),
                key=lambda kv: (-int(kv[1].get("count", 0)), str(kv[1].get("last_seen", "")), kv[0]),
            )[:MAX_TRACKED_TOKENS]
            self.tokens = dict(keep)
        if len(self.transitions) > MAX_TRACKED_TOKENS:
            keep_tr = sorted(
                self.transitions.items(),
                key=lambda kv: (-sum(kv[1].values()), kv[0]),
            )[:MAX_TRACKED_TOKENS]
            self.transitions = dict(keep_tr)

    def _token_idf(self, token: str) -> float:
        entry = self.tokens.get(token)
        doc_freq = int(entry.get("df", entry.get("count", 1))) if entry else 0
        total = max(1, self.total_turns)
        idf = math.log((total + 1.5) / (doc_freq + 0.5)) + 0.35
        if token in _COMMON_STOP_TOKENS:
            idf *= 0.45
        return max(0.15, idf)

    def _update_cluster(
        self,
        cluster_id: str,
        p_tokens: list[str],
        r_tokens: list[str],
        quality: float,
        now: str,
    ) -> None:
        c_entry = self.clusters.setdefault(
            cluster_id,
            {
                "cluster_id": cluster_id,
                "sample_count": 0,
                "avg_quality": quality,
                "centroid_tokens": {},
                "starts": {},
                "reply_tokens": {},
                "transitions": {},
                "updated_at": now,
            },
        )
        prev_n = int(c_entry.get("sample_count", 0))
        prev_q = float(c_entry.get("avg_quality", quality))
        c_entry["sample_count"] = prev_n + 1
        c_entry["avg_quality"] = round((prev_q * prev_n + quality) / (prev_n + 1), 3)
        c_entry["updated_at"] = now

        centroid = c_entry.setdefault("centroid_tokens", {})
        for ptok in p_tokens:
            if ptok not in _COMMON_STOP_TOKENS:
                _increment_capped(centroid, ptok, delta=1, limit=MAX_CENTROID_TOKENS)
        if not centroid:
            for ptok in p_tokens[:4]:
                _increment_capped(centroid, ptok, delta=1, limit=MAX_CENTROID_TOKENS)

        _increment_capped(c_entry.setdefault("starts", {}), r_tokens[0], delta=1, limit=MAX_START_TOKENS)
        c_reply = c_entry.setdefault("reply_tokens", {})
        for rpos, rtok in enumerate(r_tokens):
            _increment_capped(c_reply, rtok, delta=(2 if rpos < 4 else 1), limit=MAX_LINKS_PER_TOKEN * 2)

        c_trans = c_entry.setdefault("transitions", {})
        for idx in range(min(len(r_tokens) - 1, 24)):
            cur_tok = r_tokens[idx]
            nxt_tok = r_tokens[idx + 1]
            bucket = c_trans.setdefault(cur_tok, {})
            _increment_capped(bucket, nxt_tok, delta=1, limit=10)
            if len(c_trans) > MAX_LINKS_PER_TOKEN * 2:
                top_tr = sorted(c_trans.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))[: MAX_LINKS_PER_TOKEN * 2]
                c_entry["transitions"] = dict(top_tr)
                c_trans = c_entry["transitions"]

    def build_sft_sample(
        self,
        prompt_text: str,
        reply_text: str,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> dict[str, Any] | None:
        """Create a curated, tokenized ChatML SFT training record if quality & safety checks pass."""
        meta = classify_training_turn(prompt_text, reply_text)
        if not meta["is_trainable"]:
            return None
        p_tokens = tokenize_text(prompt_text, max_tokens=64)
        r_tokens = tokenize_text(reply_text, max_tokens=160)
        if not r_tokens and ("```" in (reply_text or "") or "FILE:" in (reply_text or "")):
            r_tokens = tokenize_text(re.sub(r"```|FILE:", " ", reply_text or ""), max_tokens=160)
        if not p_tokens or not r_tokens:
            return None

        clean_p = (prompt_text or "").strip()[:2500]
        clean_r = (reply_text or "").strip()[:12000]
        digest = _sample_hash(meta["cluster"], clean_p, clean_r)

        return {
            "id": digest,
            "schema": "methyl-sft-cluster-v2",
            "cluster": meta["cluster"],
            "subcluster": meta["subcluster"],
            "language": meta["language"],
            "quality": meta["quality"],
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": clean_p},
                {"role": "assistant", "content": clean_r},
            ],
            "prompt_tokens": p_tokens,
            "completion_tokens": r_tokens,
            "input_ids": self.encode_tokens(p_tokens, register=True),
            "completion_ids": self.encode_tokens(r_tokens, register=True),
            "created_at": _now_iso(),
        }

    def learn(self, prompt_text: str, reply_text: str) -> dict[str, Any]:
        """Break prompt and reply into tokens, register vocab IDs, and cluster training patterns."""
        meta = classify_training_turn(prompt_text, reply_text)
        if not meta["is_trainable"]:
            return {"learned_prompt_tokens": 0, "learned_reply_tokens": 0, "cluster": meta["cluster"]}

        prompt_prose = _extract_prose_for_learning(prompt_text)
        reply_prose = _extract_prose_for_learning(reply_text)
        p_tokens = tokenize_text(prompt_prose, max_tokens=48)
        r_tokens = tokenize_text(reply_prose, max_tokens=48)
        if not p_tokens or not r_tokens:
            return {"learned_prompt_tokens": 0, "learned_reply_tokens": 0, "cluster": meta["cluster"]}

        self.total_turns += 1
        seen_in_prompt = set(p_tokens)
        unique_p_ordered = list(dict.fromkeys(p_tokens))
        now = _now_iso()

        for tok in unique_p_ordered:
            self.register_token_id(tok)
        for tok in r_tokens:
            self.register_token_id(tok)

        # 1. Update global reply token transitions (Markov chain across reply words)
        first_rtok = r_tokens[0]
        for idx in range(len(r_tokens) - 1):
            cur_tok = r_tokens[idx]
            nxt_tok = r_tokens[idx + 1]
            tr_bucket = self.transitions.setdefault(cur_tok, {})
            _increment_capped(tr_bucket, nxt_tok, delta=1, limit=MAX_TRANSITIONS_PER_TOKEN)

        # 2. Store each individual prompt token separately with its own reply associations & next-word edges
        cluster_id = str(meta["cluster"])
        for ptok in unique_p_ordered:
            entry = self.tokens.setdefault(
                ptok,
                {
                    "id": self.vocab.get(ptok, 3),
                    "count": 0,
                    "df": 0,
                    "cluster": cluster_id,
                    "last_seen": now,
                    "starts": {},
                    "reply_tokens": {},
                    "next_reply": {},
                },
            )
            entry["id"] = self.vocab.get(ptok, entry.get("id", 3))
            entry["cluster"] = cluster_id
            entry["count"] = int(entry.get("count", 0)) + p_tokens.count(ptok)
            if ptok in seen_in_prompt:
                entry["df"] = int(entry.get("df", 0)) + 1
            entry["last_seen"] = now

            starts = entry.setdefault("starts", {})
            _increment_capped(starts, first_rtok, delta=1, limit=MAX_START_TOKENS)

            reply_map = entry.setdefault("reply_tokens", {})
            for rpos, rtok in enumerate(r_tokens):
                weight = 2 if rpos < 4 else 1
                _increment_capped(reply_map, rtok, delta=weight, limit=MAX_LINKS_PER_TOKEN)

            next_map = entry.setdefault("next_reply", {})
            for idx in range(min(len(r_tokens) - 1, 20)):
                cur_tok = r_tokens[idx]
                nxt_tok = r_tokens[idx + 1]
                cur_bucket = next_map.setdefault(cur_tok, {})
                _increment_capped(cur_bucket, nxt_tok, delta=1, limit=8)
                if len(next_map) > MAX_LINKS_PER_TOKEN:
                    top_keys = sorted(
                        next_map.items(),
                        key=lambda kv: (-sum(kv[1].values()), kv[0]),
                    )[:MAX_LINKS_PER_TOKEN]
                    entry["next_reply"] = dict(top_keys)
                    next_map = entry["next_reply"]

        # 3. Also store adjacent prompt bigrams (e.g., "kese+ho", "kon+ho") as bonus composite keys
        for idx in range(len(p_tokens) - 1):
            bkey = f"{p_tokens[idx]}+{p_tokens[idx + 1]}"
            bentry = self.tokens.setdefault(
                bkey,
                {
                    "count": 0,
                    "df": 0,
                    "cluster": cluster_id,
                    "last_seen": now,
                    "starts": {},
                    "reply_tokens": {},
                    "next_reply": {},
                },
            )
            bentry["cluster"] = cluster_id
            bentry["count"] = int(bentry.get("count", 0)) + 1
            bentry["df"] = int(bentry.get("df", 0)) + 1
            bentry["last_seen"] = now
            _increment_capped(bentry.setdefault("starts", {}), first_rtok, delta=2, limit=MAX_START_TOKENS)
            b_reply = bentry.setdefault("reply_tokens", {})
            for rtok in r_tokens[:16]:
                _increment_capped(b_reply, rtok, delta=2, limit=MAX_LINKS_PER_TOKEN)

        # 4. Update semantic cluster centroid & cluster-scoped Markov weights
        self._update_cluster(cluster_id, p_tokens, r_tokens, float(meta["quality"]), now)

        return {
            "learned_prompt_tokens": len(unique_p_ordered),
            "learned_reply_tokens": len(r_tokens),
            "cluster": cluster_id,
            "language": meta["language"],
            "quality": meta["quality"],
            "vocab_size": len(self.vocab),
        }

    def _predict_cluster(self, p_tokens: list[str], prompt_text: str) -> str:
        rule_cluster = classify_training_turn(prompt_text, "")["cluster"]
        if not self.clusters:
            return rule_cluster
        p_set = set(p_tokens)
        best_cid = rule_cluster
        best_score = 0.0
        for cid, cent_obj in self.clusters.items():
            centroid = cent_obj.get("centroid_tokens") or {}
            total_c = max(1, sum(int(v) for v in centroid.values()))
            overlap = sum(float(centroid.get(t, 0)) / total_c for t in p_set)
            if cid == rule_cluster:
                overlap += 0.35
            if overlap > best_score:
                best_score = overlap
                best_cid = cid
        return best_cid

    def recall_and_compose(self, prompt_text: str, *, max_reply_tokens: int = 16) -> dict[str, Any]:
        """Route prompt to semantic cluster, match tokens, and compose a clean reply + prompt hint."""
        p_tokens = tokenize_text(prompt_text, max_tokens=32)
        if not p_tokens or not self.tokens:
            return {
                "matched_tokens": [],
                "cluster": "general_dialogue",
                "prompt_hint": "",
                "composed_reply": "",
                "confidence": 0.0,
            }

        predicted_cluster = self._predict_cluster(p_tokens, prompt_text)
        query_keys: list[tuple[str, float]] = []
        seen_q: set[str] = set()
        for tok in p_tokens:
            if tok not in seen_q and tok in self.tokens:
                seen_q.add(tok)
                w = self._token_idf(tok)
                if self.tokens[tok].get("cluster") == predicted_cluster:
                    w *= 1.2
                query_keys.append((tok, w))
        for idx in range(len(p_tokens) - 1):
            bkey = f"{p_tokens[idx]}+{p_tokens[idx + 1]}"
            if bkey not in seen_q and bkey in self.tokens:
                seen_q.add(bkey)
                query_keys.append((bkey, self._token_idf(bkey) * 1.45))

        if not query_keys:
            return {
                "matched_tokens": [],
                "cluster": predicted_cluster,
                "prompt_hint": "",
                "composed_reply": "",
                "confidence": 0.0,
            }

        start_scores: dict[str, float] = {}
        reply_affinities: dict[str, float] = {}
        local_transitions: dict[str, dict[str, float]] = {}

        for key, k_weight in query_keys:
            entry = self.tokens[key]
            total_reply_mass = max(1, sum(int(v) for v in (entry.get("reply_tokens") or {}).values()))
            total_start_mass = max(1, sum(int(v) for v in (entry.get("starts") or {}).values()))

            for stok, scnt in (entry.get("starts") or {}).items():
                start_scores[stok] = start_scores.get(stok, 0.0) + k_weight * (float(scnt) / total_start_mass)

            for rtok, rcnt in (entry.get("reply_tokens") or {}).items():
                reply_affinities[rtok] = reply_affinities.get(rtok, 0.0) + k_weight * (float(rcnt) / total_reply_mass)

            for cur_tok, nxt_bucket in (entry.get("next_reply") or {}).items():
                agg_bucket = local_transitions.setdefault(cur_tok, {})
                for nxt_tok, ncnt in nxt_bucket.items():
                    agg_bucket[nxt_tok] = agg_bucket.get(nxt_tok, 0.0) + k_weight * float(ncnt)

        # Blend cluster-level priors gently so domain tone stays cohesive
        cluster_obj = self.clusters.get(predicted_cluster) or {}
        if cluster_obj:
            c_reply_mass = max(1, sum(int(v) for v in (cluster_obj.get("reply_tokens") or {}).values()))
            for rtok, rcnt in (cluster_obj.get("reply_tokens") or {}).items():
                if rtok in reply_affinities:
                    reply_affinities[rtok] += 0.35 * (float(rcnt) / c_reply_mass)

        if not reply_affinities:
            return {
                "matched_tokens": [k for k, _ in query_keys if "+" not in k],
                "cluster": predicted_cluster,
                "prompt_hint": "",
                "composed_reply": "",
                "confidence": 0.0,
            }

        best_start = max(
            start_scores.items() if start_scores else reply_affinities.items(),
            key=lambda kv: (kv[1] + 0.35 * reply_affinities.get(kv[0], 0.0), kv[0]),
        )[0]

        cluster_transitions = cluster_obj.get("transitions") or {}
        stitched: list[str] = [best_start]
        used_bigrams: set[tuple[str, str]] = set()
        for _ in range(max_reply_tokens - 1):
            cur = stitched[-1]
            candidates: dict[str, float] = {}

            for nxt_tok, lscore in local_transitions.get(cur, {}).items():
                candidates[nxt_tok] = candidates.get(nxt_tok, 0.0) + lscore * 2.0 + reply_affinities.get(nxt_tok, 0.0) * 1.5

            for nxt_tok, ccnt in (cluster_transitions.get(cur) or {}).items():
                aff = reply_affinities.get(nxt_tok, 0.0)
                if aff > 0:
                    candidates[nxt_tok] = candidates.get(nxt_tok, 0.0) + math.log1p(ccnt) * 0.6 + aff * 1.2

            for nxt_tok, gcnt in self.transitions.get(cur, {}).items():
                aff = reply_affinities.get(nxt_tok, 0.0)
                if aff > 0 or lscore_present(local_transitions, cur, nxt_tok):
                    candidates[nxt_tok] = candidates.get(nxt_tok, 0.0) + math.log1p(gcnt) * 0.45 + aff * 1.6

            if not candidates:
                break

            ranked = sorted(candidates.items(), key=lambda kv: (-kv[1], kv[0]))
            chosen = ""
            for cand_tok, _score in ranked:
                if cand_tok == cur or (cur, cand_tok) in used_bigrams:
                    continue
                if stitched.count(cand_tok) >= 2 and cand_tok not in _COMMON_STOP_TOKENS:
                    continue
                chosen = cand_tok
                break
            if not chosen:
                break
            used_bigrams.add((cur, chosen))
            stitched.append(chosen)

        unigram_matches = [k for k, _ in sorted(query_keys, key=lambda kv: -kv[1]) if "+" not in k]
        coverage = len(unigram_matches) / max(1, len(set(p_tokens)))
        confidence = round(min(1.0, coverage * min(1.0, len(stitched) / 4.0)), 3)

        composed_raw = " ".join(stitched).strip()
        composed = (composed_raw[:1].upper() + composed_raw[1:]) if composed_raw else ""

        hint_parts: list[str] = []
        for tok in unigram_matches[:3]:
            top_links = sorted(
                (self.tokens[tok].get("reply_tokens") or {}).items(),
                key=lambda kv: (-kv[1], kv[0]),
            )[:3]
            if top_links:
                hint_parts.append(f"{tok}->[{','.join(w for w, _ in top_links)}]")
        prompt_hint = f"[{predicted_cluster}] " + "; ".join(hint_parts) if hint_parts else ""
        if len(prompt_hint) > 140:
            prompt_hint = prompt_hint[:137] + "..."

        return {
            "matched_tokens": unigram_matches,
            "cluster": predicted_cluster,
            "prompt_hint": prompt_hint,
            "composed_reply": composed,
            "confidence": confidence,
        }


def lscore_present(local_transitions: dict[str, dict[str, float]], cur: str, nxt: str) -> bool:
    return nxt in local_transitions.get(cur, {})


def append_sft_training_artifacts(
    training_dir: Path,
    sample: dict[str, Any],
    brain: TokenBrain,
    *,
    anonymize: bool = False,
    user_id: str | None = None,
) -> bool:
    """Persist deduplicated ChatML SFT JSONL shards, cluster manifest, and tokenizer vocab."""
    training_dir.mkdir(parents=True, exist_ok=True)
    clusters_dir = training_dir / "clusters"
    clusters_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = training_dir / "cluster_manifest.json"
    vocab_path = training_dir / "tokenizer_vocab.json"
    dataset_path = training_dir / "sft_dataset.jsonl"

    manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest = loaded
        except Exception:
            manifest = {}

    dedup_set = set(manifest.get("dedup_hashes") or [])
    sample_id = str(sample.get("id") or "")
    if not sample_id or sample_id in dedup_set:
        return False

    record = dict(sample)
    if not anonymize and user_id:
        record["user_id"] = user_id

    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    cluster_id = str(record.get("cluster") or "general_dialogue")
    cluster_file = clusters_dir / f"{cluster_id}.jsonl"

    with dataset_path.open("a", encoding="utf-8") as f:
        f.write(line)
    with cluster_file.open("a", encoding="utf-8") as f:
        f.write(line)

    dedup_hashes = list(manifest.get("dedup_hashes") or [])
    dedup_hashes.append(sample_id)
    if len(dedup_hashes) > MAX_DEDUP_HASHES:
        dedup_hashes = dedup_hashes[-MAX_DEDUP_HASHES:]

    clusters_meta = dict(manifest.get("clusters") or {})
    c_meta = dict(
        clusters_meta.get(cluster_id)
        or {
            "shard": f"clusters/{cluster_id}.jsonl",
            "samples": 0,
            "languages": {},
            "top_tokens": [],
        }
    )
    c_meta["samples"] = int(c_meta.get("samples", 0)) + 1
    langs = dict(c_meta.get("languages") or {})
    lang = str(record.get("language") or "hinglish")
    langs[lang] = int(langs.get(lang, 0)) + 1
    c_meta["languages"] = langs
    c_meta["avg_quality"] = float((brain.clusters.get(cluster_id) or {}).get("avg_quality", record.get("quality", 1.0)))
    centroid = (brain.clusters.get(cluster_id) or {}).get("centroid_tokens") or {}
    c_meta["top_tokens"] = [k for k, _ in sorted(centroid.items(), key=lambda kv: (-kv[1], kv[0]))[:12]]
    c_meta["updated_at"] = _now_iso()
    clusters_meta[cluster_id] = c_meta

    manifest_out = {
        "schema": "methyl-sft-cluster-v2",
        "format": "chatml-jsonl",
        "updated_at": _now_iso(),
        "total_samples": sum(int(v.get("samples", 0)) for v in clusters_meta.values()),
        "total_clusters": len(clusters_meta),
        "vocab_size": len(brain.vocab),
        "dataset_file": "sft_dataset.jsonl",
        "vocab_file": "tokenizer_vocab.json",
        "clusters": clusters_meta,
        "dedup_hashes": dedup_hashes,
    }
    manifest_path.write_text(json.dumps(manifest_out, ensure_ascii=False, indent=2), encoding="utf-8")

    vocab_out = {
        "schema": "methyl-tokenizer-vocab-v2",
        "updated_at": _now_iso(),
        "vocab_size": len(brain.vocab),
        "special_tokens": SPECIAL_TOKENS,
        "token_to_id": brain.vocab,
    }
    vocab_path.write_text(json.dumps(vocab_out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return True
