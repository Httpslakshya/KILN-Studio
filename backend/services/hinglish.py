"""Convert Devanagari Hindi speech/text into natural Romanized Hinglish (zero Devanagari output)."""
from __future__ import annotations

import json
import re

from backend.utils.logging_config import logger

HAS_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_DEV_TOKEN_RE = re.compile(r"[\u0900-\u097F]+")

# High-frequency everyday Hinglish spellings so offline fallback reads naturally.
_COMMON_HINGLISH = {
    "मैं": "main", "मेरा": "mera", "मेरी": "meri", "मेरे": "mere", "हम": "hum",
    "हमारा": "hamara", "हमारी": "hamari", "हमारे": "hamare", "हमें": "humein",
    "आप": "aap", "आपका": "aapka", "आपकी": "aapki", "आपके": "aapke", "आपको": "aapko",
    "तुम": "tum", "तुम्हारा": "tumhara", "तू": "tu", "तेरा": "tera",
    "यह": "ye", "ये": "ye", "वह": "wo", "वो": "wo", "इस": "is", "उस": "us",
    "इसे": "ise", "उसे": "use", "इसमें": "isme", "उसमें": "usme",
    "इसके": "iske", "उसके": "uske", "इसका": "iska", "उसका": "uska",
    "है": "hai", "हैं": "hain", "हूँ": "hoon", "हूं": "hoon", "था": "tha", "थी": "thi", "थे": "the",
    "हो": "ho", "होता": "hota", "होती": "hoti", "होते": "hote", "होगा": "hoga", "होगी": "hogi", "होंगे": "honge",
    "नहीं": "nahi", "ना": "na", "मत": "mat", "हाँ": "haan", "हां": "haan",
    "और": "aur", "या": "ya", "पर": "par", "लेकिन": "lekin", "मगर": "magar", "तो": "toh",
    "भी": "bhi", "ही": "hi", "ही": "hi", "तक": "tak", "से": "se", "में": "mein", "पे": "pe",
    "को": "ko", "का": "ka", "की": "ki", "के": "ke", "लिए": "liye", "साथ": "saath",
    "बिना": "bina", "बाद": "baad", "पहले": "pehle", "ऊपर": "upar", "नीचे": "neeche",
    "अंदर": "andar", "बाहर": "bahar", "सामने": "saamne", "पास": "paas",
    "क्या": "kya", "क्यों": "kyun", "क्योंकि": "kyunki", "कैसे": "kaise", "कैसा": "kaisa", "कैसी": "kaisi",
    "कब": "kab", "कहाँ": "kahan", "कहां": "kahan", "कौन": "kaun", "किस": "kis", "किसी": "kisi",
    "कुछ": "kuch", "सब": "sab", "सभी": "sabhi", "बहुत": "bahut", "ज्यादा": "zyada", "ज़्यादा": "zyada",
    "कम": "kam", "थोड़ा": "thoda", "काफी": "kafi", "काफ़ी": "kafi", "सिर्फ": "sirf", "सिर्फ़": "sirf",
    "बस": "bas", "एकदम": "ekdam", "बिल्कुल": "bilkul", "शायद": "shayad", "ज़रूर": "zaroor", "जरूर": "zaroor",
    "जरूरी": "zaroori", "ज़रूरी": "zaroori", "अच्छा": "achha", "अच्छी": "achhi", "अच्छे": "achhe",
    "बुरा": "bura", "सही": "sahi", "गलत": "galat", "ग़लत": "galat", "गलती": "galti",
    "बड़ा": "bada", "बड़ी": "badi", "बड़े": "bade", "छोटा": "chhota", "नया": "naya", "नई": "nayi", "नए": "naye",
    "कर": "kar", "करो": "karo", "करना": "karna", "करनी": "karni", "करने": "karne",
    "करता": "karta", "करती": "karti", "करते": "karte", "किया": "kiya", "किए": "kiye", "करेंगे": "karenge",
    "सकता": "sakta", "सकती": "sakti", "सकते": "sakte", "चाहिए": "chahiye", "चाहते": "chahte",
    "रहा": "raha", "रही": "rahi", "रहे": "rahe", "गया": "gaya", "गई": "gayi", "गए": "gaye",
    "आया": "aaya", "आए": "aaye", "आने": "aane", "आता": "aata", "जाता": "jaata", "जाना": "jaana",
    "देखो": "dekho", "देखना": "dekhna", "देखा": "dekha", "सुनो": "suno", "सोचो": "socho",
    "बताओ": "batao", "बताया": "bataya", "समझो": "samjho", "समझना": "samajhna", "समझ": "samajh",
    "बोलो": "bolo", "बोलते": "bolte", "कहा": "kaha", "कहते": "kehte", "लगता": "lagta", "मिलता": "milta",
    "पता": "pata", "मतलब": "matlab", "असल": "asal", "असली": "asli", "सच्चाई": "sachai",
    "आज": "aaj", "कल": "kal", "अभी": "abhi", "जब": "jab", "तब": "tab", "अगर": "agar", "वरना": "warna",
    "यहाँ": "yahan", "यहां": "yahan", "वहाँ": "wahan", "वहां": "wahan",
    "भाई": "bhai", "यार": "yaar", "दोस्त": "dost", "दोस्तों": "dosto", "लोग": "log", "लोगों": "logon",
    "बात": "baat", "बातें": "baatein", "काम": "kaam", "तरीका": "tareeka", "तरीके": "tareeke",
    "चीज़": "cheez", "चीज": "cheez", "चीज़ें": "cheezein", "चीजें": "cheezein", "चीज़ों": "cheezon", "चीजों": "cheezon",
    "पैसा": "paisa", "पैसे": "paise", "जिंदगी": "zindagi", "ज़िंदगी": "zindagi", "दुनिया": "duniya",
    "इंडिया": "India", "भारत": "Bharat", "टाइम": "time", "स्किल": "skill", "स्किल्स": "skills",
    "प्रोजेक्ट": "project", "प्रोजेक्ट्स": "projects", "कोडिंग": "coding", "डेवलपमेंट": "development",
    "कंपनी": "company", "कंपनियां": "companies", "कंपनियों": "companies", "इंटरव्यू": "interview",
    "जॉब": "job", "जॉब्स": "jobs", "सैलरी": "salary", "रिज्यूमे": "resume", "वीडियो": "video",
    "रील": "reel", "रील्स": "reels", "चैनल": "channel", "इंटरनेट": "internet", "मार्केट": "market",
    "सिस्टम": "system", "मॉडल": "model", "मॉडल्स": "models", "डेटा": "data", "टूल": "tool", "टूल्स": "tools",
    "ढाई": "dhai", "लाख": "lakh", "करोड़": "crore", "हजार": "hazaar", "सौ": "sau",
}

