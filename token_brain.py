"""Word-by-word token training, storage, and reply composition for Methyl."""

from __future__ import annotations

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

MAX_TRACKED_TOKENS = 2000
MAX_LINKS_PER_TOKEN = 24
MAX_TRANSITIONS_PER_TOKEN = 14
MAX_START_TOKENS = 12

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


class TokenBrain:
    """Persistent word-level token memory that maps individual prompt tokens to reply tokens."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        raw = data if isinstance(data, dict) else {}
        self.version: int = int(raw.get("version", 1) or 1)
        self.updated_at: str = str(raw.get("updated_at") or _now_iso())
        self.total_turns: int = int(raw.get("total_turns", 0) or 0)
        self.tokens: dict[str, dict[str, Any]] = dict(raw.get("tokens") or {})
        self.transitions: dict[str, dict[str, int]] = dict(raw.get("transitions") or {})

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

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._prune_if_needed()
        self.updated_at = _now_iso()
        payload = {
            "version": self.version,
            "updated_at": self.updated_at,
            "total_turns": self.total_turns,
            "tokens": self.tokens,
            "transitions": self.transitions,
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

    def learn(self, prompt_text: str, reply_text: str) -> dict[str, Any]:
        """Break prompt and reply into tokens and store per-token links and transitions."""
        prompt_prose = _extract_prose_for_learning(prompt_text)
        reply_prose = _extract_prose_for_learning(reply_text)
        p_tokens = tokenize_text(prompt_prose, max_tokens=48)
        r_tokens = tokenize_text(reply_prose, max_tokens=48)
        if not p_tokens or not r_tokens:
            return {"learned_prompt_tokens": 0, "learned_reply_tokens": 0}

        # Ignore error-like replies so transient glitches do not pollute token memory.
        low_reply = reply_prose.lower()
        if any(err in low_reply for err in ("sorry, error", "error aaya", "target crashed", "session refresh")):
            return {"learned_prompt_tokens": 0, "learned_reply_tokens": 0}

        self.total_turns += 1
        seen_in_prompt = set(p_tokens)
        unique_p_ordered = list(dict.fromkeys(p_tokens))
        now = _now_iso()

        # 1. Update global reply token transitions (Markov chain across reply words)
        first_rtok = r_tokens[0]
        for idx in range(len(r_tokens) - 1):
            cur_tok = r_tokens[idx]
            nxt_tok = r_tokens[idx + 1]
            tr_bucket = self.transitions.setdefault(cur_tok, {})
            _increment_capped(tr_bucket, nxt_tok, delta=1, limit=MAX_TRANSITIONS_PER_TOKEN)

        # 2. Store each individual prompt token separately with its own reply associations & next-word edges
        for ptok in unique_p_ordered:
            entry = self.tokens.setdefault(
                ptok,
                {
                    "count": 0,
                    "df": 0,
                    "last_seen": now,
                    "starts": {},
                    "reply_tokens": {},
                    "next_reply": {},
                },
            )
            entry["count"] = int(entry.get("count", 0)) + p_tokens.count(ptok)
            if ptok in seen_in_prompt:
                entry["df"] = int(entry.get("df", 0)) + 1
            entry["last_seen"] = now

            starts = entry.setdefault("starts", {})
            _increment_capped(starts, first_rtok, delta=1, limit=MAX_START_TOKENS)

            reply_map = entry.setdefault("reply_tokens", {})
            for rpos, rtok in enumerate(r_tokens):
                # Slight boost for earlier response tokens that anchor the reply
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
                    "last_seen": now,
                    "starts": {},
                    "reply_tokens": {},
                    "next_reply": {},
                },
            )
            bentry["count"] = int(bentry.get("count", 0)) + 1
            bentry["df"] = int(bentry.get("df", 0)) + 1
            bentry["last_seen"] = now
            _increment_capped(bentry.setdefault("starts", {}), first_rtok, delta=2, limit=MAX_START_TOKENS)
            b_reply = bentry.setdefault("reply_tokens", {})
            for rtok in r_tokens[:16]:
                _increment_capped(b_reply, rtok, delta=2, limit=MAX_LINKS_PER_TOKEN)

        return {
            "learned_prompt_tokens": len(unique_p_ordered),
            "learned_reply_tokens": len(r_tokens),
        }

    def recall_and_compose(self, prompt_text: str, *, max_reply_tokens: int = 16) -> dict[str, Any]:
        """Combine individual matched prompt tokens + Markov transitions to compose a reply & prompt hint."""
        p_tokens = tokenize_text(prompt_text, max_tokens=32)
        if not p_tokens or not self.tokens:
            return {
                "matched_tokens": [],
                "prompt_hint": "",
                "composed_reply": "",
                "confidence": 0.0,
            }

        query_keys: list[tuple[str, float]] = []
        seen_q: set[str] = set()
        for tok in p_tokens:
            if tok not in seen_q and tok in self.tokens:
                seen_q.add(tok)
                query_keys.append((tok, self._token_idf(tok)))
        for idx in range(len(p_tokens) - 1):
            bkey = f"{p_tokens[idx]}+{p_tokens[idx + 1]}"
            if bkey not in seen_q and bkey in self.tokens:
                seen_q.add(bkey)
                query_keys.append((bkey, self._token_idf(bkey) * 1.45))

        if not query_keys:
            return {
                "matched_tokens": [],
                "prompt_hint": "",
                "composed_reply": "",
                "confidence": 0.0,
            }

        # Aggregate start scores, reply-token affinities, and per-token transition weights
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

        if not reply_affinities:
            return {
                "matched_tokens": [k for k, _ in query_keys if "+" not in k],
                "prompt_hint": "",
                "composed_reply": "",
                "confidence": 0.0,
            }

        # Pick highest-scoring start token (combining start probability & affinity)
        best_start = max(
            start_scores.items() if start_scores else reply_affinities.items(),
            key=lambda kv: (kv[1] + 0.35 * reply_affinities.get(kv[0], 0.0), kv[0]),
        )[0]

        # Stitch token-by-token using local token transitions + global transitions + affinity score
        stitched: list[str] = [best_start]
        used_bigrams: set[tuple[str, str]] = set()
        for _ in range(max_reply_tokens - 1):
            cur = stitched[-1]
            candidates: dict[str, float] = {}

            for nxt_tok, lscore in local_transitions.get(cur, {}).items():
                candidates[nxt_tok] = candidates.get(nxt_tok, 0.0) + lscore * 2.0 + reply_affinities.get(nxt_tok, 0.0) * 1.5

            for nxt_tok, gcnt in self.transitions.get(cur, {}).items():
                aff = reply_affinities.get(nxt_tok, 0.0)
                if aff > 0 or lscore_present(local_transitions, cur, nxt_tok):
                    candidates[nxt_tok] = candidates.get(nxt_tok, 0.0) + math.log1p(gcnt) * 0.45 + aff * 1.6

            if not candidates:
                break

            # Filter immediate loops / already-used edges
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

        # Compact hint (<= 140 chars) mapping top distinctive tokens -> learned words for Gemini prompt context
        hint_parts: list[str] = []
        for tok in unigram_matches[:3]:
            top_links = sorted(
                (self.tokens[tok].get("reply_tokens") or {}).items(),
                key=lambda kv: (-kv[1], kv[0]),
            )[:3]
            if top_links:
                hint_parts.append(f"{tok}->[{','.join(w for w, _ in top_links)}]")
        prompt_hint = "; ".join(hint_parts)
        if len(prompt_hint) > 140:
            prompt_hint = prompt_hint[:137] + "..."

        return {
            "matched_tokens": unigram_matches,
            "prompt_hint": prompt_hint,
            "composed_reply": composed,
            "confidence": confidence,
        }


def lscore_present(local_transitions: dict[str, dict[str, float]], cur: str, nxt: str) -> bool:
    return nxt in local_transitions.get(cur, {})
