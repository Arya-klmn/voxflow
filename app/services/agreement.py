"""LocalAgreement-2 hypothesis buffer for streaming transcription.

Idea (Macháček et al., "Turning Whisper into Real-Time Transcription System"): decode a short
sliding window repeatedly. A word is *committed* (stable, never changes) once two consecutive
decodes agree on it; the unconfirmed remainder is shown as tentative text. Committed audio is
trimmed from the window, so decode cost stays bounded instead of growing with the recording.
"""
import unicodedata
from dataclasses import dataclass




def norm(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold() if c.isalnum() or unicodedata.category(c).startswith("M"))


@dataclass(frozen=True)
class Word:
    start: float  # seconds, on the segment timeline
    end: float
    text: str


class HypothesisBuffer:
    def __init__(self) -> None:
        self.committed: list[Word] = []
        self.tentative: list[Word] = []  # last decode's unconfirmed words
        self._incoming: list[Word] = []
        self.last_committed_time = 0.0

    # -- per-decode API -------------------------------------------------
    def insert(self, words: list[Word]) -> None:
        """Offer the words of a new decode (already on the segment timeline)."""
        self._incoming = [w for w in words if w.start > self.last_committed_time - 0.1]
        # The window may re-decode the tail of what is already committed: drop that overlap.
        if self._incoming and self.committed and abs(self._incoming[0].start - self.last_committed_time) < 1:
            for n in range(min(len(self.committed), len(self._incoming), 5), 0, -1):
                tail = " ".join(norm(w.text) for w in self.committed[-n:])
                head = " ".join(norm(w.text) for w in self._incoming[:n])
                if tail == head:
                    del self._incoming[:n]
                    break

    def flush(self) -> list[Word]:
        """Commit the prefix on which this and the previous decode agree."""
        newly: list[Word] = []
        while self._incoming and self.tentative:
            if norm(self._incoming[0].text) != norm(self.tentative[0].text):
                break
            word = self._incoming.pop(0)
            self.tentative.pop(0)
            newly.append(word)
            self.last_committed_time = word.end
        self.tentative = self._incoming
        self._incoming = []
        self.committed.extend(newly)
        return newly

    # -- end of utterance ----------------------------------------------
    def finalize(self, final_decode_ok: bool = True) -> list[Word]:
        """Commit everything that is left.

        If the final decode succeeded, its (de-duplicated) words are authoritative; otherwise fall
        back to the last tentative words so nothing the user already saw is lost.
        """
        rest = self._incoming if final_decode_ok else self.tentative
        self.committed.extend(rest)
        if rest:
            self.last_committed_time = rest[-1].end
        self._incoming, self.tentative = [], []
        return list(rest)

    def force_commit_tentative(self) -> list[Word]:
        """Safety valve: commit tentative words when the window got too long without agreement."""
        rest = self.tentative
        self.committed.extend(rest)
        if rest:
            self.last_committed_time = rest[-1].end
        self.tentative = []
        return list(rest)

    # -- views -----------------------------------------------------------
    @staticmethod
    def join(words: list[Word]) -> str:
        return " ".join(w.text for w in words).strip()

    @property
    def committed_text(self) -> str:
        return self.join(self.committed)

    @property
    def tentative_text(self) -> str:
        return self.join(self.tentative)
