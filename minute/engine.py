"""Thin ctypes wrapper around transcribe.cpp's C ABI (transcribe.dll).

One Engine loads the GGUF model once; each Stream is an independent
session on that model. transcribe.cpp 0.x does not support concurrent
compute, so all Streams of an Engine must be fed from the same thread.

Cohere Transcribe is not a streaming model: it transcribes a finished piece of
audio. Stream turns it into live text by cutting the audio into utterances at
pauses. A closed utterance is transcribed once and committed (committed text is
append-only); the one still being spoken is transcribed again every now and
then, as tentative text.
"""
import ctypes as C
import os
import time

import numpy as np

RATE = 16000
WINDOW = RATE // 10  # loudness is measured on 100 ms windows; the lengths below are in windows
SILENCE_RMS = 0.002  # quieter than this is never speech
QUIET_RMS = 0.01  # quieter than this is a pause, unless the whole utterance is quiet (a low microphone)
PREROLL = 3  # kept from before the first sound, so that its attack isn't cut
PAUSE = 7  # quiet that ends an utterance...
MIN_SPEECH = 40  # ...once it is this long: under 4 s the model detects the language less reliably
LONG_PAUSE = 15  # quiet that ends an utterance of any length
SOFT_MAX = 120  # past this, end at the next short breath
HARD_MAX = 250  # past this, cut at the quietest point of the last CUT_SEARCH
CUT_SEARCH = 50
PREVIEW_EVERY = 1.0  # seconds of new audio between two tentative texts...
PREVIEW_LOAD = 0.1  # ...or more, so that they take at most this share of the time
# The model hit its length cap or got stuck repeating itself: what it wrote until then is still readable.
CUT_SHORT = (18, 19)  # TRANSCRIBE_ERR_OUTPUT_TRUNCATED, TRANSCRIBE_ERR_OUTPUT_REPETITION


class _RunParams(C.Structure):
    # C enums are int-sized; ctypes reproduces the header's padding.
    _fields_ = [
        ("struct_size", C.c_uint64),
        ("task", C.c_int),
        ("timestamps", C.c_int),
        ("pnc", C.c_int),
        ("itn", C.c_int),
        ("diarize", C.c_int),
        ("language", C.c_char_p),
        ("target_language", C.c_char_p),
        ("keep_special_tags", C.c_bool),
        ("family", C.c_void_p),
        ("spec_k_drafts", C.c_int32),
        ("vocabulary", C.c_void_p),
        ("n_vocabulary", C.c_int32),
        ("prompt", C.c_char_p),
        ("prefix", C.c_char_p),
        ("transcript_style", C.c_int),
    ]


def _load_lib(dll_dir):
    os.add_dll_directory(dll_dir)
    lib = C.CDLL(os.path.join(dll_dir, "transcribe.dll"))
    vp, P = C.c_void_p, C.POINTER
    lib.transcribe_status_string.restype = C.c_char_p
    lib.transcribe_model_load_file.argtypes = [C.c_char_p, vp, P(vp)]
    lib.transcribe_model_free.argtypes = [vp]
    lib.transcribe_session_init.argtypes = [vp, vp, P(vp)]
    lib.transcribe_session_free.argtypes = [vp]
    lib.transcribe_run_params_init.argtypes = [P(_RunParams)]
    lib.transcribe_run.argtypes = [vp, P(C.c_float), C.c_int, P(_RunParams)]
    lib.transcribe_full_text.argtypes = [vp]
    lib.transcribe_full_text.restype = C.c_char_p
    return lib


class TranscribeError(RuntimeError):
    pass


class Engine:
    def __init__(self, dll_dir, model_path):
        self._lib = _load_lib(dll_dir)
        self._check(self._lib.transcribe_init_backends_default(), "init_backends")
        self._model = C.c_void_p()
        self._check(self._lib.transcribe_model_load_file(model_path.encode(), None, C.byref(self._model)), "load_model")
        self._streams = []

    def _check(self, status, what):
        if status != 0:
            raise TranscribeError(f"{what}: {self._lib.transcribe_status_string(status).decode()}")

    def stream(self, language=None, preview=True):
        """language: model code such as "it", or None to autodetect. preview: also produce tentative text."""
        s = Stream(self, language, preview)
        self._streams.append(s)
        return s

    def free_stream(self, stream):
        stream.free()
        self._streams.remove(stream)

    def close(self):
        for s in self._streams:
            s.free()
        self._lib.transcribe_model_free(self._model)


