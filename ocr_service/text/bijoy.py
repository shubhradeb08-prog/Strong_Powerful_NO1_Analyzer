"""SutonnyMJ (Bijoy) ↔ Unicode Bengali.

Many bank forms in Bangladesh are typed with the Bijoy keyboard in SutonnyMJ and other "MJ"
fonts. Those files do not hold Bengali letters: they hold Latin-1 characters that the MJ font
draws as Bengali ("Kwig nvmvb" is করিম হাসান). Copied out of such a file, the text is gibberish
to every other program, and Unicode text typed into such a file shows as boxes or wrong letters.

- `bijoy_to_unicode(text)`: text from an MJ font into real Bengali (searchable, readable anywhere).
- `unicode_to_bijoy(text)`: Bengali into the codes an MJ font expects (to fill or export to
  SutonnyMJ forms).
- `is_bijoy_font(name)`: whether a font name is a Bijoy/MJ font.

The character table follows the widely used open-source Bijoy converters (bijoy2unicode, MIT,
by Rajib Biswas, after the Avro converter). Some glyph variants (for example which র-ফলা shape)
are chosen for appearance only; every variant converts back to the same Bengali.
"""
from __future__ import annotations

import re
import unicodedata

# ---- Bijoy -> Unicode ------------------------------------------------------------------------

_REPH = ""  # marks a reph (©) until it is moved before its consonant cluster

_B2U: dict[str, str] = {
    "Av": "আ", "A": "অ", "B": "ই", "C": "ঈ", "D": "উ", "E": "ঊ", "F": "ঋ", "G": "এ", "H": "ঐ", "I": "ও", "J": "ঔ",
    "K": "ক", "L": "খ", "M": "গ", "N": "ঘ", "O": "ঙ", "P": "চ", "Q": "ছ", "R": "জ", "S": "ঝ", "T": "ঞ",
    "U": "ট", "V": "ঠ", "W": "ড", "X": "ঢ", "Y": "ণ", "Z": "ত", "_": "থ", "`": "দ", "a": "ধ", "b": "ন",
    "c": "প", "d": "ফ", "e": "ব", "f": "ভ", "g": "ম", "h": "য", "i": "র", "j": "ল", "k": "শ", "l": "ষ",
    "m": "স", "n": "হ", "o": "\u09DC", "p": "\u09DD", "q": "\u09DF", "r": "ৎ", "s": "ং", "t": "ঃ", "u": "ঁ",
    "0": "০", "1": "১", "2": "২", "3": "৩", "4": "৪", "5": "৫", "6": "৬", "7": "৭", "8": "৮", "9": "৯",
    "•": "ঙ্", "v": "া", "w": "ি", "x": "ী", "y": "ু", "z": "ু", "“": "ু", "–": "ু", "~": "ূ", "ƒ": "ূ", "‚": "ূ",
    "„„": "ৃ", "„": "ৃ", "…": "ৃ", "†": "ে", "‡": "ে", "ˆ": "ৈ", "‰": "ৈ", "Š": "ৗ", "|": "।", "&": "্",
    "^": "্ব", "‘": "্তু", "’": "্থ", "‹": "্ক", "Œ": "্ক্র", "”": "চ্", "—": "্ত", "˜": "দ্", "™": "দ্",
    "š": "ন্", "›": "ন্", "œ": "্ন", "Ÿ": "্ব", "¡": "্ব", "¢": "্ভ", "£": "্ভ্র", "¤": "ম্", "¥": "্ম",
    "¦": "্ব", "§": "্ম", "¨": "্য", "©": _REPH, "ª": "্র", "«": "্র", "¬": "্ল", "­": "্ল", "®": "ষ্",
    "¯": "স্", "°": "ক্ক", "±": "ক্ট", "²": "ক্ষ্ম", "³": "ক্ত", "´": "ক্ম", "µ": "ক্র", "¶": "ক্ষ", "·": "ক্স",
    "¸": "গু", "¹": "জ্ঞ", "º": "গ্দ", "»": "গ্ধ", "¼": "ঙ্ক", "½": "ঙ্গ", "¾": "জ্জ", "¿": "্ত্র", "À": "জ্ঝ",
    "Á": "জ্ঞ", "Â": "ঞ্চ", "Ã": "ঞ্ছ", "Ä": "ঞ্জ", "Å": "ঞ্ঝ", "Æ": "ট্ট", "Ç": "ড্ড", "È": "ণ্ট", "É": "ণ্ঠ",
    "Ê": "ণ্ড", "Ë": "ত্ত", "Ì": "ত্থ", "Í": "ত্ম", "Î": "ত্র", "Ï": "দ্দ", "Ð": "-", "Ñ": "-", "Ò": "“", "Ó": "”",
    "Ô": "‘", "Õ": "’", "Ö": "্র", "×": "দ্ধ", "Ø": "দ্ব", "Ù": "দ্ম", "Ú": "ন্ঠ", "Û": "ন্ড", "Ü": "ন্ধ",
    "Ý": "ন্স", "Þ": "প্ট", "ß": "প্ত", "à": "প্প", "á": "প্স", "â": "ব্জ", "ã": "ব্দ", "ä": "ব্ধ", "å": "ভ্র",
    "æ": "ম্ন", "ç": "ম্ফ", "è": "্ন", "é": "ল্ক", "ê": "ল্গ", "ë": "ল্ট", "ì": "ল্ড", "í": "ল্প", "î": "ল্ফ",
    "ï": "শু", "ð": "শ্চ", "ñ": "শ্ছ", "ò": "ষ্ণ", "ó": "ষ্ট", "ô": "ষ্ঠ", "õ": "ষ্ফ", "ö": "স্খ", "÷": "স্ট",
    "ø": "স্ন", "ù": "স্ফ", "ú": "্প", "û": "হু", "ü": "হৃ", "ý": "হ্ন", "þ": "হ্ম", "ÿ": "ক্ষ",
}
_B2U_RE = re.compile("|".join(re.escape(k) for k in sorted(_B2U, key=len, reverse=True)))