_HINGLISH_MARKERS_RE = re.compile(
    r"\b(?:hai|hain|nahi|naheen|kya|kyun|kyunki|kyonki|kaise|matlab|lekin|agar|toh|aur|bhi|bhai|yaar|"
    r"karta|karata|karti|karte|karna|karane|pehle|pahale|zyada|jayaada|kaafi|kaaphee|sirf|sirph|"
    r"achha|bahut|cheez|cheejon|samajh|dekho|batao|hota|hoti|hote|raha|rahi|rahe|wala|wali|wale|"
    r"mein|men|hum|humen|hamen|aap|aapako|apane|indiya|taaim|skils|projeks)\b",
    re.IGNORECASE,
)

_ROBOTIC_HINGLISH_RE = re.compile(
    r"\b(?:naheen|karata|karana|karane|pahale|kaaphee|sirph|cheejon|cheej|indiya|taaim|skils|projeks|"
    r"dhaaee|kyonki|jayaada|samajhana|aapako|hamen|hamaara|hamaaree|baare|men|vo|phir|bhee|sakata|"
    r"sakate|chaahie|jaata|dekhaaen|bataaega|padega|padaega|banata|banaate|devalaapant|kamyoonikeshan)\b",
    re.IGNORECASE,
)

_INDEP_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
}
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
    "ळ": "l",
}
_NASAL_MARKS = {"ं": "n", "ँ": "n", "ः": "h"}
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _romanize_word(word: str) -> str:
    if word in _COMMON_HINGLISH:
        return _COMMON_HINGLISH[word]
    normalized = (
        word.replace("क\u093c", "क़")
        .replace("ख\u093c", "ख़")
        .replace("ग\u093c", "ग़")
        .replace("ज\u093c", "ज़")
        .replace("ड\u093c", "ड़")
        .replace("ढ\u093c", "ढ़")
        .replace("फ\u093c", "फ़")
        .translate(_DIGITS)
    )
    if normalized in _COMMON_HINGLISH:
        return _COMMON_HINGLISH[normalized]

    out: list[str] = []
    n = len(normalized)
    i = 0
    while i < n:
        ch = normalized[i]
        nxt = normalized[i + 1] if i + 1 < n else ""
        if ch in _INDEP_VOWELS:
            val = _INDEP_VOWELS[ch]
            if ch == "ई" and i == n - 1 and n > 1:
                val = "i"
            out.append(val)
            i += 1
            continue
        if ch in _CONSONANTS:
            if i + 2 < n and normalized[i + 1] == "्":
                pair = ch + normalized[i + 2]
                if pair == "क्ष":
                    base = "ksh"
                elif pair == "त्र":
                    base = "tr"
                elif pair == "ज्ञ":
                    base = "gy"
                elif pair == "श्र":
                    base = "shr"
                else:
                    base = None
                if base:
                    after = normalized[i + 3] if i + 3 < n else ""
                    out.append(base)
                    if after in _MATRAS:
                        matra = _MATRAS[after]
                        if matra == "aa" and i + 3 == n - 1:
                            matra = "a"
                        elif matra == "ee" and i + 3 == n - 1:
                            matra = "i"
                        out.append(matra)
                        i += 4
                    elif after == "्":
                        i += 4
                    elif i + 3 < n and after not in _NASAL_MARKS:
                        out.append("a")
                        i += 3
                    else:
                        i += 3
                    continue
            out.append(_CONSONANTS[ch])
            if nxt == "्":
                i += 2
                continue
            if nxt in _MATRAS:
                matra = _MATRAS[nxt]
                if matra == "aa" and i + 1 == n - 1:
                    matra = "a"
                elif matra == "ee" and (i + 1 == n - 1 or (i + 2 == n - 1 and normalized[i + 2] in _NASAL_MARKS)):
                    matra = "i"
                out.append(matra)
                i += 2
                continue
            has_more_letters = any(c in _CONSONANTS or c in _INDEP_VOWELS for c in normalized[i + 1:])
            if has_more_letters or len(normalized) == 1:
                # Drop medial schwa right before final vowel-bearing consonant (e.g. करता -> karta, पहले -> pehle)
                skip_schwa = (
                    i > 0
                    and i + 2 < n
                    and normalized[i - 1] in _CONSONANTS
                    and normalized[i + 1] in _CONSONANTS
                    and normalized[i + 2] in _MATRAS
                )
                if not skip_schwa:
                    out.append("a")
            i += 1
            continue
        if ch in _MATRAS:
            out.append(_MATRAS[ch])
        elif ch in _NASAL_MARKS:
            out.append(_NASAL_MARKS[ch])
        elif ch in {"्", "़", "।", "॥"}:
            out.append("." if ch in {"।", "॥"} else "")
        i += 1
    result = "".join(out)
    result = re.sub(r"aa+", "aa", result)
    return result


