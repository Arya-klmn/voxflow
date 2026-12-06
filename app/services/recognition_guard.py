"""Conservative script and repetition checks; not a substitute for ASR accuracy."""
import unicodedata
from collections import Counter

SCRIPTS = {'en':'LATIN','te':'TELUGU','hi':'DEVANAGARI','mr':'DEVANAGARI',
           'ta':'TAMIL','kn':'KANNADA','ml':'MALAYALAM','bn':'BENGALI',
           'as':'BENGALI','gu':'GUJARATI','pa':'GURMUKHI','ur':'ARABIC','or':'ORIYA'}


def script_mismatch(text, language):
    expected = SCRIPTS.get(language)
    if not expected:
        return False
    counts = Counter(unicodedata.name(c, '').split(' ')[0] for c in text if c.isalpha())
    foreign = sum(n for script, n in counts.items() if script not in (expected, 'LATIN'))
    # Permit English names/code switching, but reject predominantly unrelated scripts.
    return foreign >= 4 and foreign > sum(counts.values()) * 0.6


def repeated_loop(text):
    words = [''.join(c for c in w.casefold() if c.isalnum() or unicodedata.category(c).startswith('M')) for w in text.split()]
    words = [w for w in words if w]
    # Four consecutive repeats of a multi-word phrase, or six repeated words.
    for size in range(1, min(12, len(words)//4)+1):
        repeats = 6 if size == 1 else 4
        for start in range(len(words)-size*repeats+1):
            if words[start:start+size]*repeats == words[start:start+size*repeats]:
                return True
    return False
