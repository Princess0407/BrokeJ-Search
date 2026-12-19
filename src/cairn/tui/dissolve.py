"""Python port of the "dissolve" ASCII animation from https://ascii.rest/dissolve/.

Original TypeScript source and algorithm (c) its author, MIT licensed:
a word in smooth stroked capitals crumbles letter by letter, its dust
sinking out of each letter, while the next word's dust gathers onto its
strokes. This is a line-for-line port of that algorithm's constants,
`hash`/`ease`/`seg` math, glyph baking, and per-frame dust simulation —
not a different effect. Ported for Cairn's startup sequence
(`CAIRN` -> `YOUR NEXT FOOTHOLD`) and theme-transition animations, with
no runtime dependency on Node.js or the original npm package.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

# Capitals as polylines in a 4 by 6 box, y down. (Verbatim from dissolve.ts.)
STROKES: dict[str, list[list[float]]] = {
    "A": [[0, 6, 1.6, 0, 2.4, 0, 4, 6], [0.7, 4, 3.3, 4]],
    "B": [[0, 0, 0, 6, 3, 6, 4, 5, 4, 4, 3, 3, 0, 3], [0, 0, 2.5, 0, 3.5, 1, 3.5, 2, 2.5, 3]],
    "C": [[4, 1, 3, 0, 1, 0, 0, 1, 0, 5, 1, 6, 3, 6, 4, 5]],
    "D": [[0, 0, 0, 6, 2.5, 6, 4, 4.5, 4, 1.5, 2.5, 0, 0, 0]],
    "E": [[4, 0, 0, 0, 0, 6, 4, 6], [0, 3, 3, 3]],
    "F": [[4, 0, 0, 0, 0, 6], [0, 3, 3, 3]],
    "G": [[4, 1, 3, 0, 1, 0, 0, 1, 0, 5, 1, 6, 3, 6, 4, 5, 4, 3, 2, 3]],
    "H": [[0, 0, 0, 6], [4, 0, 4, 6], [0, 3, 4, 3]],
    "I": [[1, 0, 3, 0], [2, 0, 2, 6], [1, 6, 3, 6]],
    "J": [[1.5, 0, 4, 0], [3, 0, 3, 5, 2, 6, 1, 6, 0, 5]],
    "K": [[0, 0, 0, 6], [4, 0, 0, 3.6], [1.5, 2.25, 4, 6]],
    "L": [[0, 0, 0, 6, 4, 6]],
    "M": [[0, 6, 0, 0, 2, 3.5, 4, 0, 4, 6]],
    "N": [[0, 6, 0, 0, 4, 6, 4, 0]],
    "O": [[1, 0, 3, 0, 4, 1, 4, 5, 3, 6, 1, 6, 0, 5, 0, 1, 1, 0]],
    "P": [[0, 6, 0, 0, 3, 0, 4, 1, 4, 2, 3, 3, 0, 3]],
    "Q": [[1, 0, 3, 0, 4, 1, 4, 5, 3, 6, 1, 6, 0, 5, 0, 1, 1, 0], [2.4, 4.4, 4, 6.2]],
    "R": [[0, 6, 0, 0, 3, 0, 4, 1, 4, 2, 3, 3, 0, 3], [2.2, 3, 4, 6]],
    "S": [[4, 1, 3, 0, 1, 0, 0, 1, 0, 2, 1, 3, 3, 3, 4, 4, 4, 5, 3, 6, 1, 6, 0, 5]],
    "T": [[0, 0, 4, 0], [2, 0, 2, 6]],
    "U": [[0, 0, 0, 5, 1, 6, 3, 6, 4, 5, 4, 0]],
    "V": [[0, 0, 2, 6, 4, 0]],
    "W": [[0, 0, 1, 6, 2, 2, 3, 6, 4, 0]],
    "X": [[0, 0, 4, 6], [4, 0, 0, 6]],
    "Y": [[0, 0, 2, 3], [4, 0, 2, 3, 2, 6]],
    "Z": [[0, 0, 4, 0, 0, 6, 4, 6]],
    "0": [[1, 0, 2, 0, 3, 1, 3, 5, 2, 6, 1, 6, 0, 5, 0, 1, 1, 0]],
    "1": [[0.5, 1, 1.5, 0, 1.5, 6], [0.5, 6, 2.5, 6]],
    "2": [[0, 1, 1, 0, 3, 0, 4, 1, 4, 2, 0, 6, 4, 6]],
    "3": [[0, 1, 1, 0, 3, 0, 4, 1, 4, 2, 3, 3, 1.5, 3], [3, 3, 4, 4, 4, 5, 3, 6, 1, 6, 0, 5]],
    "4": [[3, 6, 3, 0, 0, 4, 4, 4]],
    "5": [[4, 0, 0, 0, 0, 3, 3, 3, 4, 4, 4, 5, 3, 6, 0, 6]],
    "6": [[3.5, 0, 1.5, 0, 0, 1.5, 0, 5, 1, 6, 3, 6, 4, 5, 4, 4, 3, 3, 1, 3, 0, 4]],
    "7": [[0, 0, 4, 0, 1.5, 6]],
    "8": [
        [
            1,
            3,
            0,
            2,
            0,
            1,
            1,
            0,
            3,
            0,
            4,
            1,
            4,
            2,
            3,
            3,
            1,
            3,
            0,
            4,
            0,
            5,
            1,
            6,
            3,
            6,
            4,
            5,
            4,
            4,
            3,
            3,
        ]
    ],
    "9": [[0.5, 6, 2.5, 6, 4, 4.5, 4, 1, 3, 0, 1, 0, 0, 1, 0, 2, 1, 3, 4, 3]],
    ".": [[2, 6, 2, 6]],
    ",": [[2, 5.6, 1.5, 7]],
    "!": [[2, 0, 2, 4], [2, 6, 2, 6]],
    "?": [[0, 1, 1, 0, 3, 0, 4, 1, 4, 2, 2, 3.5, 2, 4.2], [2, 6, 2, 6]],
    "'": [[2, 0, 2, 1.5]],
    "-": [[1, 3, 3, 3]],
}

RAMP = " .·░▒▓█"
HOLD, TRANS = 1.6, 2.6  # seconds each word rests, and the change to the next
STAGGER, JITTER = 0.2, 0.22  # letter by letter, and cell by cell within one
ERODE, FADE, LATER = 0.3, 0.5, 1  # a cell wearing away / filling in, the new word's lag
R, RD = 0.5, 0.6  # stroke radius, a little more on slanted strokes so they hold their weight
GAP = 4  # columns from one letter's last stroke to the next one's first

_MASK32 = 0xFFFFFFFF
_DEFAULT_COLS, _DEFAULT_ROWS, _DEFAULT_FPS = 64, 13, 20


def _imul(a: int, b: int) -> int:
    return ((a & _MASK32) * (b & _MASK32)) & _MASK32


def _hash(a: int, b: int) -> float:
    h = (_imul(a, 374761393) + _imul(b, 668265263)) & _MASK32
    h = _imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & _MASK32) / 4294967296


def _ease(x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    return x * x * (3 - 2 * x)


def _js_round(x: float) -> int:
    """Math.round: rounds half towards +Infinity, unlike Python's round()."""
    return math.floor(x + 0.5)