def romanize_devanagari(text: str) -> str:
    """Deterministically transliterate any remaining Devanagari tokens into Latin Hinglish."""
    if not text or not HAS_DEVANAGARI_RE.search(text):
        return text
    converted = _DEV_TOKEN_RE.sub(lambda m: _romanize_word(m.group(0)), text)
    return converted.replace("।", ".").replace("॥", ".")


def ensure_hinglish_text(text: str, *, allow_llm: bool = True) -> str:
    """Convert Devanagari Hindi or mixed text cleanly to natural Romanized Hinglish (no Devanagari)."""
    if not text or not HAS_DEVANAGARI_RE.search(text):
        return text
    if allow_llm:
        try:
            from backend.services.rag import call_llm
            rewritten = call_llm(
                "Convert the text into natural everyday WhatsApp-style Hinglish using ONLY standard English/Latin letters (A-Z). "
                "Use casual natural spellings like 'nahi', 'karta', 'pehle', 'kyunki', 'matlab', 'zyada', 'kafi'. "
                "Never output any Devanagari characters. Keep existing English words intact and preserve meaning exactly.",
                text[:6000],
                role="writer",
                tier="strong",
                phase="hinglish_text",
            ).strip()
            if rewritten and not HAS_DEVANAGARI_RE.search(rewritten):
                return rewritten
        except Exception as exc:
            logger.debug("LLM Hinglish text conversion fallback (%s)", type(exc).__name__)
    return romanize_devanagari(text)