_CONS = set("কখগঘঙচছজঝঞটঠডঢণতথদধনপফবভমযরলশষসহৎ") | {"\u09DC", "\u09DD", "\u09DF"}
_PRE = set("িেৈ")
_POST = set("াীুূৃৗ")
_H = "্"


def _norm_nukta(s: str) -> str:
    """ড় ঢ় য় as single letters (NFC splits them into letter + nukta)."""
    return s.replace("\u09A1\u09BC", "\u09DC").replace("\u09A2\u09BC", "\u09DD").replace("\u09AF\u09BC", "\u09DF")


def _cluster_end(t: str, i: int) -> int:
    """End index of the consonant cluster that starts at i (C, then any ্C)."""
    j = i + 1
    while j + 1 < len(t) and t[j] == _H and t[j + 1] in _CONS:
        j += 2
    return j


def _cluster_start(t: str, end: int) -> int:
    """Start of the consonant cluster that ends just before `end`."""
    i = end - 1
    while i - 2 >= 0 and t[i - 1] == _H and t[i - 2] in _CONS:
        i -= 2
    return i


def bijoy_to_unicode(text: str) -> str:
    if not text:
        return text
    t = text.replace("yy", "y").replace("vv", "v").replace("y&", "y").replace("„&", "„")
    t = _B2U_RE.sub(lambda m: _B2U[m.group(0)], t)
    t = _norm_nukta(unicodedata.normalize("NFC", t))
    while _H + _H in t:
        t = t.replace(_H + _H, _H)
    # 1. reph: typed after its cluster ("Kg©" = কর্ম); move it to the cluster's start
    i = 0
    while i < len(t):
        if t[i] == _REPH:
            end = i
            if end > 0 and t[end - 1] in _CONS:
                start = _cluster_start(t, end)
                t = t[:start] + "র্" + t[start:end] + t[end + 1:]
                i = end + 2
                continue
            t = t[:i] + "র্" + t[i + 1:]
        i += 1
    # 2. pre-kars (ি ে ৈ) are typed before their cluster; put them after it
    out, i = [], 0
    while i < len(t):
        c = t[i]
        if c in _PRE and i + 1 < len(t) and (t[i + 1] in _CONS or t[i + 1:i + 3] == "র্"):
            k = i + 1
            if t[k:k + 2] == "র্":
                k += 2
            end = _cluster_end(t, k) if k < len(t) and t[k] in _CONS else k
            out.append(t[i + 1:end])
            nxt = t[end] if end < len(t) else ""
            if c == "ে" and nxt == "া":
                out.append("ো")
                end += 1
            elif c == "ে" and nxt == "ৗ":
                out.append("ৌ")
                end += 1
            else:
                out.append(c)
            i = end
            continue
        out.append(c)
        i += 1
    t = "".join(out)
    # 3. chandrabindu typed before a post-kar goes after it; tidy doubled signs
    t = re.sub("ঁ([াীুূৃ])", r"\1ঁ", t)
    t = t.replace(_H + _H, _H).replace("অা", "আ")
    t = re.sub(r"([০-৯])ঃ", r"\1:", t)
    t = re.sub(r"(^|[\s\[\]])ঃ", r"\1:", t)
    return unicodedata.normalize("NFC", t)


