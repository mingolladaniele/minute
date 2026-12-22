import types

import numpy as np
import pytest

from minute import engine
from minute.engine import RATE, Stream


@pytest.fixture
def stream(monkeypatch):
    """A Stream whose "model" writes how many seconds of audio it was given."""
    lib = types.SimpleNamespace(transcribe_session_init=lambda *a: 0, transcribe_run_params_init=lambda *a: None)
    fake = types.SimpleNamespace(_lib=lib, _model=None, _check=lambda status, what: None)
    s = Stream(fake, preview=False)
    s.heard = []

    def transcribe(pcm):
        s.heard.append(len(pcm) / RATE)
        return f"<{len(pcm) / RATE:.1f}>"

    monkeypatch.setattr(s, "_transcribe", transcribe)
    return s


def voice(seconds, level=0.1):
    return np.full(int(seconds * RATE), level, dtype=np.float32)


def silence(seconds):
    return np.zeros(int(seconds * RATE), dtype=np.float32)


def feed(s, *parts, chunk=RATE // 2):
    pcm = np.concatenate(parts)
    for i in range(0, len(pcm), chunk):
        s.feed(pcm[i:i + chunk])


def test_silence_is_never_transcribed(stream):
    feed(stream, silence(60))
    stream.finalize()
    assert stream.heard == [] and stream.text() == ("", "")


def test_a_pause_ends_an_utterance(stream):
    feed(stream, silence(3), voice(5), silence(1), voice(5), silence(1))
    assert stream.text()[0] == "<6.0> <6.0>"  # 0.3 s before the voice, 0.7 s of pause


def test_a_short_answer_waits_for_what_follows_then_is_kept(stream):
    feed(stream, voice(1), silence(1), voice(4), silence(1))
    assert len(stream.heard) == 1
    feed(stream, silence(1), voice(1), silence(2))
    assert len(stream.heard) == 2


def test_speech_without_pauses_is_cut_at_its_quietest_point(stream):
    feed(stream, voice(22), voice(0.1, level=0.05), voice(10))
    stream.finalize()
    assert stream.heard == pytest.approx([22.1, 10.0])


def test_a_low_microphone_is_not_taken_for_silence(stream):
    feed(stream, voice(10, level=0.006))
    assert stream.heard == []
    feed(stream, silence(1))
    assert stream.heard == pytest.approx([10.7])


@pytest.mark.parametrize("chunk", [700, 1600, 8000, 200000])
def test_no_audio_is_lost_whatever_the_chunks(stream, chunk):
    feed(stream, voice(5), silence(1), voice(3.33), chunk=chunk)
    stream.finalize()
    assert sum(stream.heard) == pytest.approx(9.33)


def test_tentative_text_becomes_committed(stream):
    stream._preview = True
    feed(stream, voice(3))
    assert stream.text() == ("", "<3.0>")
    feed(stream, voice(2), silence(1))
    assert stream.text() == ("<5.7>", "")


def test_tentative_text_slows_down_on_a_slow_pc(stream):
    stream._preview = True
    stream._cost = 0.5  # 0.5 s to transcribe: at most every 5 s
    feed(stream, voice(9))
    assert stream.heard == pytest.approx([5.0])


def test_text_cut_short_by_the_model_is_kept():
    lib = types.SimpleNamespace(
        transcribe_session_init=lambda *a: 0, transcribe_run_params_init=lambda *a: None,
        transcribe_run=lambda *a: engine.CUT_SHORT[0], transcribe_full_text=lambda session: b" half a sentence ")
    s = Stream(types.SimpleNamespace(_lib=lib, _model=None, _check=lambda status, what: pytest.fail(what)
                                     if status else None))
    assert s._transcribe(voice(1)) == "half a sentence"


def test_text_is_dated_when_its_speech_began(stream):
    feed(stream, silence(20), voice(6), silence(1))
    assert stream.began == pytest.approx(20)
    feed(stream, silence(4), voice(5))
    stream.finalize()
    assert stream.began == pytest.approx(31)
