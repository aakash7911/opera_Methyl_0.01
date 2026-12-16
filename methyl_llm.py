"""0% to 100% Autoregressive Transformer LLM & Byte-Level BPE Tokenizer trained from scratch."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import random
from typing import Any

try:
    import numpy as np  # type: ignore

    HAS_NUMPY = True
except Exception:
    np = None  # type: ignore
    HAS_NUMPY = False

SPECIAL_TOKENS: list[str] = [
    "<pad>",
    "<bos>",
    "<eos>",
    "<unk>",
    "<system>",
    "<user>",
    "<assistant>",
    "<code_start>",
    "<code_end>",
]
PAD_ID = 0
BOS_ID = 1
EOS_ID = 2
UNK_ID = 3
SYS_ID = 4
USR_ID = 5
AST_ID = 6
BYTE_OFFSET = len(SPECIAL_TOKENS)
BASE_VOCAB_SIZE = BYTE_OFFSET + 256  # 9 specials + 256 UTF-8 bytes = 265 lossless tokens


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class MethylBPETokenizer:
    """Lossless multilingual byte-level BPE tokenizer supporting Hindi, Hinglish, English, world scripts & code."""

    def __init__(self, merges: list[tuple[int, int, int]] | None = None) -> None:
        self.merges: list[tuple[int, int, int]] = [tuple(m) for m in (merges or [])]  # (a, b, new_id)
        self._merge_lookup: dict[tuple[int, int], int] = {(a, b): nid for a, b, nid in self.merges}
        self._id_to_bytes: dict[int, bytes] = {BYTE_OFFSET + b: bytes([b]) for b in range(256)}
        for a, b, nid in self.merges:
            self._id_to_bytes[nid] = self._id_to_bytes.get(a, b"") + self._id_to_bytes.get(b, b"")

    @property
    def vocab_size(self) -> int:
        return BASE_VOCAB_SIZE + len(self.merges)

    def encode_text(self, text: str, *, max_len: int = 128) -> list[int]:
        raw = (text or "").encode("utf-8", errors="replace")
        ids = [BYTE_OFFSET + b for b in raw[: max_len * 3]]
        for a, b, nid in self.merges:
            if len(ids) < 2:
                break
            merged: list[int] = []
            i = 0
            while i < len(ids):
                if i + 1 < len(ids) and ids[i] == a and ids[i + 1] == b:
                    merged.append(nid)
                    i += 2
                else:
                    merged.append(ids[i])
                    i += 1
            ids = merged
        return ids[:max_len]

    def encode_chat_turn(self, prompt: str, reply: str, *, max_len: int = 96) -> list[int]:
        p_ids = self.encode_text(prompt, max_len=max(16, max_len // 3))
        r_ids = self.encode_text(reply, max_len=max(24, max_len - len(p_ids) - 4))
        seq = [BOS_ID, USR_ID, *p_ids, AST_ID, *r_ids, EOS_ID]
        return seq[:max_len]

    def decode_ids(self, ids: list[int]) -> str:
        buf = bytearray()
        for tid in ids:
            if tid < BYTE_OFFSET:
                if tid == AST_ID:
                    buf.extend(b"\nAssistant: ")
                elif tid == USR_ID:
                    buf.extend(b"User: ")
                continue
            buf.extend(self._id_to_bytes.get(int(tid), b""))
        return buf.decode("utf-8", errors="replace")

    def learn_merges(self, texts: list[str], *, max_new_merges: int = 16, max_total_merges: int = 256) -> int:
        """Learn frequent multilingual & code subword BPE merges incrementally."""
        added = 0
        if len(self.merges) >= max_total_merges or not texts:
            return 0
        seqs = [self.encode_text(t, max_len=160) for t in texts if t.strip()]
        for _ in range(max_new_merges):
            if len(self.merges) >= max_total_merges:
                break
            pairs: Counter[tuple[int, int]] = Counter()
            for seq in seqs:
                for i in range(len(seq) - 1):
                    if seq[i] >= BYTE_OFFSET and seq[i + 1] >= BYTE_OFFSET:
                        pairs[(seq[i], seq[i + 1])] += 1
            if not pairs:
                break
            best_pair, freq = pairs.most_common(1)[0]
            if freq < 2:
                break
            new_id = BASE_VOCAB_SIZE + len(self.merges)
            a, b = best_pair
            self.merges.append((a, b, new_id))
            self._merge_lookup[(a, b)] = new_id
            self._id_to_bytes[new_id] = self._id_to_bytes.get(a, b"") + self._id_to_bytes.get(b, b"")
            # Apply merge in-memory to sequences
            new_seqs: list[list[int]] = []
            for seq in seqs:
                out: list[int] = []
                i = 0
                while i < len(seq):
                    if i + 1 < len(seq) and seq[i] == a and seq[i + 1] == b:
                        out.append(new_id)
                        i += 2
                    else:
                        out.append(seq[i])
                        i += 1
                new_seqs.append(out)
            seqs = new_seqs
            added += 1
        return added

    def to_dict(self) -> dict[str, Any]:
        return {
            "special_tokens": SPECIAL_TOKENS,
            "base_vocab_size": BASE_VOCAB_SIZE,
            "vocab_size": self.vocab_size,
            "merges": [list(m) for m in self.merges],
        }


def _gelu_np(x):
    return 0.5 * x * (1.0 + np.tanh(math.sqrt(2.0 / math.pi) * (x + 0.044715 * (x**3))))


def _dgelu_np(x):
    # Smooth numerical derivative of GELU
    c = math.sqrt(2.0 / math.pi)
    u = c * (x + 0.044715 * (x**3))
    t = np.tanh(u)
    sech2 = 1.0 - t * t
    du = c * (1.0 + 3.0 * 0.044715 * (x**2))
    return 0.5 * (1.0 + t) + 0.5 * x * sech2 * du


class MethylTransformerLLM:
    """Compact causal autoregressive Transformer trained from 0% weights via backpropagation."""

    def __init__(
        self,
        *,
        max_vocab: int = 521,
        d_model: int = 48,
        n_heads: int = 4,
        d_ff: int = 96,
        ctx_len: int = 72,
        seed: int = 42,
        tokenizer: MethylBPETokenizer | None = None,
    ) -> None:
        self.max_vocab = max_vocab
        self.d_model = d_model
        self.n_heads = n_heads
        self.head_dim = d_model // n_heads
        self.d_ff = d_ff
        self.ctx_len = ctx_len
        self.tokenizer = tokenizer or MethylBPETokenizer()

        self.step: int = 0
        self.total_tokens_trained: int = 0
        self.initial_loss: float = math.log(max_vocab)
        self.current_loss: float = self.initial_loss
        self.best_loss: float = self.initial_loss
        self.target_steps: int = 2000
        self.clusters_trained: dict[str, int] = {}
        self.languages_trained: dict[str, int] = {}
        self.loss_history: list[dict[str, Any]] = []
        self.updated_at: str = _now_iso()

        if HAS_NUMPY:
            rng = np.random.default_rng(seed)
            scale = 0.08
            self.E = (rng.standard_normal((max_vocab, d_model)) * scale).astype(np.float32)
            self.P = (rng.standard_normal((ctx_len, d_model)) * scale).astype(np.float32)
            self.Wq = (rng.standard_normal((d_model, d_model)) * scale).astype(np.float32)
            self.Wk = (rng.standard_normal((d_model, d_model)) * scale).astype(np.float32)
            self.Wv = (rng.standard_normal((d_model, d_model)) * scale).astype(np.float32)
            self.Wo = (rng.standard_normal((d_model, d_model)) * scale).astype(np.float32)
            self.W1 = (rng.standard_normal((d_model, d_ff)) * scale).astype(np.float32)
            self.b1 = np.zeros((d_ff,), dtype=np.float32)
            self.W2 = (rng.standard_normal((d_ff, d_model)) * scale).astype(np.float32)
            self.b2 = np.zeros((d_model,), dtype=np.float32)
            self.W_out = (rng.standard_normal((d_model, max_vocab)) * scale).astype(np.float32)
            self.b_out = np.zeros((max_vocab,), dtype=np.float32)
        else:
            # Lightweight pure-Python unigram/bigram fallback weights if numpy unavailable
            self.py_logits: dict[str, dict[str, float]] = {}

    def progress_pct(self) -> float:
        if self.step <= 0:
            return 0.0
        step_pct = min(1.0, self.step / max(1, self.target_steps))
        loss_drop = max(0.0, (self.initial_loss - self.current_loss) / max(0.5, self.initial_loss - 0.6))
        combined = 0.65 * step_pct + 0.35 * min(1.0, loss_drop)
        return round(min(100.0, combined * 100.0), 2)

    def _forward_np(self, idx_seq):
        T = len(idx_seq)
        x0 = self.E[idx_seq] + self.P[:T]  # [T, D]
        # Causal Single-Block Multi-Head Self-Attention
        Q = x0 @ self.Wq
        K = x0 @ self.Wk
        V = x0 @ self.Wv

        Qh = Q.reshape(T, self.n_heads, self.head_dim).transpose(1, 0, 2)  # [H, T, Dh]
        Kh = K.reshape(T, self.n_heads, self.head_dim).transpose(1, 0, 2)
        Vh = V.reshape(T, self.n_heads, self.head_dim).transpose(1, 0, 2)

        scores = np.matmul(Qh, Kh.transpose(0, 2, 1)) / math.sqrt(self.head_dim)
        mask = np.triu(np.ones((T, T), dtype=bool), k=1)
        scores[:, mask] = -1e9
        scores_shift = scores - scores.max(axis=-1, keepdims=True)
        exp_s = np.exp(scores_shift)
        attn = exp_s / (exp_s.sum(axis=-1, keepdims=True) + 1e-9)  # [H, T, T]

        ctx = np.matmul(attn, Vh).transpose(1, 0, 2).reshape(T, self.d_model)
        h_att = x0 + (ctx @ self.Wo)

        # Feed-Forward MLP + residual
        z1 = h_att @ self.W1 + self.b1
        a1 = _gelu_np(z1)
        h_out = h_att + (a1 @ self.W2 + self.b2)

        logits = h_out @ self.W_out + self.b_out  # [T, V]
        cache = (idx_seq, x0, Q, K, V, Qh, Kh, Vh, attn, ctx, h_att, z1, a1, h_out)
        return logits, cache

    def train_on_sequence(self, token_ids: list[int], *, lr: float = 0.025, epochs: int = 2) -> float:
        """Perform forward + analytical backprop gradient descent on one tokenized sequence."""
        seq = [min(int(t), self.max_vocab - 1) for t in token_ids[: self.ctx_len]]
        if len(seq) < 3:
            return float(self.current_loss)

        inp = seq[:-1]
        tgt = seq[1:]
        T = len(inp)

        if not HAS_NUMPY:
            # Pure Python fallback: update bigram log-weights safely
            total_loss = 0.0
            for a, b in zip(inp, tgt):
                row = self.py_logits.setdefault(str(a), {})
                row[str(b)] = row.get(str(b), 0.0) + lr * 2.0
                s = sum(math.exp(min(10.0, v)) for v in row.values()) + 1.0
                total_loss += -math.log(max(1e-6, math.exp(min(10.0, row[str(b)])) / s))
            loss = total_loss / T
            self.step += 1
            self.total_tokens_trained += T
            self.current_loss = round(loss, 4)
            self.best_loss = round(min(self.best_loss, loss), 4)
            return loss

        idx_arr = np.array(inp, dtype=np.int32)
        tgt_arr = np.array(tgt, dtype=np.int32)
        last_loss = self.current_loss

        for _ in range(max(1, epochs)):
            logits, cache = self._forward_np(idx_arr)
            logits_shift = logits - logits.max(axis=-1, keepdims=True)
            exp_l = np.exp(logits_shift)
            probs = exp_l / (exp_l.sum(axis=-1, keepdims=True) + 1e-9)

            p_true = probs[np.arange(T), tgt_arr]
            loss = float(-np.mean(np.log(np.clip(p_true, 1e-7, 1.0))))
            last_loss = loss

            # Backpropagation
            dlogits = probs.copy()
            dlogits[np.arange(T), tgt_arr] -= 1.0
            dlogits /= float(T)

            _, x0, Q, K, V, Qh, Kh, Vh, attn, ctx, h_att, z1, a1, h_out = cache

            dW_out = h_out.T @ dlogits
            db_out = dlogits.sum(axis=0)
            dh_out = dlogits @ self.W_out.T

            # FFN backward
            dW2 = a1.T @ dh_out
            db2 = dh_out.sum(axis=0)
            da1 = dh_out @ self.W2.T
            dz1 = da1 * _dgelu_np(z1)
            dW1 = h_att.T @ dz1
            db1 = dz1.sum(axis=0)
            dh_att = dh_out + (dz1 @ self.W1.T)

            # Attention output projection backward
            dWo = ctx.T @ dh_att
            dctx = dh_att @ self.Wo.T
            dctx_h = dctx.reshape(T, self.n_heads, self.head_dim).transpose(1, 0, 2)

            dattn = np.matmul(dctx_h, Vh.transpose(0, 2, 1))
            dVh = np.matmul(attn.transpose(0, 2, 1), dctx_h)

            # Softmax backward for attention weights
            dot = (dattn * attn).sum(axis=-1, keepdims=True)
            dscores = attn * (dattn - dot) / math.sqrt(self.head_dim)
            dQh = np.matmul(dscores, Kh)
            dKh = np.matmul(dscores.transpose(0, 2, 1), Qh)

            dQ = dQh.transpose(1, 0, 2).reshape(T, self.d_model)
            dK = dKh.transpose(1, 0, 2).reshape(T, self.d_model)
            dV = dVh.transpose(1, 0, 2).reshape(T, self.d_model)

            dWq = x0.T @ dQ
            dWk = x0.T @ dK
            dWv = x0.T @ dV

            dx0 = dh_att + (dQ @ self.Wq.T) + (dK @ self.Wk.T) + (dV @ self.Wv.T)

            # Gradient clipping for numerical stability
            grads = [dW_out, db_out, dW2, db2, dW1, db1, dWo, dWq, dWk, dWv, dx0]
            total_norm = math.sqrt(sum(float(np.sum(g * g)) for g in grads))
            clip_coef = min(1.0, 2.0 / max(1e-6, total_norm))

            self.W_out -= lr * clip_coef * dW_out
            self.b_out -= lr * clip_coef * db_out
            self.W2 -= lr * clip_coef * dW2
            self.b2 -= lr * clip_coef * db2
            self.W1 -= lr * clip_coef * dW1
            self.b1 -= lr * clip_coef * db1
            self.Wo -= lr * clip_coef * dWo
            self.Wq -= lr * clip_coef * dWq
            self.Wk -= lr * clip_coef * dWk
            self.Wv -= lr * clip_coef * dWv
            np.add.at(self.E, idx_arr, -lr * clip_coef * dx0)
            self.P[:T] -= lr * clip_coef * dx0

        self.step += 1
        self.total_tokens_trained += T
        if self.step == 1:
            self.initial_loss = round(max(last_loss, math.log(self.max_vocab) * 0.8), 4)
        self.current_loss = round(last_loss, 4)
        self.best_loss = round(min(self.best_loss, last_loss), 4)
        self.updated_at = _now_iso()
        return last_loss

    def train_turn(
        self,
        prompt: str,
        reply: str,
        *,
        cluster: str = "general_dialogue",
        language: str = "hinglish",
        lr: float = 0.025,
    ) -> dict[str, Any]:
        """Learn BPE merges and train transformer weights on a (prompt, reply) SFT turn."""
        self.tokenizer.learn_merges([prompt, reply], max_new_merges=4, max_total_merges=self.max_vocab - BASE_VOCAB_SIZE)
        seq = self.tokenizer.encode_chat_turn(prompt, reply, max_len=self.ctx_len)
        loss = self.train_on_sequence(seq, lr=lr, epochs=2)
        self.clusters_trained[cluster] = int(self.clusters_trained.get(cluster, 0)) + 1
        self.languages_trained[language] = int(self.languages_trained.get(language, 0)) + 1
        self.loss_history.append(
            {
                "step": self.step,
                "loss": round(loss, 4),
                "cluster": cluster,
                "language": language,
                "progress_pct": self.progress_pct(),
            }
        )
        self.loss_history = self.loss_history[-100:]
        return {
            "step": self.step,
            "loss": round(loss, 4),
            "perplexity": round(math.exp(min(12.0, loss)), 2),
            "vocab_size": self.tokenizer.vocab_size,
            "progress_pct": self.progress_pct(),
        }

    def generate(self, prompt: str, *, max_new_tokens: int = 36, temperature: float = 0.7) -> str:
        """Autoregressively sample a reply from the trained transformer weights."""
        p_ids = self.tokenizer.encode_text(prompt, max_len=24)
        seq = [BOS_ID, USR_ID, *p_ids, AST_ID]
        out_ids: list[int] = []

        if not HAS_NUMPY:
            cur = seq[-1]
            for _ in range(max_new_tokens):
                bucket = self.py_logits.get(str(cur), {})
                if not bucket:
                    break
                nxt = int(max(bucket.items(), key=lambda kv: kv[1])[0])
                if nxt == EOS_ID:
                    break
                out_ids.append(nxt)
                cur = nxt
            return self.tokenizer.decode_ids(out_ids).strip()

        for _ in range(max_new_tokens):
            window = np.array(seq[-(self.ctx_len - 1) :], dtype=np.int32)
            logits, _ = self._forward_np(window)
            last = logits[-1] / max(0.15, temperature)
            # Restrict to currently learned tokenizer vocab
            v_limit = min(self.max_vocab, self.tokenizer.vocab_size)
            last[v_limit:] = -1e9
            last[PAD_ID] = -1e9
            last[BOS_ID] = -1e9
            last[USR_ID] = -1e9
            last[AST_ID] = -1e9
            # Top-k sampling (k=8)
            top_k = 8
            top_idx = np.argsort(last)[-top_k:]
            sub = last[top_idx]
            sub = sub - sub.max()
            probs = np.exp(sub)
            probs = probs / probs.sum()
            nxt = int(np.random.choice(top_idx, p=probs))
            if nxt == EOS_ID:
                break
            out_ids.append(nxt)
            seq.append(nxt)
        return self.tokenizer.decode_ids(out_ids).strip()

    def progress_summary(self) -> dict[str, Any]:
        return {
            "schema": "methyl-transformer-llm-v1",
            "backend": "numpy" if HAS_NUMPY else "pure_python",
            "step": self.step,
            "target_steps": self.target_steps,
            "progress_pct": self.progress_pct(),
            "total_tokens_trained": self.total_tokens_trained,
            "vocab_size": self.tokenizer.vocab_size,
            "max_vocab": self.max_vocab,
            "architecture": {
                "d_model": self.d_model,
                "n_heads": self.n_heads,
                "d_ff": self.d_ff,
                "ctx_len": self.ctx_len,
            },
            "initial_loss": round(self.initial_loss, 4),
            "current_loss": round(self.current_loss, 4),
            "best_loss": round(self.best_loss, 4),
            "perplexity": round(math.exp(min(12.0, self.current_loss)), 2),
            "clusters_trained": self.clusters_trained,
            "languages_trained": self.languages_trained,
            "loss_history": self.loss_history[-25:],
            "updated_at": self.updated_at,
        }

    def save_checkpoint(self, checkpoint_dir: Path) -> Path:
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        meta_path = checkpoint_dir / "llm_training_progress.json"
        meta = self.progress_summary()
        meta["tokenizer"] = self.tokenizer.to_dict()
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        weights_path = checkpoint_dir / "llm_weights.npz"
        if HAS_NUMPY:
            np.savez_compressed(
                weights_path,
                E=self.E,
                P=self.P,
                Wq=self.Wq,
                Wk=self.Wk,
                Wv=self.Wv,
                Wo=self.Wo,
                W1=self.W1,
                b1=self.b1,
                W2=self.W2,
                b2=self.b2,
                W_out=self.W_out,
                b_out=self.b_out,
            )
        else:
            (checkpoint_dir / "llm_weights_py.json").write_text(
                json.dumps(self.py_logits, ensure_ascii=False), encoding="utf-8"
            )
        return meta_path

    @classmethod
    def load_checkpoint(cls, checkpoint_dir: Path) -> "MethylTransformerLLM":
        meta_path = checkpoint_dir / "llm_training_progress.json"
        if not meta_path.is_file():
            return cls()
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            tok_data = meta.get("tokenizer") or {}
            tok = MethylBPETokenizer(merges=tok_data.get("merges") or [])
            arch = meta.get("architecture") or {}
            llm = cls(
                max_vocab=int(meta.get("max_vocab", 521)),
                d_model=int(arch.get("d_model", 48)),
                n_heads=int(arch.get("n_heads", 4)),
                d_ff=int(arch.get("d_ff", 96)),
                ctx_len=int(arch.get("ctx_len", 72)),
                tokenizer=tok,
            )
            llm.step = int(meta.get("step", 0))
            llm.target_steps = int(meta.get("target_steps", 2000))
            llm.total_tokens_trained = int(meta.get("total_tokens_trained", 0))
            llm.initial_loss = float(meta.get("initial_loss", llm.initial_loss))
            llm.current_loss = float(meta.get("current_loss", llm.current_loss))
            llm.best_loss = float(meta.get("best_loss", llm.best_loss))
            llm.clusters_trained = dict(meta.get("clusters_trained") or {})
            llm.languages_trained = dict(meta.get("languages_trained") or {})
            llm.loss_history = list(meta.get("loss_history") or [])
            llm.updated_at = str(meta.get("updated_at") or _now_iso())

            weights_path = checkpoint_dir / "llm_weights.npz"
            if HAS_NUMPY and weights_path.is_file():
                npz = np.load(weights_path)
                for attr in ("E", "P", "Wq", "Wk", "Wv", "Wo", "W1", "b1", "W2", "b2", "W_out", "b_out"):
                    if attr in npz:
                        setattr(llm, attr, npz[attr].astype(np.float32))
            elif not HAS_NUMPY:
                py_path = checkpoint_dir / "llm_weights_py.json"
                if py_path.is_file():
                    llm.py_logits = json.loads(py_path.read_text(encoding="utf-8"))
            return llm
        except Exception:
            return cls()