def _remap_words_for_segment(seg: dict, new_text: str) -> dict:
    """Preserve or proportionally remap word-level timestamps after normalizing segment text."""
    updated = dict(seg)
    updated["text"] = new_text
    raw_words = seg.get("words")
    if not isinstance(raw_words, list) or not raw_words:
        return updated
    new_tokens = new_text.split()
    if not new_tokens:
        updated["words"] = []
        return updated
    if len(new_tokens) == len(raw_words):
        updated["words"] = [
            {"word": tok, "start": float(w["start"]), "end": float(w["end"])}
            for tok, w in zip(new_tokens, raw_words)
        ]
        return updated

    span_start = float(raw_words[0].get("start", seg.get("start", 0.0)))
    span_end = max(span_start + 0.08, float(raw_words[-1].get("end", seg.get("end", span_start + 0.5))))
    total_dur = span_end - span_start
    weights = [max(2, len(t)) for t in new_tokens]
    total_w = max(1, sum(weights))
    cursor = span_start
    remapped = []
    for idx, (tok, weight) in enumerate(zip(new_tokens, weights)):
        share = total_dur * (weight / total_w)
        w_end = span_end if idx == len(new_tokens) - 1 else min(span_end, cursor + share)
        remapped.append({"word": tok, "start": round(cursor, 3), "end": round(max(cursor + 0.04, w_end), 3)})
        cursor = w_end
    updated["words"] = remapped
    return updated


def _llm_clean_hinglish_batch(payload_map: dict[str, str]) -> dict[str, str]:
    from backend.services.rag import call_llm

    system = (
        "You are an expert Hinglish & English video caption editor. "
        "Clean each numbered transcript line so it is accurate, crisp, and ready for on-screen Reels captions.\n"
        "RULES:\n"
        "1. If a line contains Hindi (in Devanagari script OR awkward spelling like 'naheen', 'karata', 'pahale', 'kaaphee', 'taaim', 'skils'), "
        "write it in NATURAL everyday Romanized Hinglish (like YouTube/Instagram creators: 'nahi', 'karta', 'pehle', 'kyunki', 'matlab', 'zyada', 'kafi', 'bhai', 'yaar', 'samajh', 'dekho').\n"
        "2. NEVER translate Hindi into English, and NEVER translate English into Hindi. Keep the speaker's exact language mix.\n"
        "3. Restore English tech/common words that ASR wrote phonetically (e.g. 'taaim'->'time', 'skils'->'skills', 'projeks'->'projects', 'indiya'->'India', 'wipe coding'->'vibe coding', 'lead code'->'LeetCode', 'D.Sc'->'DSA', 'GPD-5'->'GPT-5', 'Cloud Opus'->'Claude Opus').\n"
        "4. Use ONLY ASCII/Latin letters, digits, and standard punctuation. ZERO Devanagari characters.\n"
        "5. Keep the exact same meaning and roughly the same words per line; do NOT add or invent content.\n"
        'Return ONLY a valid JSON object mapping the exact same string keys to cleaned strings: {"0": "...", "1": "..."}.'
    )
    raw = call_llm(
        system,
        json.dumps(payload_map, ensure_ascii=False),
        role="writer",
        tier="strong",
        phase="hinglish_captions",
    )
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from Hinglish cleaner")
    return {str(k): str(v) for k, v in parsed.items()}


