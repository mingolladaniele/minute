"""Get the speech model: minute's own, verified copy, so that it never depends on another app's files.

Handy keeps the same file in the shared Hugging Face cache and deletes it from there when the user removes
the model in Handy. minute uses that file right away when it exists, and copies it instead of downloading.
"""
import contextlib
import errno
import hashlib
import http.client
import shutil
import time
import urllib.error
import urllib.request

from minute import config

CHUNK = 1 << 20
ATTEMPTS = 4  # in a row without receiving anything


class Damaged(OSError):
    pass


def describe(error):
    """Why a download failed, in one plain sentence; "" when only the error itself can tell."""
    if isinstance(error, Damaged):
        return "The downloaded file was damaged."
    if isinstance(error, urllib.error.HTTPError):
        return "The server didn't send the file."
    if isinstance(error, (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException)):
        return "No connection to the server."
    if getattr(error, "errno", None) == errno.ENOSPC:
        return "The disk is full."
    return ""


def fetch(on_progress):
    """Fill config.OWN_MODEL, calling on_progress(done_bytes, total_bytes) while downloading."""
    dest = config.OWN_MODEL
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(".part")
    handy = config.handy_model()
    if not (handy and _copied(handy, dest.with_suffix(".copy"))):
        _download(part, on_progress)
        if not _verified(part):
            part.unlink()  # damaged: resuming it would never work
            raise Damaged("the downloaded file was damaged")
        part.replace(dest)  # only a complete, verified file ever has the final name
    part.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        config.OLD_MODEL.unlink()


def _verified(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == config.MODEL_SHA256


def _copied(source, temp):
    try:
        shutil.copyfile(source, temp)
        if _verified(temp):
            temp.replace(config.OWN_MODEL)
            return True
    except OSError:
        pass  # e.g. deleted in Handy meanwhile: download it
    temp.unlink(missing_ok=True)
    return False


def _download(part, on_progress):
    """Continue from what `part` already has, also across restarts of minute."""
    failures = 0
    on_progress(part.stat().st_size if part.exists() else 0, config.MODEL_SIZE)
    while (done := part.stat().st_size if part.exists() else 0) < config.MODEL_SIZE:
        try:
            _receive(part, done, on_progress)
            error = ConnectionError("the connection was closed")
        except (OSError, http.client.HTTPException) as e:
            error = e
        size = part.stat().st_size if part.exists() else 0
        if size >= config.MODEL_SIZE:
            return
        failures = 0 if size > done else failures + 1
        if failures == ATTEMPTS:
            raise error
        time.sleep(2 ** failures)


def _receive(part, done, on_progress):
    request = urllib.request.Request(config.MODEL_URL, headers={"Range": f"bytes={done}-"})
    with urllib.request.urlopen(request, timeout=60) as r:
        if r.status != 206:
            done = 0  # the server sends the whole file
        with open(part, "ab" if done else "wb") as f:
            while chunk := r.read(CHUNK):
                f.write(chunk)
                done += len(chunk)
                on_progress(done, config.MODEL_SIZE)
