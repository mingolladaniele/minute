"""The real page in a hidden WebView2 window, opened or reloaded at different moments of a recording."""
import ctypes
import faulthandler
import json
import queue
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

from minute import app as app_module
from minute import storage, window

pytestmark = pytest.mark.skipif(not (window.DLL_DIR / "webview.dll").exists(), reason="vendor/webview not fetched")
CALL = "2026-01-02_10-00-00"
LOOK = """JSON.stringify({view: ui.view, id: ui.live && ui.live.id, auto: ui.live && ui.live.auto,
  elapsed: ui.live && ui.live.elapsed, stop: !document.getElementById("dock-stop").classList.contains("hidden"),
  newNote: !document.getElementById("primary").classList.contains("hidden"),
  notes: document.getElementById("notes").innerText.trim(), title: document.getElementById("title").innerText,
  chips: document.getElementById("chips").innerText, home: document.getElementById("home").innerText,
  bubbles: (renderPanel(), [...document.querySelectorAll("#panel .bubble")].map((b) => b.innerText)),
  panel: document.getElementById("panel-body").innerText, copy: !document.getElementById("copy-tr").classList.contains("hidden"),
  beside: document.getElementById("panel").getBoundingClientRect().left >= document.getElementById("scroll").getBoundingClientRect().right,
  calls: ui.calls.length})"""
WINCTL = """JSON.stringify((() => {
  const box = (el) => { const r = el.getBoundingClientRect(); return {y: r.y, h: r.height, right: r.right}; };
  const bar = box(document.querySelector(".topbar"));
  const at = (el, fx, fy) => { const r = el.getBoundingClientRect();
    const hit = document.elementFromPoint(r.x + r.width * fx, r.y + r.height * fy);
    return hit && hit.closest("[data-win]") ? hit.closest("[data-win]").dataset.win : null; };
  const out = {bar: bar.h, vw: document.documentElement.getBoundingClientRect().right, maximized: document.documentElement.classList.contains("maximized"), buttons: {}};
  for (const name of ["min", "max", "close"]) {
    const el = document.querySelector(`[data-win=${name}]`), b = box(el);
    out.buttons[name] = {top: b.y - bar.y, h: b.h, right: b.right,
      hits: [at(el, 0.1, 0.05), at(el, 0.95, 0.05), at(el, 0.95, 0.95)]};
  }
  out.restoreShown = getComputedStyle(document.querySelector(".winctl .restore")).display !== "none";
  out.maximizeShown = getComputedStyle(document.querySelector(".winctl .maximize")).display !== "none";
  return out;
})())"""