def _seg(x: float, y: float, ax: float, ay: float, bx: float, by: float) -> float:
    """Distance from (x, y) to the segment a-b, less the stroke's radius."""
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    k = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length)) if length else 0.0
    return math.hypot(x - ax - k * dx, y - ay - k * dy) - (RD if dx and dy else R)


def _glyph(ch: str) -> list[list[float]]:
    if ch in STROKES:
        return STROKES[ch]
    if ch == " ":
        return []
    return STROKES["?"]


def _span(g: list[list[float]]) -> tuple[float, float]:
    xs = [p[i] for p in g for i in range(0, len(p), 2)]
    return (min(xs), max(xs)) if xs else (0.0, 2.0)


def _wide(word: Sequence[str], unit: float) -> float:
    total = 0.0
    gap = max(2, _js_round(GAP * unit))
    for ch in word:
        lo, hi = _span(_glyph(ch))
        total += _js_round(2 * unit * (hi - lo)) + gap
    return total - gap + 4 * unit * R


def _choose_unit(words: Sequence[Sequence[str]], cols: int, rows: int) -> float:
    unit = min(1.0, (rows - 2) / (6 + 2 * R))
    while unit > 0.3 and max(_wide(w, unit) for w in words) > cols - 4:
        unit -= 0.02
    return unit


def fits_at_width(
    words: Sequence[str], cols: int = _DEFAULT_COLS, rows: int = _DEFAULT_ROWS
) -> bool:
    """Whether every word in `words` renders legibly (unit >= 0.3 without
    overflow) at this terminal size. Used to choose the graceful fallback
    sequence (shorter segments, then plain text) on narrow terminals."""
    glyph_words = [list(w.upper()) for w in words]
    unit = _choose_unit(glyph_words, cols, rows)
    return unit > 0.3 or max(_wide(w, unit) for w in glyph_words) <= cols - 4


@dataclass
class _Baked:
    cover: list[float]
    slot: list[int]


