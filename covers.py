"""Cover art for lists, shelves and the Library grid.

Covers are fetched on a small pool of worker threads (never on the Tk thread),
cropped square, rounded and cached at the sizes the window asks for. The
Tk-side PhotoImage is made on the Tk thread when the result is delivered.
"""
import hashlib
import io
import os
import threading
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageTk

import skin
import theme


def square(img):
    """YouTube video thumbs (hqdefault) are 4:3 with black bars: keep the middle square."""
    w, h = img.size
    if abs(w / h - 4 / 3) < 0.05:
        side = int(h * 0.75)
        x0, y0 = (w - side) // 2, (h - side) // 2
        return img.crop((x0, y0, x0 + side, y0 + side))
    if w != h:
        s = min(w, h)
        return img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
    return img


def rounded(img, radius, circle=False):
    """RGBA with rounded corners (or a circle): Tk blends the corners onto any panel colour."""
    img = img.convert("RGBA")
    w, h = img.size
    img.putalpha(skin.round_mask(w, h, w / 2 if circle else radius))
    return img


def radius(size):
    """How round a cover is: small ones a bit more, so every size looks alike."""
    return int(max(4, min(size * 0.15, 9 + size * 0.02)))


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def tile(kind, size):
    """Liked Songs / Downloaded / Up next / placeholder tiles, drawn (no download)."""
    if kind == "liked":
        top, bot = _rgb(theme.ACCENT), _rgb(theme.GOLD)
    elif kind == "saved":
        top, bot = (42, 90, 70), (24, 50, 40)
    elif kind == "queue":
        top, bot = (70, 56, 120), (38, 30, 66)
    else:
        top, bot = _rgb(theme.CARD_HI), _rgb(theme.CARD)
    s = size * 3
    img = Image.new("RGB", (s, s))
    d = ImageDraw.Draw(img)
    for y in range(s):
        t = y / s
        d.line([(0, y), (s, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))
    white = (255, 255, 255)
    c = s / 2
    if kind == "liked":
        import icons
        pts = [(c + x * s * 0.22, c + y * s * 0.22) for x, y in icons._HEART]
        d.polygon(pts, fill=white)
    elif kind == "saved":
        w = s * 0.045
        d.line([(c, s * 0.3), (c, s * 0.62)], fill=white, width=int(w))
        d.line([(c - s * 0.13, s * 0.5), (c, s * 0.63), (c + s * 0.13, s * 0.5)], fill=white, width=int(w))
        d.line([(s * 0.3, s * 0.72), (s * 0.7, s * 0.72)], fill=white, width=int(w))
    elif kind == "queue":
        w = int(s * 0.04)
        for y, x1 in ((0.34, 0.68), (0.46, 0.68), (0.58, 0.5)):
            d.line([(s * 0.3, s * y), (s * x1, s * y)], fill=white, width=w)
        d.polygon([(s * 0.56, s * 0.54), (s * 0.72, s * 0.63), (s * 0.56, s * 0.72)], fill=white)
    else:
        dim = (110, 110, 110)
        d.ellipse((c - s * 0.12, c + s * 0.02, c + s * 0.02, c + s * 0.14), fill=dim)
        d.line([(c + s * 0.01, c + s * 0.08), (c + s * 0.01, c - s * 0.18), (c + s * 0.14, c - s * 0.12)],
               fill=dim, width=int(s * 0.035))
    return img.resize((size, size), Image.LANCZOS)


class Covers:
    """get(url, size, deliver) -> PhotoImage now if cached, else None and
    deliver(photo) later on the Tk thread (through `post`, the app's event queue)."""

    PHOTOS = 900                       # pictures kept ready for Tk
    DISK_CAP = 1500                    # covers kept on disk (~15 KB each)

    def __init__(self, post, workers=4, disk=None):
        self.post = post
        # Covers already seen load from disk on the next start instead of the network.
        self.disk = disk
        if disk:
            try:
                os.makedirs(disk, exist_ok=True)
            except OSError:
                self.disk = None
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="covers")
        self.src = OrderedDict()       # url -> PIL image (square, ~240 px)
        self.photos = OrderedDict()    # (key, size, shape) -> PhotoImage
        self.waiting = {}              # url -> [callbacks]
        self.lock = threading.Lock()
        self.color = {}                # url -> backdrop colour for headers

    def _keep(self, d, k, v, cap):
        d[k] = v
        d.move_to_end(k)
        while len(d) > cap:
            d.popitem(last=False)

    def _path(self, url):
        return os.path.join(self.disk, hashlib.sha1(url.encode("utf-8", "replace")).hexdigest() + ".jpg")

    def _fetch(self, url):
        path = self._path(url) if self.disk and not url.startswith("file:") else None
        if path and os.path.exists(path):
            try:
                img = Image.open(path)
                img.load()
                try:
                    os.utime(path)  # a hit counts as use, so prune() drops the least used
                except OSError:
                    pass
                return img.convert("RGB")
            except Exception:
                pass
        with urllib.request.urlopen(url, timeout=10) as r:
            data = r.read()
        img = square(Image.open(io.BytesIO(data)).convert("RGB"))
        img.thumbnail((256, 256), Image.LANCZOS)
        if path:
            try:
                tmp = path + ".part"
                img.save(tmp, "JPEG", quality=88)
                os.replace(tmp, path)
            except OSError:
                pass
        return img

    def on_disk(self, urls):
        """The first of these covers that is already on disk, or None. Never the network."""
        for u in urls if self.disk else ():
            try:
                with Image.open(self._path(u)) as img:
                    return img.convert("RGB")
            except (OSError, ValueError):
                continue
        return None

    def prune(self):
        """Keep the disk cache to the DISK_CAP most recently used covers (run in the background)."""
        if not self.disk:
            return
        try:
            files = [os.path.join(self.disk, f) for f in os.listdir(self.disk) if f.endswith(".jpg")]
            if len(files) <= self.DISK_CAP:
                return
            files.sort(key=lambda f: os.path.getmtime(f))
            for f in files[:len(files) - self.DISK_CAP]:
                os.remove(f)
        except OSError:
            pass

    def source(self, url, then):
        """then(PIL image or None) on the Tk thread."""
        with self.lock:
            if url in self.src:
                img = self.src[url]
                return self.post(then, (img,))
            if url in self.waiting:
                self.waiting[url].append(then)
                return
            self.waiting[url] = [then]

        def work():
            try:
                img = self._fetch(url)
            except Exception:
                img = None
            with self.lock:
                if img is not None:
                    self._keep(self.src, url, img, 400)
                cbs = self.waiting.pop(url, [])
            for cb in cbs:
                self.post(cb, (img,))
        self.pool.submit(work)

    @staticmethod
    def _cut(im, shape, bg):
        """Rounded, as a Tk picture. bg: the colour behind it, painted into the corners
        (Tk draws a picture with soft see-through edges several times slower)."""
        im = rounded(im, radius(im.size[0]), circle=shape == "circle")
        if bg:
            flat = Image.new("RGB", im.size, bg)
            flat.paste(im, (0, 0), im)
            im = flat
        return ImageTk.PhotoImage(im)

    def _have(self, url):
        return self.src.get(url)

    def get(self, url, size, deliver, shape="round", bg=None):
        if not url:
            return None
        key = (url, size, shape, bg)
        if key in self.photos:
            self.photos.move_to_end(key)
            return self.photos[key]

        def make(img):
            ph = self._cut(img.resize((size, size), Image.LANCZOS), shape, bg)
            self._keep(self.photos, key, ph, self.PHOTOS)
            return ph
        img = self._have(url)
        if img is not None:
            return make(img)
        self.source(url, lambda im: im is not None and deliver(make(im)))
        return None

    def mosaic(self, urls, size, deliver, key=None, bg=None):
        """2x2 of the first four different covers (one cover if fewer than four)."""
        urls = [u for u in dict.fromkeys(u for u in urls if u)][:4]
        if not urls:
            return None
        if len(urls) < 4:
            return self.get(urls[0], size, deliver, bg=bg)
        k = (key, tuple(urls), size, "mosaic", bg)     # other songs, another mosaic
        if k in self.photos:
            self.photos.move_to_end(k)
            return self.photos[k]

        def make(got):
            half = size // 2
            canvas = Image.new("RGB", (size, size), _rgb(theme.CARD))
            for i, uu in enumerate(urls):
                im = got.get(uu)
                if im is not None:
                    canvas.paste(im.resize((half, half), Image.LANCZOS), ((i % 2) * half, (i // 2) * half))
            ph = self._cut(canvas, "round", bg)
            if all(got.get(u) is not None for u in urls):   # one with holes is tried again
                self._keep(self.photos, k, ph, self.PHOTOS)
            return ph
        got = {u: self._have(u) for u in urls}
        if all(im is not None for im in got.values()):
            return make(got)
        got = {}

        def one(u, img):
            got[u] = img
            if len(got) == 4:
                deliver(make(got))
        for u in urls:
            self.source(u, lambda img, u=u: one(u, img))
        return None

    def tile(self, kind, size, shape="round", bg=None):
        k = ("tile:" + kind, size, shape, bg)
        if k not in self.photos:
            self._keep(self.photos, k, self._cut(tile(kind, size), shape, bg), self.PHOTOS)
        return self.photos[k]

    def backdrop(self, url, then):
        """then('#rrggbb') with the cover's colour made safe behind white text."""
        if url in self.color:
            return then(self.color[url])

        def got(img):
            if img is None:
                return
            c = theme.for_backdrop(theme.vivid(img))
            self.color[url] = c
            then(c)
        self.source(url, got)