# ---- Unicode -> Bijoy ------------------------------------------------------------------------

_U2B_CLUSTER: dict[str, str] = {
    "ক্ষ্ম": "²", "ক্ক": "°", "ক্ট": "±", "ক্ত": "³", "ক্র": "µ", "ক্ষ": "ÿ", "ক্স": "·", "ক্ম": "´",
    "গু": "¸", "গ্ধ": "»", "গ্দ": "º", "ঙ্ক": "¼", "ঙ্গ": "½", "ঙ্ক্ষ": "•ÿ", "ঙ্খ": "•L", "ঙ্ঘ": "•N",
    "চ্চ": "”P", "চ্ছ": "”Q", "চ্ঞ": "”T", "জ্জ": "¾", "জ্ঝ": "À", "জ্ঞ": "Á", "ঞ্চ": "Â", "ঞ্ছ": "Ã",
    "ঞ্জ": "Ä", "ঞ্ঝ": "Å", "ট্ট": "Æ", "ড্ড": "Ç", "ণ্ট": "È", "ণ্ঠ": "É", "ণ্ড": "Ê", "ত্ত": "Ë", "ত্থ": "Ì",
    "ত্ম": "Í", "ত্র": "Î", "দ্দ": "Ï", "দ্ধ": "×", "দ্ব": "Ø", "দ্ম": "Ù", "দ্গ": "˜M", "দ্ঘ": "˜N", "দ্ভ": "™¢",
    "ন্ঠ": "Ú", "ন্ড": "Û", "ন্ধ": "Ü", "ন্স": "Ý", "ন্ত্র": "š¿", "ন্ত": "š—", "ন্তু": "š‘", "ন্থ": "š’",
    "ন্দ": "›`", "ন্ট": "›U", "ন্ন": "bœ", "ন্ম": "b¥", "প্ট": "Þ", "প্ত": "ß", "প্প": "à", "প্স": "á",
    "ব্জ": "â", "ব্দ": "ã", "ব্ধ": "ä", "ভ্র": "å", "ম্ন": "æ", "ম্ফ": "ç", "ম্প": "¤ú", "ম্ব": "¤^", "ম্ভ": "¤¢",
    "ম্ভ্র": "¤£", "ম্ম": "¤§", "ম্ল": "¤­", "ল্ক": "é", "ল্গ": "ê", "ল্ট": "ë", "ল্ড": "ì", "ল্প": "í", "ল্ফ": "î",
    "শু": "ï", "শ্চ": "ð", "শ্ছ": "ñ", "ষ্ক": "®‹", "ষ্ট": "ó", "ষ্ঠ": "ô", "ষ্ণ": "ò", "ষ্প": "®ú", "ষ্ফ": "õ",
    "ষ্ম": "®§", "স্ক": "¯‹", "স্ট": "÷", "স্খ": "ö", "স্ত": "¯—", "স্তু": "¯‘", "স্ত্র": "¯¿", "স্থ": "¯’",
    "স্ন": "ø", "স্প": "¯ú", "স্ফ": "ù", "স্ব": "¯^", "স্ম": "¯§", "স্ল": "¯­", "হু": "û", "হৃ": "ü",
    "হ্ন": "ý", "হ্ম": "þ", "রু": "i“", "রূ": "iƒ",
}
_U2B_CHAR: dict[str, str] = {
    "আ": "Av", "অ": "A", "ই": "B", "ঈ": "C", "উ": "D", "ঊ": "E", "ঋ": "F", "এ": "G", "ঐ": "H", "ও": "I", "ঔ": "J",
    "ক": "K", "খ": "L", "গ": "M", "ঘ": "N", "ঙ": "O", "চ": "P", "ছ": "Q", "জ": "R", "ঝ": "S", "ঞ": "T",
    "ট": "U", "ঠ": "V", "ড": "W", "ঢ": "X", "ণ": "Y", "ত": "Z", "থ": "_", "দ": "`", "ধ": "a", "ন": "b",
    "প": "c", "ফ": "d", "ব": "e", "ভ": "f", "ম": "g", "য": "h", "র": "i", "ল": "j", "শ": "k", "ষ": "l",
    "স": "m", "হ": "n", "\u09DC": "o", "\u09DD": "p", "\u09DF": "q", "ৎ": "r", "ং": "s", "ঃ": "t", "ঁ": "u",
    "০": "0", "১": "1", "২": "2", "৩": "3", "৪": "4", "৫": "5", "৬": "6", "৭": "7", "৮": "8", "৯": "9",
    "া": "v", "ি": "w", "ী": "x", "ু": "y", "ূ": "~", "ৃ": "…", "ে": "‡", "ৈ": "‰", "ৗ": "Š", "।": "|",
    "‘": "Ô", "’": "Õ", "“": "Ò", "”": "Ó",
}
_U2B_SIGN = {"্য": "¨", "্ব": "^", "্ম": "¥", "্ন": "œ", "্ল": "­", "্ক": "‹", "্ত": "—", "্থ": "’", "্প": "ú"}
_NARROW_RA = {"দ", "ড", "ঢ"}  # র-ফলা drawn with the narrow shape (ª) after these


