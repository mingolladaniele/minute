import hashlib
import http.server
import re
import threading
import urllib.error

import pytest

from minute import config, model

DATA = bytes(range(256)) * 20000


class Server(http.server.BaseHTTPRequestHandler):
    drop_after = []  # for each request, how many bytes to send before cutting the connection
    ranges = []
    body = DATA

    def do_GET(self):
        start = int(re.match(r"bytes=(\d+)-", self.headers["Range"])[1])
        Server.ranges.append(start)
        data = Server.body[start:]
        self.send_response(206)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data[:Server.drop_after.pop(0)] if Server.drop_after else data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(tmp_path, monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Server.drop_after, Server.ranges, Server.body = [], [], DATA
    monkeypatch.setattr(config, "MODEL_URL", f"http://127.0.0.1:{srv.server_port}/model")
    monkeypatch.setattr(config, "MODEL_SIZE", len(DATA))
    monkeypatch.setattr(config, "MODEL_SHA256", hashlib.sha256(DATA).hexdigest())
    monkeypatch.setattr(config, "OWN_MODEL", tmp_path / "models" / "model.gguf")
    monkeypatch.setattr(config, "OLD_MODEL", tmp_path / "models" / "old.gguf")
    monkeypatch.setattr(config, "handy_model", lambda: None)
    monkeypatch.setattr(model.time, "sleep", lambda s: None)
    yield Server
    srv.shutdown()


def fetch():
    progress = []
    model.fetch(lambda done, total: progress.append((done, total)))
    return progress


def files():
    return [p.name for p in config.OWN_MODEL.parent.iterdir()]


def test_downloads_and_removes_the_old_model(server):
    config.OLD_MODEL.parent.mkdir()
    config.OLD_MODEL.write_bytes(b"old")
    assert fetch()[-1] == (len(DATA), len(DATA))
    assert config.find_model().read_bytes() == DATA
    assert files() == ["model.gguf"]


def test_a_dropped_connection_continues_where_it_stopped(server):
    server.drop_after = [1000, 2000000]
    fetch()
    assert server.ranges == [0, 1000, 2001000]
    assert config.OWN_MODEL.read_bytes() == DATA


def test_a_download_left_halfway_continues_at_the_next_start(server):
    server.drop_after = [3000] + [0] * model.ATTEMPTS
    with pytest.raises(OSError):
        fetch()
    assert config.find_model() is None
    server.ranges.clear()
    fetch()
    assert server.ranges == [3000]
    assert config.OWN_MODEL.read_bytes() == DATA


def test_progress_starts_before_anything_arrives(server):
    server.drop_after = [3000] + [0] * model.ATTEMPTS
    with pytest.raises(OSError):
        fetch()
    assert fetch()[0] == (3000, len(DATA))


@pytest.mark.parametrize("error, reason", [
    (urllib.error.URLError(OSError(11001, "getaddrinfo failed")), "No connection to the server."),
    (TimeoutError("timed out"), "No connection to the server."),
    (urllib.error.HTTPError("https://x", 503, "Unavailable", None, None), "The server didn't send the file."),
    (OSError(28, "No space left on device"), "The disk is full."),
    (PermissionError(13, "Permission denied"), ""),
])
def test_errors_in_plain_words(error, reason):
    assert model.describe(error) == reason


def test_a_cut_connection_and_a_damaged_file_in_plain_words(server):
    server.drop_after = [0] * model.ATTEMPTS
    with pytest.raises(OSError) as cut:
        fetch()
    server.body = DATA[:-1] + b"x"
    with pytest.raises(OSError) as damaged:
        fetch()
    assert model.describe(cut.value) == "No connection to the server."
    assert model.describe(damaged.value) == "The downloaded file was damaged."


def test_a_damaged_download_is_refused_then_starts_over(server):
    server.body = DATA[:-1] + b"x"
    with pytest.raises(OSError, match="damaged"):
        fetch()
    assert files() == []
    server.body = DATA
    fetch()
    assert config.OWN_MODEL.read_bytes() == DATA


def test_handys_file_is_copied_not_downloaded(server, tmp_path, monkeypatch):
    handy = tmp_path / "handy.gguf"
    handy.write_bytes(DATA)
    monkeypatch.setattr(config, "handy_model", lambda: handy)
    assert config.find_model() == handy
    fetch()
    assert server.ranges == [] and handy.exists()
    handy.unlink()  # the user removes the model in Handy
    monkeypatch.setattr(config, "handy_model", lambda: None)
    assert config.find_model() == config.OWN_MODEL


def test_a_damaged_handy_file_is_not_used(server, tmp_path, monkeypatch):
    handy = tmp_path / "handy.gguf"
    handy.write_bytes(b"x" * len(DATA))
    monkeypatch.setattr(config, "handy_model", lambda: handy)
    fetch()
    assert config.OWN_MODEL.read_bytes() == DATA


def test_a_handy_file_deleted_or_unfinished_is_not_found(tmp_path, monkeypatch):
    monkeypatch.setattr(config.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(config, "MODEL_SIZE", 10)
    snapshot = tmp_path / ".cache/huggingface/hub" / "models--handy-computer--cohere-transcribe-2.0-nano-gguf"
    snapshot = snapshot / "snapshots" / "abc"
    snapshot.mkdir(parents=True)
    assert config.handy_model() is None
    (snapshot / config.MODEL_FILE).write_bytes(b"x" * 9)
    assert config.handy_model() is None
    (snapshot / config.MODEL_FILE).write_bytes(b"x" * 10)
    assert config.handy_model() == snapshot / config.MODEL_FILE
