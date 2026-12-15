"""
واج‌گذاری آگاه از بافت برای فارسی — پروژهٔ زال

مشکل اصلی مدل‌های سبک متن به گفتار فارسی (مثل Piper) این است که eSpeak
واژه‌ها را بدون بافت جمله می‌خواند:

* **کسرهٔ اضافه** نوشته نمی‌شود («کتابِ مردِ بزرگ» به شکل «کتاب مرد بزرگ»
  نوشته می‌شود) و eSpeak آن را نمی‌خواند.
* **هم‌نگاشت‌ها** («کرم»: کَرَم/کِرم/کِرِم/کُرُم، «مرد»: مَرد/مُرد) همیشه به یک
  شکل خوانده می‌شوند.

این ماژول دو لایهٔ سبک روی eSpeak اضافه می‌کند:

1. تشخیص کسرهٔ اضافه با یک مدل ALBERT کوچکِ کوانتیزه (ONNX، حدود ۴۰ مگابایت،
   بدون نیاز به PyTorch).
2. انتخاب تلفظ هم‌نگاشت‌ها با هم‌رخدادی واژه‌های بافت، بر پایهٔ دادگان
   HomoRich (مجوز CC0).

ایده از مقالهٔ Fetrat و همکاران (2025, arXiv:2512.08006) گرفته شده؛ کد این
فایل مستقل نوشته شده است. هر دو لایه اختیاری‌اند: اگر فایل مدلشان نباشد،
واج‌گذاری عادی eSpeak انجام می‌شود.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import Optional

logger = logging.getLogger("zaal.g2p")

#: واژه‌نامهٔ هم‌نگاشت‌ها همراه خود زال است (ساخته‌شده از دادگان HomoRich، مجوز CC0)
DEFAULT_HOMOGRAPHS = Path(__file__).with_name("data") / "homographs.json.gz"

_WORD_RE = re.compile(r"[آ-ی‌]+")
_PUNCT = set("،؛:.!؟?«»\"'()[]-—…,")
# واژه‌های دستوری کوتاه که eSpeak بسته به بافت گاهی غلط می‌خواند («به» → bah)
_FIXED = {"به": "be", "که": "ke", "نه": "nˈa", "را": "rɑ", "چه": "tʃe", "هم": "hˈam"}

_STOP = set(
    "و در به از که این را با است برای آن یک تا می بر هم شد شده نیز ها های ای کرد "
    "کند اما یا بود باید خود دیگر پس اگر وی ما من تو او آنها ایشان همه هر چه چون".split()
)


def _stem(w: str) -> str:
    for s in ("هایی", "های", "ها", "ترین", "تر", "ان", "ی"):
        if len(w) > len(s) + 2 and w.endswith(s):
            return w[: -len(s)]
    return w


class EzafeTagger:
    """مدل تشخیص کسرهٔ اضافه (ALBERT کوانتیزه، ONNX)."""

    def __init__(self, model_dir: str | Path, threshold: float = 0.7):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_dir = Path(model_dir)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self._np = np
        self._sess = ort.InferenceSession(
            str(model_dir / "model_quantized.onnx"), opts, providers=["CPUExecutionProvider"]
        )
        self._tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tok.no_padding()
        self._tok.enable_truncation(256)
        self._inputs = {i.name for i in self._sess.get_inputs()}
        self.threshold = threshold

    def tag(self, words: list[str]) -> list[bool]:
        if not words:
            return []
        np = self._np
        enc = self._tok.encode(words, is_pretokenized=True)
        ids = np.array([enc.ids], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids)}
        if "token_type_ids" in self._inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        logits = self._sess.run(None, feed)[0][0]
        probs = np.exp(logits - logits.max(-1, keepdims=True))
        probs = probs / probs.sum(-1, keepdims=True)
        out = [False] * len(words)
        seen = set()
        for i, w in enumerate(enc.word_ids):
            if w is None or w in seen:
                continue
            seen.add(w)
            out[w] = bool(probs[i][1] >= self.threshold)
        return out


class HomographResolver:
    """انتخاب تلفظ درست هم‌نگاشت‌ها بر اساس واژه‌های هم‌جوار."""

    def __init__(self, path: str | Path = DEFAULT_HOMOGRAPHS):
        path = Path(path)
        if path.suffix == ".gz":
            import gzip

            with gzip.open(path, "rt", encoding="utf-8") as f:
                self._lex: dict = json.load(f)
        else:
            with open(path, encoding="utf-8") as f:
                self._lex = json.load(f)

    def __contains__(self, word: str) -> bool:
        return word in self._lex

    def resolve(self, word: str, context: list[str]) -> Optional[str]:
        entry = self._lex.get(word)
        if not entry:
            return None
        ctx = {_stem(w) for w in context if w != word and w not in _STOP and len(w) > 1}
        best, best_score = entry["default"], 0.0
        for ipa, opt in entry["opts"].items():
            c = opt["ctx"]
            score = sum(c.get(w, 0) for w in ctx) / max(opt["n"], 1)
            if score > best_score:
                best, best_score = ipa, score
        return best


class PersianG2P:
    """
    متن نرمال‌شده → دنبالهٔ واج‌ها برای Piper.

    >>> g2p = PersianG2P(espeak_phonemizer, ezafe_dir="models/g2p/ezafe",
    ...                  homographs="models/g2p/homographs.json")
    >>> g2p.phonemize("کتاب مرد بزرگ")
    """

    def __init__(self, espeak, voice: str = "fa", ezafe_dir=None, homographs=DEFAULT_HOMOGRAPHS,
                 keep_stress: bool = True):
        self._espeak = espeak
        self._voice = voice
        self.keep_stress = keep_stress
        self.ezafe: Optional[EzafeTagger] = None
        self.homographs: Optional[HomographResolver] = None
        self._cache: dict[str, str] = {}
        self._lock = threading.Lock()
        if ezafe_dir and Path(ezafe_dir, "model_quantized.onnx").is_file():
            try:
                self.ezafe = EzafeTagger(ezafe_dir)
            except Exception:  # noqa: BLE001
                logger.exception("Ezafe model could not be loaded; continuing without it")
        if homographs and Path(homographs).is_file():
            self.homographs = HomographResolver(homographs)

    # ---------------------------------------------------------- واژه
    def _word(self, word: str) -> str:
        if word in self._cache:
            return self._cache[word]
        sents = self._espeak.phonemize(self._voice, word)
        ph = "".join("".join(s) for s in sents).strip()
        ph = re.sub(r"[0-9]", "", ph)   # eSpeak گاهی رقم‌های نشانه‌گذاری داخلی تولید می‌کند
        if len(self._cache) < 50000:
            self._cache[word] = ph
        return ph

    @staticmethod
    def _add_ezafe(ph: str, word: str) -> str:
        if not ph:
            return ph
        bare = re.sub("[ˈˌː]", "", ph)
        # «روی، برای، دانشجوی»: یای میانجی نوشته شده و eSpeak خودش «-ye» را می‌خواند
        if word.endswith("ی") and bare.endswith("je"):
            return ph
        if bare.endswith("j"):
            return ph + "e"
        if bare.endswith(("ɑ", "u", "o", "e", "i")):
            return ph + "je"          # «خانه‌ی»، «صدای»، «دانشجوی»
        return ph + "e"

    def _sentence_words(self, words: list[str]) -> list[str]:
        """
        واج‌گذاری کل جمله با eSpeak (تا تکیه و واژه‌های کوتاهی مثل «به» و «که»
        در بافت درست خوانده شوند) و تطبیق خروجی با واژه‌ها. اگر تعداد واژه‌ها
        نخواند (مثلاً به‌خاطر نویسه‌های خاص)، واژه‌به‌واژه انجام می‌شود.
        """
        clean = [w for w in words if w]
        if not clean:
            return [""] * len(words)
        sents = self._espeak.phonemize(self._voice, " ".join(clean))
        flat = " ".join("".join(s).strip() for s in sents)
        flat = re.sub(r"[0-9]", "", flat)
        parts = flat.split()
        if len(parts) != len(clean):
            return [self._word(w) if w else "" for w in words]
        it = iter(parts)
        return [next(it) if w else "" for w in words]

    # ---------------------------------------------------------- جمله
    def phonemize(self, sentence: str) -> list[str]:
        """یک جمله → فهرست نویسه‌های واج (ورودی phonemes_to_ids در Piper)."""
        tokens = sentence.split()
        if not tokens:
            return []
        words = [t.strip("".join(_PUNCT)) for t in tokens]
        with self._lock:
            ez = self.ezafe.tag(tokens) if self.ezafe else [False] * len(tokens)
            base = self._sentence_words(words)
            parts: list[str] = []
            for i, (tok, w) in enumerate(zip(tokens, words)):
                if not w:
                    parts.append(self._punct(tok))
                    continue
                ph = _FIXED.get(w)
                if not ph and self.homographs and w in self.homographs:
                    ph = self.homographs.resolve(w, words)
                if not ph:
                    ph = base[i]
                trailing = tok[len(tok.rstrip("".join(_PUNCT))):]
                is_last = i == len(tokens) - 1
                if ez[i] and not trailing and not is_last:
                    ph = self._add_ezafe(ph, w)
                parts.append(ph + self._punct(trailing))
        text = " ".join(p for p in parts if p)
        if not self.keep_stress:
            text = re.sub("[ˈˌ]", "", text)
        return list(text)

    @staticmethod
    def _punct(s: str) -> str:
        m = {"،": ",", "؛": ";", "؟": "?", "!": "!", ".": ".", ":": ":", "…": "."}
        return "".join(m.get(c, "") for c in s)