@dataclass
class Dissolve:
    """A baked dissolve animation. Call `frame(t)` for the ASCII text at
    time `t` seconds; `period` is the full loop length in seconds."""

    cols: int
    rows: int
    fps: int
    words: list[str]
    period: float = field(init=False)
    _baked: list[_Baked] = field(init=False)

    def __post_init__(self) -> None:
        glyph_words = [list(w.upper()) for w in self.words]
        unit = _choose_unit(glyph_words, self.cols, self.rows)
        gap = max(2, _js_round(GAP * unit))
        self._baked = [self._bake(w, unit, gap) for w in glyph_words]
        self.period = len(self.words) * (HOLD + TRANS)

    def _bake(self, word: list[str], unit: float, gap: int) -> _Baked:
        cols, rows = self.cols, self.rows
        cover = [0.0] * (cols * rows)
        slot = [0] * cols
        y0 = rows / 2 - 3 * unit
        pen = _js_round((cols - _wide(word, unit)) / 2 + 2 * unit * R)
        centres: list[float] = []
        for ch in word:
            g = _glyph(ch)
            lo, hi = _span(g)
            width = _js_round(2 * unit * (hi - lo))
            centres.append(pen + width / 2)
            for r in range(rows):
                for c in range(max(0, pen - 3), min(cols, pen + width + 3)):
                    hit = 0
                    for j in range(3):
                        for i in range(3):
                            gx = lo + (c + (i + 0.5) / 3 - pen) / (2 * unit)
                            gy = (r + (j + 0.5) / 3 - y0) / unit
                            d = 9.0
                            for p in g:
                                for k in range(0, len(p) - 3, 2):
                                    d = min(d, _seg(gx, gy, p[k], p[k + 1], p[k + 2], p[k + 3]))
                            if d <= 0:
                                hit += 1
                    idx = r * cols + c
                    cover[idx] = max(cover[idx], hit / 9)
            pen += width + gap
        if centres:
            for c in range(cols):
                best = 0
                for i, x in enumerate(centres):
                    if abs(x - c) < abs(centres[best] - c):
                        best = i
                slot[c] = best
        return _Baked(cover, slot)

    def frame(self, t: float) -> str:
        cols, rows = self.cols, self.rows
        period = self.period
        u = ((t + 1) % period + period) % period
        n = int(u // (HOLD + TRANS))
        tau = u - n * (HOLD + TRANS) - HOLD
        word_a = self._baked[n]
        word_b = self._baked[(n + 1) % len(self._baked)]

        val = [0.0] * (cols * rows)
        dust = [0.0] * (cols * rows)

        def splat(x: float, y: float, d: float) -> None:
            c, r = round(x), round(y)
            if 0 <= c < cols and 0 <= r < rows:
                idx = r * cols + c
                dust[idx] = max(dust[idx], d)

        for r in range(rows):
            for c in range(cols):
                k = r * cols + c
                a, b = word_a.cover[k], word_b.cover[k]
                v = a
                if tau > 0:
                    v = 0.0
                    if a > 0:
                        go = word_a.slot[c] * STAGGER + _hash(k, n) * JITTER
                        e = (tau - go) / ERODE
                        if a <= 0.3 or _hash(k, n + 7) > 0.5:
                            v = a * (1 - _ease(e))
                        elif e < 1:
                            v = a * (1 - 0.5 * max(0.0, e))
                        else:
                            age = tau - go - ERODE
                            life = 0.5 + 0.35 * _hash(k, n + 57)
                            if age < life:
                                vx = 0.6 + 1.4 * _hash(k, n + 31)
                                vy = 0.3 + 0.6 * _hash(k, n + 83)
                                splat(
                                    c + 0.5 + vx * age,
                                    r + vy * age + 4 * age * age,
                                    0.5 * (1 - 0.7 * age / life),
                                )
                    if b > 0:
                        land = LATER + word_b.slot[c] * STAGGER + _hash(k, n + 977) * JITTER
                        if tau >= land:
                            if b > 0.3:
                                v = max(v, b * (0.4 + 0.6 * _ease((tau - land) / FADE)))
                            else:
                                v = max(v, b * _ease((tau - land) / FADE))
                        elif b > 0.3 and _hash(k, n + 9) < 0.55:
                            life = 0.45 + 0.3 * _hash(k, n + 211)
                            f = (land - tau) / life
                            if f < 1:
                                q = f * f
                                th = 6.283 * _hash(k, n + 401)
                                dd = 0.8 + 1.2 * _hash(k, n + 613)
                                splat(
                                    c + 1.8 * dd * math.cos(th) * q,
                                    r + dd * math.sin(th) * q,
                                    0.17 + 0.3 * (1 - f),
                                )
                val[k] = v

        ramp_max = len(RAMP) - 1
        lines = []
        for r in range(rows):
            chars = []
            for c in range(cols):
                k = r * cols + c
                idx = min(ramp_max, max(0, round(max(val[k], dust[k]) * ramp_max)))
                chars.append(RAMP[idx])
            lines.append("".join(chars))
        return "\n".join(lines)


def dissolve(
    words: Sequence[str],
    cols: int = _DEFAULT_COLS,
    rows: int = _DEFAULT_ROWS,
    fps: int = _DEFAULT_FPS,
) -> Callable[[float], str]:
    """Build a dissolve animation over `words` (each element is one "word",
    spaces inside an element are rendered, not split on) and return its
    per-frame render function, matching the TS `dissolve()` factory's
    contract."""
    engine = Dissolve(cols=cols, rows=rows, fps=fps, words=list(words))
    return engine.frame