def _cluster_bijoy(cl: str) -> str:
    """Bijoy codes for one consonant cluster (no reph, no pre-kar), with an attached post-kar if any."""
    out, i = [], 0
    keys = sorted(_U2B_CLUSTER, key=len, reverse=True)
    while i < len(cl):
        for k in keys:
            if cl.startswith(k, i):
                out.append(_U2B_CLUSTER[k])
                i += len(k)
                break
        else:
            two = cl[i:i + 2]
            if two == "্র":
                prev = cl[i - 1] if i > 0 else ""
                out.append("ª" if prev in _NARROW_RA else "Ö")
                i += 2
            elif two in _U2B_SIGN:
                out.append(_U2B_SIGN[two])
                i += 2
            elif cl[i] == _H:
                out.append("&")
                i += 1
            else:
                out.append(_U2B_CHAR.get(cl[i], cl[i]))
                i += 1
    return "".join(out)


def unicode_to_bijoy(text: str) -> str:
    if not text:
        return text
    t = unicodedata.normalize("NFC", text)
    t = _norm_nukta(t).replace("\u09CB", "\u09C7\u09BE").replace("\u09CC", "\u09C7\u09D7")
    t = t.replace("র‌্য", "i¨").replace("‌", "").replace("‍", "")
    out, i, n = [], 0, len(t)
    while i < n:
        c = t[i]
        if c in _CONS or (t[i:i + 2] == "র্" and i + 2 < n and t[i + 2] in _CONS):
            reph = False
            k = i
            if t[k:k + 2] == "র্" and k + 2 < n and t[k + 2] in _CONS:
                reph, k = True, k + 2
            end = _cluster_end(t, k)
            if end < n and t[end] == _H and (end + 1 >= n or t[end + 1] not in _CONS):
                end += 1  # a final hasanta (ক্)
            cluster = t[k:end]
            pre, post = "", ""
            j = end
            if j < n and t[j] in _PRE:
                pre = t[j]
                j += 1
                if pre == "ে" and j < n and t[j] in "াৗ":
                    post = t[j]
                    j += 1
            elif j < n and t[j] in _POST:
                post = t[j]
                j += 1
            body = cluster + post if (not reph and cluster + post in _U2B_CLUSTER) else None
            s = (_U2B_CHAR[pre] if pre else "")
            if body is not None:
                s += _cluster_bijoy(body)
            else:
                s += _cluster_bijoy(cluster) + ("©" if reph else "") + (_U2B_CHAR.get(post, post) if post else "")
            out.append(s)
            i = j
            continue
        if c == _H:
            out.append("&")
        else:
            out.append(_U2B_CHAR.get(c, c))
        i += 1
    return "".join(out)


# ---- fonts -----------------------------------------------------------------------------------


def is_bijoy_font(name: str | None) -> bool:
    """SutonnyMJ, SutonnyOMJ, AdorshoLipi MJ (…MJ fonts) hold Bijoy codes, not Unicode Bengali."""
    if not name:
        return False
    n = name.strip()
    return bool(re.search(r"MJ\b", n)) or n.lower().startswith(("sutonny", "bijoy")) and "unicode" not in n.lower()


def looks_like_bijoy(text: str) -> bool:
    """Text that is probably Bijoy codes: Latin letters with Bijoy-only signs (‡ ©  ¨ Ö …) and no Bengali."""
    if not text or re.search(r"[ঀ-৿]", text):
        return False
    marks = sum(text.count(ch) for ch in "‡©¨Ö…ª¯ÿ")
    words = re.findall(r"\S+", text)
    marks += text.count("Av") + sum(1 for w in words if w[0] in "w‡†ˆ‰")  # আ, and pre-kars typed first
    pairs = len(re.findall(r"[KMRZb`cegijkmn][vwxy~‡]", text))
    return marks >= 2 or (len(words) >= 2 and pairs >= max(2, len(words) // 2) and marks >= 1)


DEFAULT_UNICODE_FONT = "Nikosh"
DEFAULT_BIJOY_FONT = "SutonnyMJ"