class Stream:
    """Live text from one audio track. feed() 16 kHz mono float32, read text()."""

    def __init__(self, engine, language=None, preview=True):
        self._e = engine
        self._lib = engine._lib
        self._session = C.c_void_p()
        engine._check(self._lib.transcribe_session_init(engine._model, None, C.byref(self._session)), "session_init")
        self._params = _RunParams()
        self._lib.transcribe_run_params_init(C.byref(self._params))
        self._params.timestamps = 0  # TRANSCRIBE_TIMESTAMPS_NONE: only the text is used
        self._params.language = language.encode() if language else None
        self._preview = preview
        self._committed = ""
        self._tentative = ""
        self._rest = np.zeros(0, dtype=np.float32)  # samples that don't fill a window yet
        self._windows = []  # the utterance being spoken...
        self._rms = []  # ...and the loudness of each of its windows
        self._previewed = 0  # windows covered by the tentative text
        self._dropped = 0  # windows already committed or skipped as silence
        self.began = 0.0  # second of the track at which the newest text() began to be spoken
        self._cost = 0.0  # seconds the last transcription took

    def _transcribe(self, pcm):
        pcm = np.ascontiguousarray(pcm, dtype=np.float32)
        began = time.perf_counter()
        status = self._lib.transcribe_run(self._session, pcm.ctypes.data_as(C.POINTER(C.c_float)), len(pcm),
                                          C.byref(self._params))
        if status not in CUT_SHORT:
            self._e._check(status, "run")
        self._cost = time.perf_counter() - began
        return (self._lib.transcribe_full_text(self._session) or b"").decode("utf-8", "replace").strip()

    def feed(self, pcm):
        pcm = np.concatenate([self._rest, pcm])
        whole = len(pcm) - len(pcm) % WINDOW
        self._rest = pcm[whole:]
        for i in range(0, whole, WINDOW):
            w = pcm[i:i + WINDOW]
            self._windows.append(w)
            self._rms.append(float(np.sqrt(np.mean(w * w))))
            if max(self._rms) < SILENCE_RMS:  # nobody has spoken yet
                self._drop(len(self._rms) - PREROLL)
            elif end := self._utterance_end():
                self._commit(end)
        if self._preview:
            self._update_tentative()

    def _quiet_tail(self):
        """How many windows of quiet the utterance ends with."""
        limit = max(SILENCE_RMS, min(QUIET_RMS, 0.2 * float(np.percentile(self._rms, 90))))
        return next((i for i, rms in enumerate(reversed(self._rms)) if rms >= limit), len(self._rms))

    def _utterance_end(self):
        """Where to cut the utterance now, in windows; 0 while it goes on."""
        n, quiet = len(self._rms), self._quiet_tail()
        if (quiet >= PAUSE and n - quiet >= MIN_SPEECH) or quiet >= LONG_PAUSE or (n >= SOFT_MAX and quiet >= 2):
            return n
        if n >= HARD_MAX:
            return n - CUT_SEARCH + int(np.argmin(self._rms[-CUT_SEARCH:])) + 1
        return 0

    def _drop(self, n):
        if n > 0:
            del self._windows[:n], self._rms[:n]
            self._dropped += n

    def _mark_began(self):
        voice = next(i for i, rms in enumerate(self._rms) if rms >= SILENCE_RMS)
        self.began = (self._dropped + voice) * WINDOW / RATE

    def _commit(self, end):
        self._mark_began()
        text = self._transcribe(np.concatenate(self._windows[:end]))
        if text:
            self._committed = f"{self._committed} {text}" if self._committed else text
        self._drop(end)
        self._tentative = ""
        self._previewed = 0

    def _update_tentative(self):
        if not self._rms or max(self._rms) < SILENCE_RMS:
            return
        new = len(self._rms) - self._previewed
        if new * WINDOW / RATE >= max(PREVIEW_EVERY, self._cost / PREVIEW_LOAD) and self._quiet_tail() < new:
            self._tentative = self._transcribe(np.concatenate(self._windows))
            self._previewed = len(self._rms)
            self._mark_began()

    def finalize(self):
        """Commit what is left: no more audio is coming."""
        if self._rms and max(self._rms) >= SILENCE_RMS:
            self._windows.append(self._rest)
            self._commit(len(self._windows))

    def text(self):
        """(committed, tentative); committed only ever grows."""
        return self._committed, self._tentative

    def free(self):
        if self._session:
            self._lib.transcribe_session_free(self._session)
            self._session = C.c_void_p()
