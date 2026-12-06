"""LocalAgreement-2 logic with scripted decodes (pure logic, no audio)."""
from app.services.agreement import HypothesisBuffer, Word


def W(text, start):
    return Word(start, start + 0.3, text)


def seq(words, t0=0.0):
    return [W(w, t0 + i * 0.4) for i, w in enumerate(words)]


def test_words_commit_only_after_two_agreeing_decodes():
    h = HypothesisBuffer()
    h.insert(seq(["my", "name", "is"]))
    assert h.flush() == [] and h.tentative_text == "my name is"
    h.insert(seq(["my", "name", "is", "Arya"]))
    committed = h.flush()
    assert [w.text for w in committed] == ["my", "name", "is"]
    assert h.committed_text == "my name is" and h.tentative_text == "Arya"


def test_flicker_is_not_committed():
    h = HypothesisBuffer()
    h.insert(seq(["area"]))
    h.flush()
    h.insert(seq(["Arya"]))  # decoder changed its mind: nothing may be committed
    assert h.flush() == [] and h.committed_text == "" and h.tentative_text == "Arya"


def test_punctuation_and_case_do_not_break_agreement():
    h = HypothesisBuffer()
    h.insert(seq(["Hello,", "world"]))
    h.flush()
    h.insert(seq(["hello", "world."]))
    assert [w.text for w in h.flush()] == ["hello", "world."]


def test_overlap_with_committed_tail_is_deduplicated():
    h = HypothesisBuffer()
    h.insert(seq(["ask", "not", "what"]))
    h.flush()
    h.insert(seq(["ask", "not", "what", "your"]))
    h.flush()
    # next window starts slightly early and re-decodes the committed tail
    h.insert([Word(0.8, 1.1, "not"), Word(1.2, 1.5, "what"), Word(1.6, 1.9, "your"), Word(2.0, 2.3, "country")])
    h.flush()
    # "not what" was re-decoded but must not appear twice; "your" is now confirmed by two decodes
    assert h.committed_text == "ask not what your"
    assert h.tentative_text == "country"


def test_finalize_commits_remaining_without_duplicates():
    h = HypothesisBuffer()
    h.insert(seq(["do", "for", "you"]))
    h.flush()
    h.insert(seq(["do", "for", "you", "ask"]))
    h.flush()
    h.insert([Word(0.0, 0.3, "do"), Word(0.4, 0.7, "for"), Word(0.8, 1.1, "you"), Word(1.2, 1.5, "ask"), Word(1.6, 1.9, "what")])
    h.finalize()
    assert h.committed_text == "do for you ask what"
    assert h.tentative == []


def test_finalize_falls_back_to_tentative_when_final_decode_failed():
    h = HypothesisBuffer()
    h.insert(seq(["one", "two"]))
    h.flush()
    h.finalize(final_decode_ok=False)
    assert h.committed_text == "one two"


def test_force_commit_tentative():
    h = HypothesisBuffer()
    h.insert(seq(["long", "unconfirmed"]))
    h.flush()
    assert [w.text for w in h.force_commit_tentative()] == ["long", "unconfirmed"]
    assert h.committed_text == "long unconfirmed" and h.tentative == []
