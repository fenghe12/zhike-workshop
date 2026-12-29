"""Identify clear target-language mismatches in sufficiently long translated text."""
from __future__ import annotations

import re
try:
    from langdetect import DetectorFactory, LangDetectException, detect_langs
    DetectorFactory.seed = 0
    _HAS_LANGDETECT = True
except ImportError:  # pragma: no cover - deterministic fallback when langdetect wheel is absent
    _HAS_LANGDETECT = False

    class LangDetectException(Exception):  # type: ignore[no-redef]
        pass

    class _LangProb:
        def __init__(self, lang: str, prob: float):
            self.lang = lang
            self.prob = prob

    _STOPWORDS = {
        'en': {'the', 'and', 'for', 'that', 'this', 'with', 'from', 'are', 'is', 'of', 'to', 'in', 'about', 'can', 'will'},
        'de': {'der', 'die', 'das', 'und', 'ist', 'ein', 'eine', 'nicht', 'mit', 'für', 'von', 'zu', 'den', 'im', 'auf'},
        'fr': {'le', 'la', 'les', 'des', 'et', 'est', 'une', 'pour', 'dans', 'que', 'avec', 'sur', 'pas', 'nous', 'vous'},
        'es': {'el', 'la', 'los', 'las', 'de', 'que', 'en', 'un', 'una', 'por', 'para', 'con', 'es', 'del', 'como'},
    }

    def detect_langs(text: str):  # type: ignore[no-redef]
        han = len(re.findall(r'[\u4e00-\u9fff]', text))
        kana = len(re.findall(r'[\u3040-\u30ff]', text))
        hangul = len(re.findall(r'[\uac00-\ud7af]', text))
        cyrillic = len(re.findall(r'[\u0400-\u04ff]', text))
        latin = len(re.findall(r'[A-Za-zÀ-ÿ]', text))
        total = max(1, han + kana + hangul + cyrillic + latin)
        if kana >= 2:
            return [_LangProb('ja', 0.99)]
        if hangul / total >= 0.25:
            return [_LangProb('ko', 0.99)]
        if cyrillic / total >= 0.35:
            return [_LangProb('ru', 0.99)]
        if han / total >= 0.35:
            return [_LangProb('zh-cn', 0.99)]
        words = re.findall(r"[a-zà-ÿ']+", text.lower())
        scores = {lang: sum(1 for w in words if w in sw) for lang, sw in _STOPWORDS.items()}
        if re.search(r'[äöüß]', text.lower()):
            scores['de'] += 3
        if re.search(r'[éèêçàùœ]', text.lower()):
            scores['fr'] += 3
        if re.search(r'[ñ¿¡áíóú]', text.lower()):
            scores['es'] += 3
        best_lang, best_score = max(scores.items(), key=lambda kv: kv[1])
        total_score = sum(scores.values())
        if best_score == 0:
            return [_LangProb('en', 0.60)]
        prob = min(0.99, 0.65 + 0.34 * (best_score / max(1, total_score)))
        return [_LangProb(best_lang, prob)]
TARGETS = {
    'simplified chinese': {'zh-cn', 'zh-tw'}, 'chinese': {'zh-cn', 'zh-tw'},
    'english': {'en'}, 'japanese': {'ja'}, 'korean': {'ko'},
    'german': {'de'}, 'french': {'fr'}, 'russian': {'ru'}, 'spanish': {'es'},
}


def check_target_language(text: str, target: str) -> dict:
    allowed = TARGETS.get(target.strip().lower())
    text = re.sub(r'https?://\S+', ' ', text or '')
    letters = sum(char.isalpha() for char in text)
    kana=len(re.findall(r'[\u3040-\u30ff]',text))
    han=len(re.findall(r'[\u4e00-\u9fff]',text))
    simplified=set('这们说为发该简环从进过对关气态结') & set(text)
    if allowed=={'ja'} and kana==0 and han>=20 and len(simplified)>=2:
        return {'status':'mismatch','detected':'zh-cn','confidence':None,
                'reason':'Simplified Chinese prose without Japanese kana'}
    if allowed == {'ja'} and kana >= 2:
        return {'status': 'match', 'detected': 'ja', 'confidence': None}
    if allowed == {'ko'} and len(re.findall(r'[\uac00-\ud7af]', text)) >= 2:
        return {'status': 'match', 'detected': 'ko', 'confidence': None}
    if not allowed or letters < 40:
        return {'status': 'insufficient_text', 'detected': None, 'confidence': None}
    try:
        candidates = detect_langs(text)
    except LangDetectException:
        return {'status': 'uncertain', 'detected': None, 'confidence': None}
    best = candidates[0]
    if best.prob < 0.85:
        return {'status': 'uncertain', 'detected': best.lang, 'confidence': round(best.prob, 3)}
    return {'status': 'match' if best.lang in allowed else 'mismatch',
            'detected': best.lang, 'confidence': round(best.prob, 3)}