def ensure_hinglish_segments(segments: list[dict], *, allow_llm: bool = True) -> list[dict]:
    """Ensure every transcript segment uses natural Latin/Hinglish script only (no Devanagari)."""
    if not segments:
        return segments
    target_indices = [
        idx for idx, seg in enumerate(segments)
        if HAS_DEVANAGARI_RE.search(str(seg.get("text", "")))
        or _ROBOTIC_HINGLISH_RE.search(str(seg.get("text", "")))
    ]
    if not target_indices:
        return segments

    updated = [dict(seg) for seg in segments]
    if allow_llm:
        batch_size = 18
        for pos in range(0, len(target_indices), batch_size):
            chunk_idxs = target_indices[pos:pos + batch_size]
            payload_map = {str(idx): str(updated[idx].get("text", "")).strip() for idx in chunk_idxs}
            try:
                cleaned_map = _llm_clean_hinglish_batch(payload_map)
                for idx in chunk_idxs:
                    candidate = cleaned_map.get(str(idx), "").strip()
                    if candidate:
                        val = romanize_devanagari(candidate)
                        updated[idx] = _remap_words_for_segment(updated[idx], val)
            except Exception as exc:
                logger.info("LLM batch Hinglish conversion unavailable (%s); applying phonetic Romanizer", type(exc).__name__)

    for idx in range(len(updated)):
        txt = str(updated[idx].get("text", ""))
        if HAS_DEVANAGARI_RE.search(txt):
            updated[idx] = _remap_words_for_segment(updated[idx], romanize_devanagari(txt))
    return updated


def polish_transcript_segments(segments: list[dict], *, allow_llm: bool = True) -> list[dict]:
    """Normalize Devanagari, robotic Hinglish, and phonetic ASR errors across transcript segments."""
    if not segments:
        return segments
    joined = " ".join(str(s.get("text", "")) for s in segments)
    has_dev = bool(HAS_DEVANAGARI_RE.search(joined))
    has_hinglish = bool(_HINGLISH_MARKERS_RE.search(joined) or _ROBOTIC_HINGLISH_RE.search(joined))

    if has_dev or _ROBOTIC_HINGLISH_RE.search(joined):
        return ensure_hinglish_segments(segments, allow_llm=allow_llm)

    if not allow_llm or not has_hinglish:
        return segments

    # For mixed Hinglish speech that Whisper transcribed in English/Latin, run light ASR cleanup in batches
    updated = [dict(seg) for seg in segments]
    batch_size = 20
    for pos in range(0, len(updated), batch_size):
        chunk_idxs = list(range(pos, min(len(updated), pos + batch_size)))
        payload_map = {str(idx): str(updated[idx].get("text", "")).strip() for idx in chunk_idxs}
        try:
            cleaned_map = _llm_clean_hinglish_batch(payload_map)
            for idx in chunk_idxs:
                candidate = cleaned_map.get(str(idx), "").strip()
                if candidate:
                    updated[idx] = _remap_words_for_segment(updated[idx], romanize_devanagari(candidate))
        except Exception as exc:
            logger.debug("Optional Hinglish ASR polish skipped (%s)", type(exc).__name__)
            break
    return updated
