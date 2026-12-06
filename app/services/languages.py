"""Language registry.

`stt`  : whether Whisper can transcribe it (verified against faster_whisper's own language table
         in tests/test_languages.py, not assumed).
`nllb` : NLLB-200 language code used for translation.
`scheme`: indic_transliteration scheme name used for Roman transliteration (None = unsupported).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    native: str
    nllb: str
    stt: bool
    scheme: str | None
    rtl: bool = False

    @property
    def label(self) -> str:
        return self.name if self.name == self.native else f"{self.name} – {self.native}"


LANGUAGES: tuple[Language, ...] = (
    Language("en", "English", "English", "eng_Latn", True, None),
    Language("te", "Telugu", "తెలుగు", "tel_Telu", True, "TELUGU"),
    Language("hi", "Hindi", "हिन्दी", "hin_Deva", True, "DEVANAGARI"),
    Language("ta", "Tamil", "தமிழ்", "tam_Taml", True, "TAMIL"),
    Language("kn", "Kannada", "ಕನ್ನಡ", "kan_Knda", True, "KANNADA"),
    Language("ml", "Malayalam", "മലയാളം", "mal_Mlym", True, "MALAYALAM"),
    Language("bn", "Bengali", "বাংলা", "ben_Beng", True, "BENGALI"),
    Language("mr", "Marathi", "मराठी", "mar_Deva", True, "DEVANAGARI"),
    Language("gu", "Gujarati", "ગુજરાતી", "guj_Gujr", True, "GUJARATI"),
    Language("pa", "Punjabi", "ਪੰਜਾਬੀ", "pan_Guru", True, "GURMUKHI"),
    Language("ur", "Urdu", "اردو", "urd_Arab", True, None, rtl=True),
    Language("or", "Odia", "ଓଡ଼ିଆ", "ory_Orya", False, "ORIYA"),
    Language("as", "Assamese", "অসমীয়া", "asm_Beng", True, "BENGALI"),
)

BY_CODE = {lang.code: lang for lang in LANGUAGES}


def get(code: str | None) -> Language | None:
    return BY_CODE.get((code or "").lower())


def is_valid_code(code: str | None) -> bool:
    return (code or "").lower() in BY_CODE
