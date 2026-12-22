"""Download the prebuilt transcribe.cpp native library (Windows, Vulkan) into vendor/."""
import io
import json
import tarfile
import urllib.request
from pathlib import Path

VERSION = "0.6.0"
URL = (
    f"https://github.com/handy-computer/transcribe.cpp/releases/download/v{VERSION}/"
    f"transcribe-native-{VERSION}-windows-x86_64-cpu-vulkan.tar.gz"
)
VENDOR = Path(__file__).resolve().parent.parent / "vendor"

CONTRACT = VENDOR / "transcribe-native-windows-x86_64-cpu-vulkan" / "contract.json"


def fetched_version():
    try:
        return json.loads(CONTRACT.read_text(encoding="utf-8"))["version"]
    except OSError:
        return None


if __name__ == "__main__" and fetched_version() != VERSION:
    VENDOR.mkdir(exist_ok=True)
    print(f"downloading {URL}")
    data = urllib.request.urlopen(URL).read()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        tar.extractall(VENDOR, filter="data")
    print(f"extracted to {VENDOR}")
