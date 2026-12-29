"""Many web viewers at once: one sender for every stream, compressed once, nobody holds up anyone else."""
import io
import json
import socket
import time
import zlib

import pytest

from formulazero.web.cast import SOUND_BACKLOG
from formulazero.web.hub import Hub
from formulazero.web.server import GUEST_LIMITS, WebServer, _Answers


@pytest.fixture
def site():
    hub = Hub()
    hub.trust_loopback = True
    web = WebServer(hub, port=0, host="127.0.0.1").start(quiet=True)
    yield hub, web.port
    web.stop()


def _open(port, path, gzip=True):
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\n{'Accept-Encoding: gzip' if gzip else 'X: y'}\r\n\r\n".encode())
    f = s.makefile("rb")
    head = []
    while (line := f.readline().strip()):
        head.append(line.decode().lower())
    return s, f, head


class _Reader:
    def __init__(self, f, packed):
        self.f, self.z, self.buf = f, zlib.decompressobj(31) if packed else None, b""

    def message(self):
        while b"\n\n" not in self.buf:
            d = self.f.read1(4096)
            assert d, "stream ended"
            self.buf += self.z.decompress(d) if self.z else d
        m, self.buf = self.buf.split(b"\n\n", 1)
        return m.decode()


def _until(r, text):
    for _ in range(50):
        if text in r.message():
            return
    raise AssertionError(text)


def test_everyone_gets_every_stream_packed_or_plain(site):
    hub, port = site
    hub.publish({"n": 1})
    early, eh = _open(port, "/api/live/stream")[1:]
    plain, ph = _open(port, "/api/live/stream?plain=1")[1:]
    assert "content-encoding: gzip" in eh and "content-encoding: gzip" not in ph
    a, b = _Reader(early, True), _Reader(plain, False)
    _until(a, '{"n":1}'), _until(b, '{"n":1}')
    hub.publish({"n": 2})
    _until(a, '{"n":2}'), _until(b, '{"n":2}')
    late = _Reader(_open(port, "/api/live/stream")[1], True)      # joins the same packed stream part-way
    _until(late, '{"n":2}')
    hub.publish({"n": 3})
    for r in (a, b, late):
        _until(r, '{"n":3}')


def test_a_stalled_viewer_holds_nobody_up_and_skips_to_the_newest(site):
    hub, port = site
    stuck = _Reader(_open(port, "/api/live/stream", gzip=False)[1], False)
    good = _Reader(_open(port, "/api/live/stream")[1], True)
    big = "x" * 400_000
    t = time.monotonic()
    for n in range(30):
        hub.publish({"n": n, "pad": big})
        _until(good, f'"n":{n},')
    assert time.monotonic() - t < 5
    got = 0
    while '"n":29,' not in stuck.message():
        got += 1
    assert got < 28                          # it missed some, and still ended on the latest


def test_sound_reaches_five_listeners_and_places_come_back(site):
    hub, port = site
    assert min(GUEST_LIMITS.values()) >= 10
    hub.audio.available = True
    ls = [_open(port, "/api/view/audio")[:2] for _ in range(5)]
    for _, f in ls:
        assert json.loads(f.read(64))["channels"] == 2
    assert hub.audio.listening()
    for k in range(3):
        hub.audio.publish(bytes([k]) * 1000)
        for _, f in ls:
            assert f.read(1000) == bytes([k]) * 1000
    for s, f in ls:
        f.close(), s.close()
    end = time.monotonic() + 5
    while hub.audio.listening() and time.monotonic() < end:
        hub.audio.publish(b"z" * 1000)
        time.sleep(0.02)
    assert not hub.audio.listening()
    assert SOUND_BACKLOG * 0.05 <= 0.5


def test_png_matches_the_picture():
    pygame = pytest.importorskip("pygame")
    from formulazero.web.png import png_bytes
    for flags in (0, pygame.SRCALPHA):
        s = pygame.Surface((37, 41), flags, 32)
        for x in range(37):
            for y in range(41):
                s.set_at((x, y), (x * 6, y * 5, 90, (x * y) % 256 if flags else 255))
        back = pygame.image.load(io.BytesIO(png_bytes(s)))
        assert pygame.image.tobytes(back, "RGBA") == pygame.image.tobytes(s, "RGBA")


def test_view_pictures(site):
    pygame = pytest.importorskip("pygame")
    from formulazero.web.hub import ViewAssets
    mk = lambda *a: pygame.Surface(a, pygame.SRCALPHA)
    a = ViewAssets("k", 4.0, mk(64, 48), None, {1: mk(5, 3), 2: mk(5, 3)}, [mk(5, 3)])
    m = a.meta()
    assert set(m["data"]) == {"car1", "car2", "sc0"} and m["data"]["car1"].startswith("data:image/png;base64,")
    first = a.png("track")
    assert first[:4] == b"\x89PNG" and a.png("track") is first and a.png("nope") is None
    a.add("rp1", mk(8, 8))
    a.add("rp2", mk(8, 8))
    assert a.png("rp1") is None and a.png("rp2") and "rp1" not in a.meta()["sizes"]


def test_answers_are_kept_until_a_file_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.sim.entities import save_custom
    ans, made = _Answers(), []
    make = lambda: made.append(1) or {"n": len(made)}
    assert ans.get("a", make) == ans.get("a", make) == b'{"n":1}'
    save_custom({"season_name": "Party"})
    assert ans.get("a", make) == b'{"n":2}'


def test_building_is_announced_before_a_race_is_set_up(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.web.headless import Runner
    hub = Hub()
    seen = []
    publish = hub.live.publish
    hub.live.publish = lambda s: (seen.append(json.loads(s)), publish(s))
    r = Runner(hub)
    r.handle(dict(cmd="start", track="harbour", laps=2, seed=1, grid="pace"))
    assert seen == [dict(phase="building", doing="Forming the grid", track=dict(id="harbour", name=r.race.track.name))]
    hub.publish(r.snap())
    assert seen[-1]["rows"] and seen[-1]["phase"] == "grid"
