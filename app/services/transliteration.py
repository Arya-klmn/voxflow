"""Roman transliteration (NOT translation) of Indic-script text.

Rule-based: native script -> IAST -> plain ASCII-ish Latin. It reflects spelling, not
pronunciation, so e.g. Hindi final inherent vowels are kept ("nama", not "naam").
Latin letters already present in the text (code-mixed names such as "Arya") pass through.
"""
import re
import unicodedata

from . import languages

_PRE = {
    "ś": "sh", "ṣ": "sh", "ṅ": "n", "ñ": "n", "ṇ": "n", "ṭ": "t", "ḍ": "d",
    "ṁ": "m", "ṃ": "m", "ḥ": "h", "ṛ": "ri", "ṝ": "ri", "ḷ": "l", "ẏ": "y",
    "ṟ": "r", "ṉ": "n", "ḻ": "l", "ḹ": "l",
}
_PRE_RE = re.compile("|".join(map(re.escape, _PRE)))


def supports(lang_code: str | None) -> bool:
    lang = languages.get(lang_code)
    return bool(lang and lang.scheme)


def romanize(text: str, lang_code: str | None) -> str | None:
    """Return Roman-script text, or None if the language/script is unsupported."""
    lang = languages.get(lang_code)
    if not text or not lang or not lang.scheme:
        return None
    from indic_transliteration import sanscript

    scheme = getattr(sanscript, lang.scheme)
    iast = sanscript.transliterate(text, scheme, sanscript.IAST)
    iast = _PRE_RE.sub(lambda m: _PRE[m.group(0)], iast)
    plain = "".join(
        ch for ch in unicodedata.normalize("NFD", iast) if not unicodedata.combining(ch)
    )
    plain = re.sub(r"\s+", " ", plain).strip()
    return plain[:1].upper() + plain[1:] if plain else plain
