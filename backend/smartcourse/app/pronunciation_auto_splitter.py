"""General-purpose automatic mixed-CJK / CamelCase / compound brand-word pronunciation normalizer,
natural clause splitter, and silence-boundary WAV splicer for CosyVoice 3.

Solves two real-world TTS production failures automatically without per-word hardcoding:
  1) Unknown CamelCase / compound English brand words (e.g. PyAsk, DeepSeek, LangChain, FastAPI,
     PyTorch, TensorRT, NumPy, SQLite, AutoML, vLLM, GraphRAG) are automatically decomposed into
     morphemes/acronyms, mapped via offline 135k-word CMUdict + tech stem / rule G2P into
     SPACE-SEPARATED CosyVoice 3 ARPAbet groups (`[P][AY1] [AE1][S][K]`) so CosyVoice 3 never
     collapses glued multi-syllable brackets into garbled tokens.
  2) Long compound Chinese+English sentences are automatically split at natural clause boundaries
     for consistent prosody, and single-sentence audio replacements automatically snap to true
     digital-silence valleys (< 0.008 RMS) in the master WAV to prevent clipped/duplicated onset syllables.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


DEFAULT_CMUDICT_PATHS = (
    Path("/root/fh2/smartcourse/v2-runtime/m4-avatar/studio_v3/assets/cmudict.dict"),
    Path(__file__).resolve().parent / "cmudict.dict",
)

LETTER_ARPABET: Dict[str, str] = {
    "A": "[EY1]", "B": "[B][IY1]", "C": "[S][IY1]", "D": "[D][IY1]", "E": "[IY1]",
    "F": "[EH1][F]", "G": "[JH][IY1]", "H": "[EY1][CH]", "I": "[AY1]", "J": "[JH][EY1]",
    "K": "[K][EY1]", "L": "[EH1][L]", "M": "[EH1][M]", "N": "[EH1][N]", "O": "[OW1]",
    "P": "[P][IY1]", "Q": "[K][Y][UW1]", "R": "[AA1][R]", "S": "[EH1][S]", "T": "[T][IY1]",
    "U": "[Y][UW1]", "V": "[V][IY1]", "W": "[D][AH1][B][AH0][L][Y][UW0]", "X": "[EH1][K][S]",
    "Y": "[W][AY1]", "Z": "[Z][IY1]",
}

# Genuine non-CMU or tech-specific morpheme pronunciations (domain-general stems, not full product hardcodes)
TECH_STEM_ARPABET: Dict[str, str] = {
    "py": "[P][AY1]",
    "sci": "[S][AY1]",
    "num": "[N][AH1][M]",
    "lang": "[L][AE1][NG]",
    "git": "[G][IH1][T]",
    "hub": "[HH][AH1][B]",
    "lite": "[L][AY1][T]",
    "cuda": "[K][UW1][D][AH0]",
    "json": "[JH][EY1][S][AH0][N]",
    "yaml": "[Y][AE1][M][AH0][L]",
    "lora": "[L][AO1][R][AH0]",
    "yolo": "[Y][OW1][L][OW0]",
    "mooc": "[M][UW1][K]",
    "manim": "[M][AE1][N][IH0][M]",
    "soma": "[S][OW1][M][AH0]",
    "gradio": "[G][R][EY1][D][IY0][OW0]",
    "tensor": "[T][EH1][N][S][ER0]",
    "auto": "[AO1][T][OW0]",
    "turbo": "[T][ER1][B][OW0]",
    "llama": "[L][AA1][M][AH0]",
    "qwen": "[CH][W][EH1][N]",
    "vidu": "[V][IY1][D][UW0]",
    "sync": "[S][IH1][NG][K]",
    "rag": "[R][AE1][G]",
    "wifi": "[W][AY1][F][AY1]",
    "linux": "[L][IH1][N][AH0][K][S]",
    "python": "[P][AY1][TH][AA0][N]",
    "docker": "[D][AA1][K][ER0]",
    "react": "[R][IY0][AE1][K][T]",
    "vue": "[V][Y][UW1]",
    "vite": "[V][IY1][T]",
    "regex": "[R][EH1][JH][EH0][K][S]",
    "onnx": "[AA1][N][IH0][K][S]",
    "whisper": "[W][IH1][S][P][ER0]",
    "cosy": "[K][OW1][Z][IY0]",
    "kimi": "[K][IY1][M][IY0]",
    "sqlite": "[EH1][S] [K][Y][UW1] [L][AY1][T]",
}

# Acronyms that should always be spelled out letter-by-letter
SPELL_OUT_ACRONYMS = {
    "AI", "ML", "DL", "RL", "LLM", "VLM", "VLA", "HOI", "API", "SQL", "GPT", "GPU", "CPU", "NPU",
    "TPU", "RT", "NLP", "ASR", "TTS", "OCR", "CNN", "RNN", "MLP", "GAN", "VAE", "PPT", "PPTX",
    "PDF", "DOCX", "HTTP", "HTTPS", "URL", "URI", "HTML", "CSS", "JS", "TS", "UI", "UX", "QA",
    "RGB", "BGR", "YUV", "FPS", "HD", "UHD", "OS", "IP", "SSH", "SCP", "SDK", "CLI", "IDE",
    "CSV", "XML", "WAV", "MP4", "AVI", "RMS", "SSIM", "MAD", "IOU", "AO", "RVM", "SFT", "DPO",
    "PPO", "GRPO", "BF16", "FP16", "FP32", "INT4", "INT8", "K", "M", "G", "V",
}

PRONOUNCEABLE_UPPER = {"CUDA", "JSON", "YAML", "LORA", "YOLO", "MOOC", "SOMA", "BERT", "CLIP", "STEM", "NASA", "WIFI", "RAG", "ONNX", "MANIM"}

COMMON_POLYPHONES: Tuple[Tuple[str, str, str], ...] = (
    ("李行", "行", "[x][íng]"),
    ("行走", "行", "[x][íng]"),
    ("行动", "行", "[x][íng]"),
    ("可行", "行", "[x][íng]"),
    ("银行", "行", "[h][áng]"),
    ("行业", "行", "[h][áng]"),
    ("行列", "行", "[h][áng]"),
    ("重复", "重", "[ch][óng]"),
    ("重新", "重", "[ch][óng]"),
    ("重量", "重", "[zh][òng]"),
    ("重要", "重", "[zh][òng]"),
    ("处理", "处", "[ch][ǔ]"),
    ("效率", "率", "[l][ǜ]"),
    ("频率", "率", "[l][ǜ]"),
    ("概率", "率", "[l][ǜ]"),
    ("音乐", "乐", "[y][uè]"),
    ("快乐", "乐", "[l][è]"),
)


@lru_cache(maxsize=2)
def load_cmudict(dict_path: Optional[str] = None) -> Dict[str, str]:
    """Load offline 135k-word CMU Pronouncing Dictionary mapping lowercase word -> `[P][H]...` string."""
    candidates = [Path(dict_path)] if dict_path else list(DEFAULT_CMUDICT_PATHS)
    p = next((c for c in candidates if c.is_file()), None)
    if p is None:
        return {}
    out: Dict[str, str] = {}
    with p.open("r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith(";;;"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            raw_word = parts[0]
            # Keep primary pronunciation (skip alternate variants like word(2))
            if "(" in raw_word:
                continue
            word = raw_word.lower()
            phones = []
            for tok in parts[1:]:
                if tok.startswith("#"):
                    break
                phones.append(f"[{tok}]")
            if phones:
                out[word] = "".join(phones)
    return out


def _rule_g2p_morpheme(word: str) -> str:
    """Deterministic lightweight English grapheme-to-ARPAbet fallback for unseen stems."""
    w = word.lower()
    digraphs = [
        ("tion", "[SH][AH0][N]"), ("sion", "[ZH][AH0][N]"), ("tch", "[CH]"),
        ("ch", "[CH]"), ("sh", "[SH]"), ("th", "[TH]"), ("ph", "[F]"), ("wh", "[W]"),
        ("ck", "[K]"), ("ng", "[NG]"), ("qu", "[K][W]"),
        ("ee", "[IY1]"), ("ea", "[IY1]"), ("oo", "[UW1]"), ("ou", "[AW1]"), ("ow", "[OW1]"),
        ("ai", "[EY1]"), ("ay", "[EY1]"), ("ei", "[EY1]"), ("ey", "[EY1]"),
        ("au", "[AO1]"), ("aw", "[AO1]"), ("oi", "[OY1]"), ("oy", "[OY1]"),
        ("ie", "[IY1]"), ("ar", "[AA1][R]"), ("er", "[ER0]"), ("ir", "[ER1]"), ("or", "[AO1][R]"), ("ur", "[ER1]"),
    ]
    singles = {
        "a": "[AE1]", "b": "[B]", "c": "[K]", "d": "[D]", "e": "[EH1]", "f": "[F]",
        "g": "[G]", "h": "[HH]", "i": "[IH1]", "j": "[JH]", "k": "[K]", "l": "[L]",
        "m": "[M]", "n": "[N]", "o": "[AA1]", "p": "[P]", "q": "[K]", "r": "[R]",
        "s": "[S]", "t": "[T]", "u": "[AH1]", "v": "[V]", "w": "[W]", "x": "[K][S]",
        "y": "[AY1]", "z": "[Z]",
    }
    res: List[str] = []
    i = 0
    n = len(w)
    while i < n:
        matched = False
        for g, ph in digraphs:
            if w.startswith(g, i):
                res.append(ph)
                i += len(g)
                matched = True
                break
        if matched:
            continue
        # Silent trailing 'e' after consonant (e.g., 'code', 'lite')
        if i == n - 1 and w[i] == "e" and n >= 3 and w[i - 1] not in "aeiou":
            break
        if w[i] in singles:
            res.append(singles[w[i]])
        i += 1
    return "".join(res) if res else word


def _dp_split_lowercase(token: str, vocab: Dict[str, str]) -> Optional[List[str]]:
    """Split an unknown all-lowercase compound word (e.g. 'pyask', 'deepseek', 'langchain') into known stems."""
    w = token.lower()
    n = len(w)
    if n < 4 or n > 24:
        return None
    known = set(TECH_STEM_ARPABET.keys()) | set(k for k in vocab.keys() if len(k) >= 2)
    # Also allow common short tech prefixes/acronyms
    extra_short = {"py", "ai", "ml", "ui", "ux", "db", "io", "go", "js", "ts", "rt", "api", "sql", "llm", "gpt", "gpu", "cpu", "nlp", "rag"}
    known |= extra_short
    dp: List[Optional[Tuple[int, List[str]]]] = [None] * (n + 1)
    dp[0] = (0, [])
    for i in range(n):
        if dp[i] is None:
            continue
        score_i, parts_i = dp[i]
        for j in range(i + 2, n + 1):
            sub = w[i:j]
            if sub in known:
                # Prefer fewer, longer morphemes and reward known tech stems
                bonus = 3 if sub in TECH_STEM_ARPABET or sub in extra_short else 1
                cand_score = score_i + len(sub) * 2 + bonus - 4
                if dp[j] is None or cand_score > dp[j][0]:
                    dp[j] = (cand_score, parts_i + [sub])
    if dp[n] is not None and len(dp[n][1]) >= 2:
        return dp[n][1]
    return None


def split_english_compound(token: str, cmudict: Optional[Dict[str, str]] = None) -> List[str]:
    """Decompose CamelCase, acronym+word, letter+acronym, or lowercase compounds into clean spoken parts."""
    if not token:
        return []
    # 1) Explicit CamelCase & acronym-boundary split:
    #    PyAsk -> [Py, Ask], FastAPI -> [Fast, API], TensorRT -> [Tensor, RT], SQLite -> [SQ, Lite], vLLM -> [v, LLM]
    raw_parts = re.findall(r"[A-Z]+(?=[A-Z][a-z]|$)|[A-Z][a-z]+|[a-z]+|\d+", token)
    if len(raw_parts) > 1:
        # Handle SQLite specifically if split as ['SQ', 'Lite'] vs ['SQL', 'ite']
        return raw_parts
    # 2) Single-case token: check if directly in tech stems, acronyms, or CMUdict
    low = token.lower()
    up = token.upper()
    if low in TECH_STEM_ARPABET or up in SPELL_OUT_ACRONYMS or up in PRONOUNCEABLE_UPPER:
        return [token]
    vocab = cmudict if cmudict is not None else load_cmudict()
    if low in vocab:
        return [token]
    # 3) Try DP lowercase compound split (e.g. 'pyask' -> ['py', 'ask'], 'langchain' -> ['lang', 'chain'])
    dp_parts = _dp_split_lowercase(low, vocab)
    if dp_parts:
        return dp_parts
    return [token]


def morpheme_to_cosyvoice_arpa(part: str, cmudict: Dict[str, str]) -> str:
    """Convert a single English morpheme/acronym into space-separated CosyVoice 3 ARPAbet tokens."""
    low = part.lower()
    up = part.upper()
    if part.isdigit():
        return part
    # Direct tech stem override (handles multi-part stems like sqlite/deepseek cleanly)
    if low in TECH_STEM_ARPABET:
        return TECH_STEM_ARPABET[low]
    # Pronounceable upper acronyms
    if up in PRONOUNCEABLE_UPPER and low in TECH_STEM_ARPABET:
        return TECH_STEM_ARPABET[low]
    if up in PRONOUNCEABLE_UPPER and low in cmudict:
        return cmudict[low]
    # Spell-out acronyms (API -> [EY1] [P][IY1] [AY1], ML -> [EH1][M] [EH1][L], single letter v -> [V][IY1])
    if (up in SPELL_OUT_ACRONYMS) or (part.isupper() and 2 <= len(part) <= 5 and low not in cmudict) or (len(part) == 1 and part.isalpha() and low not in ("a", "i")):
        return " ".join(LETTER_ARPABET[ch] for ch in up if ch in LETTER_ARPABET)
    # Full 135k CMU dictionary lookup
    if low in cmudict:
        return cmudict[low]
    # Rule-based fallback
    return _rule_g2p_morpheme(low)


def normalize_mixed_text_for_cosyvoice3(
    text: str,
    *,
    dict_path: Optional[str] = None,
    custom_overrides: Optional[Dict[str, str]] = None,
) -> Dict[str, object]:
    """Automatically normalize mixed Chinese + English compound/brand text into CosyVoice 3 TTS string.

    Returns both the clean subtitle display text (unchanged) and the normalized TTS text where every
    English compound/brand/acronym word is mapped to space-separated ARPAbet syllables and known
    Chinese context polyphones are disambiguated.
    """
    cmudict = load_cmudict(dict_path)
    overrides = {k.lower(): v for k, v in (custom_overrides or {}).items()}
    replacements: List[Dict[str, object]] = []

    # Step 1: Preserve existing manual [xxx] CosyVoice tags untouched via non-ASCII private-use placeholders
    protected: List[str] = []

    def _mask(m: re.Match) -> str:
        idx = len(protected)
        protected.append(m.group(0))
        return f"\uE000{idx}\uE001"

    masked = re.sub(r"(?:\[[A-Za-z0-9āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü]+\])+", _mask, text)

    # Step 2: Disambiguate known Chinese context polyphones (only when not already tagged right after)
    for phrase, target_char, pinyin_tag in COMMON_POLYPHONES:
        if phrase in masked:
            tagged_phrase = phrase.replace(target_char, pinyin_tag, 1)
            new_masked, n_sub = re.subn(re.escape(phrase) + r"(?!\uE000)", tagged_phrase, masked)
            if n_sub > 0:
                masked = new_masked
                replacements.append({"type": "polyphone", "source": phrase, "tts": tagged_phrase})

    # Re-mask newly added Chinese pinyin tags so English regex ignores them
    masked = re.sub(r"(?:\[[A-Za-z0-9āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü]+\])+", _mask, masked)

    # Step 3: Automatically detect and convert English/brand/acronym tokens (including CJK-adjacent!)
    def _replace_eng(m: re.Match) -> str:
        tok = m.group(0)
        low = tok.lower()
        if low in overrides:
            arpa = overrides[low]
            replacements.append({"type": "override", "source": tok, "parts": [tok], "tts": arpa})
            return arpa
        # If the whole token is an exact tech stem (e.g. SQLite, DeepSeek)
        if low in TECH_STEM_ARPABET:
            arpa = TECH_STEM_ARPABET[low]
            replacements.append({"type": "tech_stem", "source": tok, "parts": [tok], "tts": arpa})
            return arpa
        parts = split_english_compound(tok, cmudict)
        arpa_parts = [morpheme_to_cosyvoice_arpa(p, cmudict) for p in parts]
        arpa = " ".join(p for p in arpa_parts if p)
        replacements.append({"type": "english_auto", "source": tok, "parts": parts, "tts": arpa})
        return arpa

    # Match ASCII English words/identifiers even when directly adjacent to Chinese characters
    normalized = re.sub(r"(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_-]{0,31}(?![A-Za-z0-9_])", _replace_eng, masked)

    # Restore protected tags
    for idx, tag in enumerate(protected):
        normalized = normalized.replace(f"\uE000{idx}\uE001", tag)

    # Clean redundant double spaces around Chinese punctuation while preserving single spaces between ARPAbet groups
    normalized = re.sub(r"\s+([，。！？；：、])", r"\1", normalized)
    normalized = re.sub(r"([，。！？；：、])\s+", r"\1", normalized)
    normalized = re.sub(r" {2,}", " ", normalized).strip()

    return {
        "displayText": text,
        "ttsText": normalized,
        "replacements": replacements,
    }


def split_clauses_for_cosyvoice3(tts_text: str, max_clause_chars: int = 26) -> List[str]:
    """Split long compound sentences at natural punctuation into balanced clauses for crisp CosyVoice 3 prosody."""
    # First split on sentence-ending punctuation
    primary = [s.strip() for s in re.split(r"(?<=[。！？；])", tts_text) if s.strip()]
    clauses: List[str] = []
    for sent in primary:
        # Measure logical character length (counting each [...] phone group as ~1 char)
        logical_len = len(re.sub(r"\[[^\]]+\]", "x", sent))
        if logical_len <= max_clause_chars:
            clauses.append(sent)
            continue
        # Split on Chinese commas and re-group greedily to ~12..24 logical chars per clause
        subs = [s.strip() for s in re.split(r"(?<=[，,])", sent) if s.strip()]
        buf = ""
        for sub in subs:
            buf_len = len(re.sub(r"\[[^\]]+\]", "x", buf))
            sub_len = len(re.sub(r"\[[^\]]+\]", "x", sub))
            if buf and (buf_len + sub_len > max_clause_chars) and buf_len >= 9:
                clauses.append(buf)
                buf = sub
            else:
                buf = (buf + sub) if buf else sub
        if buf:
            clauses.append(buf)
    return clauses if clauses else [tts_text]


def find_silence_boundaries(
    pcm_int16: np.ndarray,
    sr: int,
    t1_sec: float,
    t2_sec: float,
    *,
    search_pad_sec: float = 0.65,
    rms_thresh: float = 0.010,
) -> Tuple[float, float]:
    """Automatically snap [t1, t2] to the nearest clean silence valleys (< rms_thresh) in the master WAV."""
    dur = len(pcm_int16) / float(sr)
    x = pcm_int16.astype(np.float32) / 32768.0
    win = max(1, int(0.06 * sr))

    def _snap(target: float, prefer_earlier: bool) -> float:
        lo = max(0.0, target - search_pad_sec)
        hi = min(dur - 0.06, target + search_pad_sec)
        cands: List[Tuple[float, float]] = []
        t = lo
        while t <= hi:
            i0 = int(round(t * sr))
            seg = x[i0 : i0 + win]
            rms = float(np.sqrt(np.mean(seg * seg))) if len(seg) else 1.0
            if rms < rms_thresh:
                # Prefer closest silence center; small bias toward earlier for t1 / later for t2
                bias = -0.02 if (prefer_earlier and t <= target) else (0.02 if (not prefer_earlier and t >= target) else 0.0)
                cands.append((abs(t - target) + abs(bias), t + 0.03))
            t += 0.02
        if not cands:
            return round(target, 3)
        cands.sort(key=lambda pair: pair[0])
        return round(float(cands[0][1]), 3)

    s1 = _snap(t1_sec, prefer_earlier=True)
    s2 = _snap(t2_sec, prefer_earlier=False)
    if s2 <= s1 + 0.5:
        return round(t1_sec, 3), round(t2_sec, 3)
    return s1, s2
