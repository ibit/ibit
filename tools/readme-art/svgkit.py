#!/usr/bin/env python3
"""svgkit: exact, font-independent SVG text for GitHub READMEs.

Text is shaped with HarfBuzz (kerning, ligatures) and converted to outline <path>s with
fontTools, so an SVG renders identically on every device: no system-font fallback, no
overflow surprises. Put the words in the <img alt>, since outlined text is not text.

Python (from this directory, after ./fonts.sh):
    from svgkit import Font, families
    f = Font("Instrument Serif", 400)         # family as listed by families(); weight 100..900; italic=False
    d, m = f.path("Hello", size=64, x=0, y=100, tracking=-1, anchor="start")
    svg = f'<path d="{d}" fill="#111"/>'      # m: x0, x1, width, bbox(xmin,ymin,xmax,ymax), ascent, descent, cap, xheight
    w = f.measure("Hello", 64, tracking=-1)   # advance width in px
    for ch, d, x, adv in f.glyph_paths("Hello", 64, 0, 100): ...   # per-glyph, for staggered animation
    d, m = Font("Shippori Mincho", 700).vpath("残心", size=80, x=500, y=40)  # vertical CJK: x = centre line, y = top
    lines = f.wrap("long text ...", size=28, max_width=900)         # greedy word wrap using real metrics
    size = f.fit("Headline", max_width=1000, max_size=120)          # largest size that fits

CLI:
    python3 svgkit.py list
    python3 svgkit.py measure "Instrument Serif" 400 64 "ibit" [tracking]
"""
import os
import re
import sys

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

KIT = os.path.dirname(os.path.abspath(__file__))
TTF_DIR = os.path.join(KIT, "fonts")  # filled by ./fonts.sh

_FAMILY_NAMES = {
    "Inter": "Inter",
    "SpaceGrotesk": "Space Grotesk",
    "JetBrainsMono": "JetBrains Mono",
    "InstrumentSerif": "Instrument Serif",
    "CormorantGaramond": "Cormorant Garamond",
    "ShipporiMincho": "Shippori Mincho",
    "NotoSansJP": "Noto Sans JP",
    "BricolageGrotesque": "Bricolage Grotesque",
    "ZenOldMincho": "Zen Old Mincho",
}


