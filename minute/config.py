"""Paths and command-line options, valid both from source and inside the PyInstaller build."""
import os
import sys
import winreg
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
# Bundled resources (ui/, assets/, vendor/) live next to the code, or in _MEIPASS when frozen.
RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
APP_DATA = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "minute"
LOCAL_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "minute"

UI = RESOURCES / "minute" / "ui"
ICON = RESOURCES / "assets" / "icon.png"
ICON_ICO = RESOURCES / "assets" / "icon.ico"
CHANGELOG = RESOURCES / "CHANGELOG.md"
DEFAULT_ENGINE = RESOURCES / "vendor" / "transcribe-native-windows-x86_64-cpu-vulkan"
DEFAULT_RECORDINGS = Path.home() / "Documents" / "minute"
WINDOW_SIZE = (880, 760)  # logical pixels

MODEL_REPO = "handy-computer/cohere-transcribe-2.0-nano-gguf"
MODEL_REVISION = "e964315c3683c5c767418452ccce0819f455ac11"
MODEL_FILE = "cohere-transcribe-2.0-nano-Q8_0.gguf"
MODEL_SIZE = 527797280
MODEL_SHA256 = "2afb16bce03e75f2c25aefc3dbc0eaba8734a98a6ddb3bba50147d6b6fcbcd89"
MODEL_URL = f"https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/{MODEL_FILE}"
OWN_MODEL = LOCAL_DATA / "models" / MODEL_FILE
OLD_MODEL = LOCAL_DATA / "models" / "nemotron-3.5-asr-streaming-0.6b-Q8_0.gguf"  # downloaded up to 0.3.13


def _complete(path):
    try:
        return path.stat().st_size == MODEL_SIZE
    except OSError:  # missing, or a link whose target was deleted
        return False


def own_model():
    return OWN_MODEL if _complete(OWN_MODEL) else None


def handy_model():
    """The same file, when Handy keeps it in the shared Hugging Face cache."""
    snapshots = Path.home() / ".cache/huggingface/hub" / f"models--{MODEL_REPO.replace('/', '--')}" / "snapshots"
    return next((p for p in snapshots.glob(f"*/{MODEL_FILE}") if _complete(p)), None)


def find_model():
    """The speech model: minute's own copy, else Handy's."""
    return own_model() or handy_model()


def dark_theme():
    """Windows apps set to dark, as the page (prefers-color-scheme) and pywebview's title bar read it."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def background(dark):
    """The page's --bg, so the window shows no flash of the other theme while the page loads."""
    return "#161618" if dark else "#F7F6F1"


def add_arguments(ap):
    ap.add_argument("--model", default=os.environ.get("MINUTE_MODEL"), help="GGUF model path (default: auto)")
    ap.add_argument("--engine-dir", default=os.environ.get("MINUTE_ENGINE_DIR", str(DEFAULT_ENGINE)))
    ap.add_argument("--lang", type=lambda s: None if s == "auto" else s, default=os.environ.get("MINUTE_LANG"),
                    help='model language code (e.g. it, en), or "auto"; default: from settings')