class Page:
    def __init__(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MINUTE_RECORDINGS", str(tmp_path / "rec"))
        monkeypatch.setenv("APPDATA", str(tmp_path))  # the WebView2 profile
        self.answers, self.looks = queue.Queue(), 0
        monkeypatch.setattr(app_module.Api, "report", lambda api, text: self.answers.put(json.loads(text)),
                            raising=False)
        self.app = app_module.App(SimpleNamespace(tray=True, model="x", engine_dir="", lang=None))
        nothing = SimpleNamespace(show=lambda: None, hide=lambda: None, set_ending=lambda on: None,
                                  set_level=lambda level: None, kick=lambda: None)
        self.app.indicator = self.app.worker = nothing
        self.app.recorder = SimpleNamespace(state="idle", call_id=None, auto=False, busy=False,
                                            engine_state="ready", engine_error=None)
        self.app._boot = lambda: (self.app.recovered.set(), self.app.booted.set())

    def event(self, type, **fields):
        self.app._on_event({"type": type, **fields})

    def state(self, state, call_id=CALL, auto=True):
        rec = self.app.recorder
        rec.state, rec.call_id, rec.auto, rec.busy = state, call_id, auto, state != "idle"
        self.event("state", state=state, call_id=call_id, auto=auto)

    def record(self, auto=True):
        self.state("loading", None, auto)
        storage.start_call(CALL, datetime(2026, 1, 2, 10, 0), auto=auto)
        self.state("recording", auto=auto)

    def text(self, label, delta, tentative="", t="00:01"):
        self.event("text", label=label, t=t, delta=delta, tentative=tentative)

    def js(self, script):
        self.app._js(self.app.main, script)

    def look(self):
        """What the page shows once it has handled everything sent so far; None while it isn't loaded."""
        self.looks += 1
        self.js(f"api().report(JSON.stringify([{self.looks}, JSON.parse({LOOK})]))")
        try:
            while True:
                look, seen = self.answers.get(timeout=1)
                if look == self.looks:
                    return seen
        except queue.Empty:
            return None

    def until(self, condition):
        for _ in range(60):
            seen = self.look()
            if seen and condition(seen):
                return seen
            threading.Event().wait(0.05)
        raise AssertionError(f"never happened; the page shows {seen}")

    def ask(self, expression):
        """The value of a JSON.stringify(...) expression in the page, once it has run."""
        self.looks += 1
        self.js(f"api().report(JSON.stringify([{self.looks}, JSON.parse({expression})]))")
        try:
            while True:
                look, seen = self.answers.get(timeout=1)
                if look == self.looks:
                    return seen
        except queue.Empty:
            raise AssertionError(f"the page did not answer {expression[:40]}") from None

    def run(self, steps):
        """Open the window and run steps() on another thread, as the app's own threads do."""
        failure = []

        def drive():
            try:
                self.until(lambda seen: True)
                steps()
            except BaseException as e:
                failure.append(e)
            finally:
                self.app.quitting = True
                self.app.main.destroy()

        boot = self.app._boot
        self.app._boot = lambda: (boot(), drive())
        try:
            self.app.run()
        finally:  # the class keeps this window's procedure: the next test registers its own
            window.user32.UnregisterClassW("MinuteWindow", ctypes.c_void_p(window.kernel32.GetModuleHandleW(None)))
        if failure:
            raise failure[0]


@pytest.fixture
def page(tmp_path, monkeypatch):
    faulthandler.disable()  # WebView2 raises and handles exceptions of its own, pytest would print each one
    yield Page(tmp_path, monkeypatch)
    faulthandler.enable()


def is_live(seen):
    return seen["stop"] and seen["id"] == CALL


def test_opened_during_a_recording(page):
    page.record()
    page.text("THEM", "Good morning.", "")
    page.text("THEM", " Shall we start?", "")
    page.text("YOU", "Yes.", "I have", t="00:05")
    page.event("levels", elapsed=65.0, YOU=0.1, THEM=0.0)
    storage.save_notes(CALL, "ask about the price")
    storage.rename_call(CALL, "Price call")

    def steps():
        seen = page.until(is_live)
        assert seen["view"] == "note" and seen["auto"] and seen["elapsed"] == 65.0
        assert seen["notes"] == "ask about the price" and seen["title"] == "Price call"
        assert "10:00" in seen["chips"]
        assert seen["bubbles"] == ["Good morning. Shall we start?", "Yes. I have"]
        page.text("YOU", " I have a question.", "")
        assert page.look()["bubbles"] == ["Good morning. Shall we start?", "Yes. I have a question."]
        page.js("showHome()")
        seen = page.look()
        assert "Now" in seen["home"] and "Recording" in seen["home"] and not seen["newNote"]
        page.js("openLive()")
        page.state("idle")
        page.until(lambda seen: not seen["stop"] and seen["id"] is None)
        assert storage.notes_of(CALL) == "ask about the price"

    page.run(steps)


def test_reloaded_during_a_recording(page):
    def steps():
        page.until(lambda seen: seen["newNote"])
        page.record(auto=False)
        page.until(is_live)
        page.text("THEM", "Before.")
        page.js("location.reload()")
        page.text("THEM", " Meanwhile.")
        seen = page.until(lambda seen: is_live(seen) and seen["bubbles"])
        assert seen["bubbles"] == ["Before. Meanwhile."] and not seen["auto"]

    page.run(steps)


def test_recording_starts_while_the_calls_load(page, monkeypatch):
    calls, asked, release = storage.list_calls, threading.Event(), threading.Event()

    def slow():
        asked.set()
        release.wait(10)
        return calls()

    monkeypatch.setattr(storage, "list_calls", slow)

    def steps():
        assert asked.wait(10)
        page.record()
        page.text("THEM", "Hello.")
        release.set()
        seen = page.until(lambda seen: is_live(seen) and seen["bubbles"])
        assert seen["view"] == "note" and seen["bubbles"] == ["Hello."]

    page.run(steps)


def test_opened_with_nothing_recording(page):
    page.record()
    storage.finish_call(CALL, 60, [], transcript_ok=True)
    page.state("idle")  # over before the page was ready

    def steps():
        seen = page.until(lambda seen: seen["newNote"] and seen["calls"] == 1)
        assert seen["view"] == "home" and seen["id"] is None and not seen["stop"]

    page.run(steps)


@pytest.mark.parametrize("model, says", [
    ({}, "Live text needs the speech model"),
    ({"downloading": True, "_progress": (100_000_000, 500_000_000)}, "100 of 500 MB"),
    ({"download_error": "timed out", "download_reason": "No connection to the server."},
     "No connection to the server."),
])
def test_opened_during_a_recording_without_the_model(page, monkeypatch, model, says):
    page.app.args.model = None
    monkeypatch.setattr(app_module.config, "find_model", lambda: None)
    page.app.show_main = lambda: None
    for name, value in model.items():
        setattr(page.app, name, value)
    page.record()
    page.event("model_missing")
    page.event("transcription_off", reason="speech model not downloaded yet")

    def steps():
        page.until(is_live)
        page.js("openPanel('transcript')")
        assert says in page.look()["panel"]
        page.event("download_done")
        assert "live text starts with your next call" in page.look()["panel"]

    page.run(steps)


def test_opened_during_a_recording_in_a_wide_window(page, monkeypatch):
    monkeypatch.setattr(app_module.config, "WINDOW_SIZE", (1300, 800))
    page.record()

    def steps():
        page.until(is_live)
        page.js("openPanel('transcript')")
        assert "Listening" in page.look()["panel"]
        page.text("THEM", "Hello.", " How")
        seen = page.until(lambda seen: seen["beside"])
        assert seen["bubbles"] == ["Hello. How"] and seen["copy"] and seen["stop"] and not seen["newNote"]
        page.state("idle")
        page.js("showHome()")
        page.until(lambda seen: seen["newNote"] and not seen["stop"])

    page.run(steps)


def test_window_controls_fill_the_titlebar(page):
    def check(seen, maximized=False):
        assert seen["bar"] == 48 and seen["maximized"] is maximized
        assert seen["restoreShown"] is maximized and seen["maximizeShown"] is not maximized
        for name in ("min", "max", "close"):
            b = seen["buttons"][name]
            assert b["top"] == 0 and b["h"] == 48, (name, b)  # fills the title bar, from its top edge
            assert b["hits"] == [name] * 3, (name, b)  # hit testable up to the top and right edges
        assert seen["buttons"]["close"]["right"] == seen["vw"]  # flush with the window's right edge

    def steps():
        page.until(lambda seen: seen["newNote"])
        check(page.ask(WINCTL))
        page.js("showSettings()")  # the window controls are the only children left in .right
        check(page.ask(WINCTL))
        page.js("showHome()")
        page.record()
        page.until(is_live)
        check(page.ask(WINCTL))
        for wparam, maximized in ((2, True), (0, False)):  # what WM_SIZE sends to the page
            page.app.main._proc(page.app.main.hwnd, window.WM_SIZE, wparam, 0)
            for _ in range(60):
                seen = page.ask(WINCTL)
                if seen["maximized"] is maximized:
                    break
                threading.Event().wait(0.05)
            check(seen, maximized)

    page.run(steps)