def _num(v):
    s = ("%.1f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _index():
    idx = {}
    if not os.path.isdir(TTF_DIR):
        return idx  # Font() then raises and names what is missing; run ./fonts.sh
    for fn in sorted(os.listdir(TTF_DIR)):
        m = re.match(r"([A-Za-z]+)_(\d{3})[A-Za-z]+(_Italic)?\.ttf$", fn)
        if not m:
            continue
        fam = _FAMILY_NAMES.get(m.group(1), m.group(1))
        idx[(fam.lower(), int(m.group(2)), bool(m.group(3)))] = os.path.join(TTF_DIR, fn)
    return idx


_IDX = _index()


def families():
    """{family: sorted list of (weight, italic)}"""
    out = {}
    for (fam, w, it), _ in _IDX.items():
        name = next(v for v in _FAMILY_NAMES.values() if v.lower() == fam) if fam in [v.lower() for v in _FAMILY_NAMES.values()] else fam
        out.setdefault(name, []).append((w, it))
    return {k: sorted(v) for k, v in sorted(out.items())}


class Font:
    _cache = {}

    def __new__(cls, family, weight=400, italic=False):
        key = (family.lower(), int(weight), bool(italic))
        if key not in cls._cache:
            if key not in _IDX:
                raise KeyError("font not available: %r (run ./fonts.sh). Available: %r" % (key, families()))
            obj = super().__new__(cls)
            obj._load(_IDX[key])
            cls._cache[key] = obj
        return cls._cache[key]

    def _load(self, path):
        self.file = path
        self.tt = TTFont(path)
        self.gs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.cmap = self.tt.getBestCmap()
        self.upem = self.tt["head"].unitsPerEm
        os2 = self.tt["OS/2"]
        self.ascender = os2.sTypoAscender / self.upem
        self.descender = os2.sTypoDescender / self.upem
        self.cap = (getattr(os2, "sCapHeight", 0) or 0.7 * self.upem) / self.upem
        self.xheight = (getattr(os2, "sxHeight", 0) or 0.5 * self.upem) / self.upem
        self.hbfont = hb.Font(hb.Face(hb.Blob.from_file_path(path)))

    # ------------------------------------------------------------------ shaping
    def missing(self, text):
        return sorted({c for c in text if not c.isspace() and ord(c) not in self.cmap})

    def _check(self, text):
        miss = self.missing(text)
        if miss:
            raise ValueError("glyphs missing in %s: %r" % (os.path.basename(self.file), miss))

    def _shape(self, text, features=None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        feats = {"kern": True, "liga": True, "calt": True}
        if features:
            feats.update(features)
        hb.shape(self.hbfont, buf, feats)
        return buf.glyph_infos, buf.glyph_positions

    def measure(self, text, size, tracking=0.0, features=None):
        if not text:
            return 0.0
        infos, pos = self._shape(text, features)
        s = size / self.upem
        return sum(p.x_advance for p in pos) * s + tracking * max(len(infos) - 1, 0)

    def fit(self, text, max_width, max_size, tracking_em=0.0, min_size=6, features=None):
        lo, hi = float(min_size), float(max_size)
        for _ in range(30):
            mid = (lo + hi) / 2
            if self.measure(text, mid, tracking_em * mid, features) <= max_width:
                lo = mid
            else:
                hi = mid
        return round(lo, 2)

    def wrap(self, text, size, max_width, tracking=0.0, features=None):
        words, lines, cur = text.split(), [], ""
        for w in words:
            cand = (cur + " " + w).strip()
            if cur and self.measure(cand, size, tracking, features) > max_width:
                lines.append(cur)
                cur = w
            else:
                cur = cand
        if cur:
            lines.append(cur)
        return lines

    # ------------------------------------------------------------------ drawing
    def _draw(self, gname, pen, bpen, s, gx, gy):
        t = (s, 0, 0, -s, gx, gy)
        self.gs[gname].draw(TransformPen(pen, t))
        if bpen is not None:
            self.gs[gname].draw(TransformPen(bpen, t))

    def path(self, text, size, x=0.0, y=0.0, tracking=0.0, anchor="start", features=None):
        """One <path d> for the whole run. y is the baseline. Returns (d, metrics)."""
        self._check(text)
        infos, pos = self._shape(text, features)
        s = size / self.upem
        width = self.measure(text, size, tracking, features)
        x0 = x - (width if anchor == "end" else width / 2 if anchor == "middle" else 0)
        pen = SVGPathPen(self.gs, ntos=_num)
        bpen = BoundsPen(self.gs)
        cx = x0
        for info, p in zip(infos, pos):
            self._draw(self.order[info.codepoint], pen, bpen, s, cx + p.x_offset * s, y - p.y_offset * s)
            cx += p.x_advance * s + tracking
        return pen.getCommands(), dict(
            x0=x0, x1=x0 + width, width=width, bbox=bpen.bounds,
            ascent=self.ascender * size, descent=self.descender * size,
            cap=self.cap * size, xheight=self.xheight * size,
        )

    def glyph_paths(self, text, size, x=0.0, y=0.0, tracking=0.0, anchor="start", features=None):
        """Per-glyph paths: [(chars, d, x_start, advance)], for staggered animation."""
        self._check(text)
        infos, pos = self._shape(text, features)
        s = size / self.upem
        width = self.measure(text, size, tracking, features)
        x0 = x - (width if anchor == "end" else width / 2 if anchor == "middle" else 0)
        clusters = [i.cluster for i in infos] + [len(text)]
        out, cx = [], x0
        for k, (info, p) in enumerate(zip(infos, pos)):
            pen = SVGPathPen(self.gs, ntos=_num)
            self._draw(self.order[info.codepoint], pen, None, s, cx + p.x_offset * s, y - p.y_offset * s)
            nxt = min([c for c in clusters[k + 1:] if c > info.cluster] or [len(text)])
            adv = p.x_advance * s
            out.append((text[info.cluster:nxt], pen.getCommands(), cx, adv))
            cx += adv + tracking
        return out

    def vpath(self, text, size, x=0.0, y=0.0, gap=0.0):
        """Vertical (top-to-bottom) CJK run. x is the centre line, y the top of the first em box.
        Uses the font's vertical alternates (vert/vrt2) so punctuation sits correctly."""
        self._check(text)
        s = size / self.upem
        pen = SVGPathPen(self.gs, ntos=_num)
        bpen = BoundsPen(self.gs)
        top = y
        base_off = 0.88 * size  # ideographic em box: baseline ~0.88em below its top
        for ch in text:
            if ch.isspace():
                top += size * 0.5 + gap
                continue
            infos, pos = self._shape(ch, {"vert": True, "vrt2": True})
            for info, p in zip(infos, pos):
                adv = p.x_advance * s
                self._draw(self.order[info.codepoint], pen, bpen, s, x - adv / 2, top + base_off)
            top += size + gap
        height = top - y - gap
        return pen.getCommands(), dict(top=y, bottom=y + height, height=height, bbox=bpen.bounds)


def _cli(argv):
    if len(argv) >= 2 and argv[1] == "list":
        for fam, ws in families().items():
            print(fam, ", ".join("%d%s" % (w, "i" if it else "") for w, it in ws))
        return 0
    if len(argv) >= 6 and argv[1] == "measure":
        fam, w, size, text = argv[2], int(argv[3]), float(argv[4]), argv[5]
        tr = float(argv[6]) if len(argv) > 6 else 0.0
        print("%.2f" % Font(fam, w).measure(text, size, tr))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(_cli(sys.argv))
