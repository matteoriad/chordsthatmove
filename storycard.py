#!/usr/bin/env python3
"""Daily audience story card (1080x1920 PNG): a question with numbered answers, in the brand look.
Matteo, 2026-12-03: "post a daily story with a nice visual that tries to understand the audience
more: guitarists or pianists, beginners or intermediate, or people who just listen".

  python3 storycard.py next                     # prints the next question id (stories/log.json)
  python3 storycard.py render <id> out.png [--poll]
--poll leaves the answer area empty for a real poll sticker (when Matteo posts from his phone).
"""
import datetime, json, math, os, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
F = lambda n, s: ImageFont.truetype(os.path.join(ROOT, "fonts", n), s)
W, H = 1080, 1920
INK, PAPER, MUTED, SURFACE, BORDER = (11, 11, 16), (242, 242, 245), (138, 138, 153), (21, 21, 29), (42, 42, 54)
VOICES = [(245, 181, 74), (255, 148, 102), (255, 122, 168), (169, 155, 255), (111, 227, 176), (92, 200, 240)]
ACCENTS = [(255, 122, 168), (92, 200, 240), (169, 155, 255), (111, 227, 176), (245, 181, 74)]


def questions(): return json.load(open(os.path.join(ROOT, "stories", "questions.json")))["questions"]


def log_entries():
    p = os.path.join(ROOT, "stories", "log.json")
    return json.load(open(p)) if os.path.exists(p) else []


def next_id():
    qs = [q["id"] for q in questions()]
    asked = [e["id"] for e in log_entries()]
    rnd = len(asked) // len(qs)   # every question once per round, in order
    done = set(asked[rnd * len(qs):])
    return next(q for q in qs if q not in done)


def wrap(d, s, f, width):
    lines, cur = [], ""
    for w in s.split():
        if cur and d.textlength(cur + " " + w, font=f) > width: lines.append(cur); cur = w
        else: cur = (cur + " " + w).strip()
    return lines + [cur]


def voice_lines(img, y0, y1, accent, seed):
    """Decorative voice-leading lines across the bottom, like a reel's lines."""
    k = 3
    lay = Image.new("RGBA", (W * k, (y1 - y0) * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    n = 6
    for v in range(n):
        pts = []
        lvl = [((v * 37 + seed * (i + 3) * 11) % 9) for i in range(5)]
        for x in range(0, W * k + 1, 6):
            seg = x / (W * k) * 4
            i = min(3, int(seg)); f = seg - i
            sm = (lambda t: t * t * (3 - 2 * t))(max(0, min(1, (f - 0.42) / 0.16)))
            lv = lvl[i] + (lvl[i + 1] - lvl[i]) * sm
            y = (y1 - y0) * k * (0.88 - v * 0.14 - lv * 0.008)
            pts.append((x, y))
        d.line(pts, fill=VOICES[v] + (150,), width=4 * k)
    img.alpha_composite(lay.resize((W, y1 - y0), Image.LANCZOS), (0, y0))


def logo(img, x, y, h):
    k = 4; s = int(h * k); lg = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(lg); sc = s / 120
    for col, (a, b) in zip([VOICES[5], VOICES[3], VOICES[2], VOICES[0]], [(32, 32), (58, 46), (74, 74), (86, 98)]):
        pts = [(16, a), (42, a)] + [(42 + 22 * t / 12, a + (b - a) * (t / 12) ** 2 * (3 - 2 * t / 12)) for t in range(13)] + [(104, b)]
        d.line([(px * sc, py * sc) for px, py in pts], fill=col, width=int(8 * sc), joint="curve")
    img.alpha_composite(lg.resize((int(h), int(h)), Image.LANCZOS), (int(x), int(y)))


def render(qid, out, poll=False):
    q = next(x for x in questions() if x["id"] == qid)
    i = [x["id"] for x in questions()].index(qid)
    acc = ACCENTS[i % len(ACCENTS)]
    img = Image.new("RGBA", (W, H), INK + (255,))
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(g).ellipse([90, 260, 990, 1160], fill=acc + (38,))
    img = Image.alpha_composite(img, g.filter(ImageFilter.GaussianBlur(170)))
    voice_lines(img, 1490, 1650, acc, i + 1)   # Instagram covers ~250 px at the top and bottom
    d = ImageDraw.Draw(img)
    fw = F("Inter-SemiBold.otf", 34); tw = d.textlength("chords that move", font=fw)
    bx = (W - 60 - tw) / 2; logo(img, bx, 290, 44); d.text((bx + 60, 292), "chords that move", font=fw, fill=PAPER)
    lab = "QUICK QUESTION"; fl = F("JetBrainsMono-Regular.ttf", 30)
    d.text(((W - d.textlength(lab, font=fl)) / 2, 400), lab, font=fl, fill=acc)
    fq = F("Inter-SemiBold.otf", 92)
    lines = wrap(d, q["q"], fq, W - 150)
    if len(lines) > 3: fq = F("Inter-SemiBold.otf", 76); lines = wrap(d, q["q"], fq, W - 150)
    y = 470
    for ln in lines:
        d.text(((W - d.textlength(ln, font=fq)) / 2, y), ln, font=fq, fill=PAPER); y += int(fq.size * 1.12)
    y += 60
    fa, fn = F("Inter-Medium.otf", 50), F("JetBrainsMono-Medium.ttf", 44)
    if poll or not q["a"]:
        if not q["a"]:
            fo = F("Inter-Medium.otf", 52); s = q.get("open", "Reply 👇").replace(" 👇", "")
            d.text(((W - d.textlength(s, font=fo)) / 2, y + 40), s, font=fo, fill=MUTED)
            d.rounded_rectangle([110, y + 140, W - 110, y + 300], 40, outline=BORDER, width=3)
        # with --poll the space stays empty for the sticker
    else:
        for n, a in enumerate(q["a"], 1):
            col = VOICES[[5, 2, 4, 0][n - 1]]
            d.rounded_rectangle([110, y, W - 110, y + 130], 34, fill=SURFACE + (235,), outline=BORDER, width=2)
            d.ellipse([140, y + 25, 220, y + 105], fill=col)
            s = str(n); d.text((180 - d.textlength(s, font=fn) / 2, y + 36), s, font=fn, fill=INK)
            d.text((252, y + 36), a, font=fa, fill=PAPER)
            y += 154
        ff = F("Inter-Medium.otf", 44); s = "Reply with your number"
        d.text(((W - d.textlength(s, font=ff)) / 2, y + 26), s, font=ff, fill=MUTED)
    fh = F("JetBrainsMono-Regular.ttf", 30); s = "@chordsthatmove"
    d.text(((W - d.textlength(s, font=fh)) / 2, 1668), s, font=fh, fill=MUTED)
    img.convert("RGB").save(out)
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "next": print(next_id())
    elif a[0] == "render": render(a[1], a[2], "--poll" in a)
