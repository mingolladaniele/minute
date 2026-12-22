"""Window startup: messages that arrive while WebView2 starts can already send scripts to the page."""
import ctypes

from minute import config, window


class FakeWebView:
    def __init__(self):
        self.evals = []
        self.evals_before_run = None
        self.window = None

    def webview_create(self, debug, hwnd):
        return 1

    def webview_get_native_handle(self, w, kind):
        return 0 if kind == window.WEBVIEW_NATIVE_HANDLE_KIND_UI_WIDGET else 1

    def webview_bind(self, w, name, fn, arg):
        pass

    def webview_init(self, w, js):
        pass

    def webview_navigate(self, w, url):
        pass

    def webview_dispatch(self, w, fn, arg):
        fn(w, arg)  # as WebView2's loop would, on the window's thread

    def webview_eval(self, w, js):
        self.evals.append(js.decode())

    def webview_run(self, w):
        self.evals_before_run = list(self.evals)
        self.window._proc(self.window.hwnd, window.WM_SIZE, 2, 0)
        self.window._proc(self.window.hwnd, window.WM_SIZE, 0, 0)

    def webview_destroy(self, w):
        pass

    def webview_terminate(self, w):
        pass

    def webview_return(self, w, seq, status, result):
        pass


def test_wm_size_while_webview_starts_toggles_the_titlebar(monkeypatch):
    lib = FakeWebView()
    monkeypatch.setattr(window, "_load_webview", lambda: lib)
    monkeypatch.setattr(window, "_lock_down", lambda controller: None)
    monkeypatch.setattr(window, "_enable_drag_regions", lambda controller: True)
    w = window.Window("minute", (400, 300), (300, 200), True, config.ICON_ICO, hidden=True)
    lib.window = w
    try:
        w.run("about:blank", object())
    finally:
        window.user32.DestroyWindow(w.hwnd)
        window.user32.UnregisterClassW("MinuteWindow",
                                       ctypes.c_void_p(window.kernel32.GetModuleHandleW(None)))
    maximize = "document.documentElement.classList.toggle('maximized', true)"
    restore = "document.documentElement.classList.toggle('maximized', false)"
    # the WM_SIZE sent when the frame recalculates, before the page loads, still reaches the web view
    assert any(js.startswith("document.documentElement.classList.toggle('maximized',") for js in lib.evals_before_run)
    assert lib.evals[-2:] == [maximize, restore]
