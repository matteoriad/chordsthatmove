#!/usr/bin/env python3
"""Tool demo reels: a screen recording of the jam tool (chordsthatmove.com/jam), cut into a
1080x1920 reel with zooms, a cursor, click rings, headlines and an end card.

Matteo, 2026-12-03: every 2 days, swap a reel for a demo of the tool. Start zoomed in on building
the progression (clicking the chords one by one), zoom in on Play, zoom out to the full picture,
and after a few seconds add drums and/or a texture.

How it works (no person needed, runs on the GitHub runner):
1. record(): headless Chrome (Playwright) opens the studio with the jam's first chord, then adds the
   rest with the "+" at the end of the chord row (+, the chord's chip, Add; a chord without a chip is
   typed), then clicks Play, Drums, Texture, all with real mouse events. The tab
   records itself (getDisplayMedia + --auto-accept-this-tab-capture), sound included. Every click
   is logged with its time and the button's position.
2. compose(): reads the recording frame by frame and draws the reel in Python (PIL): camera
   keyframes from the click log, a smoothed camera, cursor, click ring, headline per phase,
   callout pill, end card. ffmpeg muxes the tab's own audio.

A demo episode is a queue file with "demo": {...} (see README, "Tool demos"):
  {"episode": 101, "title": "Late night loop", "artist": "chords that move", "key": "A minor",
   "bpm": 84, "hook": "4 chords. *One click each.*", "question": "...",
   "chords": [{"name": "Am", "roman": "i", "bars": 1}, ...],
   "demo": {"key": "A-minor", "sound": "lush-pad", "theme": "chalk",
            "drums": "groove" | "mellow" | "funky" | null,
            "texture": {"pattern": "arpeggio", "sound": "sample:tex-harp"} | null,
            "order": ["drums", "texture"],
            "headlines": {"build": "...", "play": "...", "watch": "...", "drums": "...", "texture": "..."}}}

  python3 demoreel.py render songs/queue/epNN-demo-x.json out.mp4 [--site http://localhost:3000]
  python3 demoreel.py cover  songs/queue/epNN-demo-x.json out.mp4 cover.png
Chrome: $CHROME_PATH, else /usr/bin/google-chrome, else Playwright's own Chromium.
"""
import asyncio, base64, json, math, os, re, shutil, subprocess, sys, tempfile, urllib.parse

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(ROOT, "fonts")
SITE = os.environ.get("DEMO_SITE", "https://chordsthatmove.com")
VW, VH = 900, 1320            # browser viewport (CSS px): the whole studio fits, with room for the close-ups
DSF = float(os.environ.get("DEMO_DSF", "1.5"))   # device scale factor of the picture pass (2 dropped to ~6-16 fps)
W, H, FPS = 1080, 1920, 30
WIN = (40, 470, 1000, 1300)   # where the browser sits in the reel: x, y, w, h
INK, PAPER, MUTED, PINK = (11, 11, 16), (242, 242, 245), (138, 138, 153), (255, 122, 168)
LOGO = [((92, 200, 240), [(16, 32), (104, 32)]), ((169, 155, 255), [(16, 58), (42, 58), (64, 46), (104, 46)]),
        ((255, 122, 168), [(16, 74), (104, 74)]), ((245, 181, 74), [(16, 86), (42, 86), (64, 98), (104, 98)])]


TEX_NAMES = {"sample:tex-harp": "HARP", "sample:tex-marimba": "MARIMBA", "sample:tex-softkeys": "SOFT KEYS",
             "sample:tex-synth": "SYNTH PLUCK"}


def log(*a): print(*a, flush=True)


def pretty(name):
    return re.sub(r"(^[A-G]|/[A-G])([#b])", lambda m: m.group(1) + ("♭" if m.group(2) == "b" else "♯"), name)


def chrome_path():
    for p in (os.environ.get("CHROME_PATH"), "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable"):
        if p and os.path.exists(p): return p
    return None


# ------------------------------------------------------------------ record --
JS_CAPTURE = """() => new Promise((resolve) => {
  const b = document.createElement('button'); b.id = '__cap'; b.textContent = 'rec';
  b.style.cssText = 'position:fixed;left:0;top:0;width:4px;height:4px;opacity:0;z-index:99999';
  b.onclick = async () => {
    try {
      const s = await navigator.mediaDevices.getDisplayMedia({
        video: {width: {ideal: __W__}, height: {ideal: __H__}, frameRate: {ideal: __FPS__}},
        audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false, suppressLocalAudioPlayback: false},
        preferCurrentTab: true, selfBrowserSurface: 'include'});
      b.remove();
      const chunks = []; window.__chunks = chunks;
      // VP9 at 1.5x: measured ~28 fps on 2 cores (VP8 at 2x: under 3 fps, H.264 ~26, VP9 at 2x ~16).
      // The sound comes from a separate light pass, so the encoder's load doesn't matter for it.
      const audioOnly = __AUDIO_ONLY__;
      const mr = audioOnly
        ? new MediaRecorder(new MediaStream(s.getAudioTracks()), {mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 256000})
        : new MediaRecorder(s, {mimeType: 'video/webm;codecs=vp9,opus', videoBitsPerSecond: 8e6, audioBitsPerSecond: 256000});
      mr.ondataavailable = e => e.data.size && chunks.push(e.data);
      window.__done = new Promise(r => mr.onstop = r);
      window.__mr = mr; window.__stream = s;
      window.__info = {audio: s.getAudioTracks().length, settings: s.getVideoTracks()[0].getSettings()};
      mr.start(500); window.__t0 = performance.now();
      resolve(window.__info);
    } catch (e) { resolve({error: e.name + ': ' + e.message}); }
  };
  document.body.appendChild(b);
})"""


def capture_js(audio_only):
    w, h, fps = (VW, VH, 5) if audio_only else (int(VW * DSF), int(VH * DSF), 30)
    return (JS_CAPTURE.replace("__W__", str(w)).replace("__H__", str(h)).replace("__FPS__", str(fps))
            .replace("__AUDIO_ONLY__", "true" if audio_only else "false"))

JS_STOP = """async () => {
  window.__mr.stop(); await window.__done; window.__stream.getTracks().forEach(t => t.stop());
  const blob = new Blob(window.__chunks, {type: 'video/webm'});
  const buf = new Uint8Array(await blob.arrayBuffer());
  let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  return btoa(s);
}"""

JS_SETSEL = """([name, v]) => {
  const s = [...document.querySelectorAll('select')].find(s => (s.parentElement.textContent || '').includes(name));
  if (!s) return false;
  const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
  set.call(s, v); s.dispatchEvent(new Event('change', {bubbles: true})); return true;
}"""

JS_RECT = """(sel) => { const e = (window.__find || (() => null))(sel); if (!e) return null;
  const r = e.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; }"""

# a long title doesn't fit its box at this width: shrink it instead of cutting it off
JS_FIT_TITLE = """() => { const e = document.getElementById('jam-title'); if (!e) return;
  for (let s = parseFloat(getComputedStyle(e).fontSize); e.scrollWidth > e.clientWidth && s > 24; s -= 1) e.style.fontSize = s + 'px'; }"""

JS_FIND = """() => { window.__find = (sel) => {
  const vis = [...document.querySelectorAll('button')].filter(b => b.offsetParent !== null);
  const lab = b => (b.getAttribute('aria-label') || b.textContent || '').trim();
  // the studio's add-chord popover (src/components/jam/ChordPopover.tsx in the app repo)
  const pop = document.querySelector('[role="dialog"][aria-label="Add a chord"]');
  if (sel === 'plus') return vis.find(b => lab(b) === 'Add a chord at the end');
  if (sel === 'box') return pop && pop.querySelector('input');
  if (sel === 'submit') return pop && pop.querySelector('button[type="submit"]:not([disabled])');
  if (sel.startsWith('chip:')) {
    const name = sel.slice(5);
    return pop && [...pop.querySelectorAll('button')].find(b => lab(b) === name || lab(b).startsWith(name + ','));
  }
  if (sel.startsWith('sel:')) { const s = [...document.querySelectorAll('select')].find(s => (s.parentElement.textContent || '').includes(sel.slice(4))); return s && s.parentElement; }
  return vis.find(b => lab(b) === sel);
}; }"""


def jam_url(spec, site):
    d = spec["demo"]
    first = spec["chords"][0]
    q = {"t": spec["title"], "k": d.get("key", "C-major"), "bpm": spec["bpm"], "s": d.get("sound", "lush-pad"),
         "c": f"{first['name']}:{first.get('bars', 1):g}", "u": 1, "src": "demo"}
    return site.rstrip("/") + "/jam?" + urllib.parse.urlencode(q)


async def _record(spec, site, webm, audio_only=False):
    """One pass. The picture pass (sharp, 2x) is heavy enough that the page's audio can crackle on a
    small machine, so the sound comes from a second, light pass (1x, audio only) with the same
    script and timing; render() lines the two up on the Play click."""
    dsf = 1 if audio_only else DSF
    from playwright.async_api import async_playwright
    d = spec["demo"]
    beat = 60 / spec["bpm"]
    events = []
    async with async_playwright() as p:
        args = ["--auto-accept-this-tab-capture", "--autoplay-policy=no-user-gesture-required", "--no-sandbox",
                "--hide-scrollbars", f"--force-device-scale-factor={dsf}",
                "--audio-buffer-size=4096", "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows"]
        # Playwright mutes Chrome by default, and a muted tab records silence
        b = await p.chromium.launch(executable_path=chrome_path(), headless=True, args=args,
                                    ignore_default_args=["--mute-audio"])
        ctx = await b.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=dsf)
        # skip the email sheet (this is our own recording, nobody's address), keep the feedback
        # prompt shut, and pick the look
        await ctx.add_init_script("""try {
          sessionStorage.setItem('ctm_session', 'demo@chordsthatmove.com');
          sessionStorage.setItem('ctm_feedback_asked', '1');
          sessionStorage.setItem('ctm_theme', %s);
        } catch (e) {}""" % json.dumps(d.get("theme", "night")))
        pg = await ctx.new_page()
        pg.on("console", lambda m: m.type == "error" and log("page error:", m.text[:200]))
        url = jam_url(spec, site)
        log("open", url)
        await pg.goto(url, wait_until="networkidle", timeout=120000)

        await pg.add_style_tag(content="nextjs-portal{display:none!important} *{cursor:none!important}")
        await pg.wait_for_selector('button[aria-label="Add a chord at the end"]', timeout=20000)
        await pg.wait_for_timeout(1500)
        await pg.evaluate(JS_FIND)
        await pg.evaluate(JS_FIT_TITLE)
        # texture: set its sound and pattern now (quietly, before the recording), and make sure it's off
        tex = d.get("texture")
        if tex:
            await pg.evaluate(JS_SETSEL, ["Texture sound", tex.get("sound", "sample:tex-harp")])
            await pg.evaluate(JS_SETSEL, ["Texture:", tex.get("pattern", "arpeggio")])
            await pg.wait_for_timeout(200)
        for name in ("Drums", "Texture", "Metronome"):   # all off at the start
            on = await pg.evaluate("(n) => { const e = window.__find(n); return e && e.getAttribute('aria-pressed') === 'true'; }", name)
            if on: await pg.evaluate("(n) => window.__find(n).click()", name)
        await pg.wait_for_timeout(300)

        cap = asyncio.ensure_future(pg.evaluate(capture_js(audio_only)))
        await pg.wait_for_selector("#__cap", state="attached")
        await pg.click("#__cap", force=True)
        info = await cap
        if "error" in info: raise SystemExit(f"tab capture failed: {info['error']}")
        log("capturing", info)

        async def now(): return await pg.evaluate("(performance.now() - window.__t0) / 1000")

        async def at(t):
            dt = t - await now()
            if dt > 0: await asyncio.sleep(dt)

        async def click(sel, name, label, t, end=None, fn=None):
            await at(t - 0.05)   # the page may still be moving after the last click: look just before this one
            r = await pg.evaluate(JS_RECT, sel)
            if not r:
                labels = await pg.evaluate("() => [...document.querySelectorAll('button')].filter(b => b.offsetParent).map(b => (b.getAttribute('aria-label') || b.textContent).trim().slice(0, 30))")
                log("buttons on the page:", " | ".join(labels))
                raise SystemExit(f"demo: can't find {sel!r} on the page")
            if sel == "plus": r["h"] = min(r["h"], 44)   # the button runs down beside the lines; aim at its +
            await at(t)
            cx, cy = r["x"] + r["w"] / 2, r["y"] + r["h"] / 2
            tt = await now()
            if fn: await fn()
            else: await pg.mouse.click(cx, cy)
            events.append({"t": tt, "name": name, "label": label, "rect": r, "end": (end or tt + 1.4)})
            log(f"{tt:6.2f}s {name}")

        # Matteo, 2026-12-03: open on the close-up of the clicks and keep it fast: click, click, click,
        # a glance at the chords, Play, zoom out, then the drums drop.
        # Since 2026-12-21 a chord takes three clicks, as in the studio itself: +, its chip, Add.
        t = 0.8                   # a beat to settle on the close-up before the first click
        for c in spec["chords"][1:]:
            name = pretty(c["name"])
            await click("plus", "plus", "", t)
            t += 0.42             # the popover pops in (0.14 s)
            await at(t - 0.1)
            if await pg.evaluate(JS_RECT, "chip:" + name):
                await click("chip:" + name, "chip", "", t)
            else:                 # not among the key's chords: type it
                await click("box", "chip", "", t)
                await pg.keyboard.type(c["name"], delay=45)
                t += 0.045 * len(c["name"]) + 0.1
            t += 0.38
            await click("submit", "chord", "+ " + c["name"], t, t + 0.6)   # plain # and b: the pill's font has no ♯ ♭
            t += 0.42
        t_chords = t - 0.2        # the camera shows the new chord row
        t += 1.0
        await click("Play", "play", "PLAY", t, t + 0.9)
        t_play = t
        intro = 4 * beat   # the one-note intro (songreel.INTRO_BEATS)
        t_full = t + 0.5
        t += intro + d.get("watch_seconds", 1.6)
        for what in d.get("order", ["drums", "texture"]):
            if what == "drums" and d.get("drums"):
                style = d["drums"]
                if style == "groove":
                    await click("Drums", "drums", "DRUMS  ·  ON", t)
                else:   # picking a style turns the drums on
                    await click(f"sel:Drum style", "drums", f"DRUMS  ·  {style.upper()}", t,
                                fn=lambda: pg.evaluate(JS_SETSEL, ["Drum style", style]))
                t += d.get("layer_seconds", 3.4)
            if what == "texture" and tex:
                await click("Texture", "texture", f"TEXTURE  ·  {TEX_NAMES.get(tex.get('sound'), 'ON')}", t)
                t += d.get("layer_seconds", 3.4)
        t_end = t + 0.2           # end card starts
        await at(t_end + 2.8)
        data = await pg.evaluate(JS_STOP)
        open(webm, "wb").write(base64.b64decode(data))
        await b.close()
    return {"events": events, "full": t_full, "chords_view": t_chords, "play": t_play, "beat": beat,
            "end_card": t_end, "length": t_end + 2.6, "info": info}


def record(spec, webm, site=SITE, audio_only=False):
    return asyncio.run(_record(spec, site, webm, audio_only))


def frozen(path, start=0.0):
    """Seconds of video after `start` (the Play click: from there the page animates all the time)
    that arrived as gaps (> 80 ms between frames): the recording froze there. Tab capture only
    sends a frame when the page repaints, so gaps before Play are normal."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout.split()
    ts = sorted(float(x) for x in out if x not in ("", "N/A") and float(x) >= start)
    gaps = [b - a for a, b in zip(ts, ts[1:]) if b - a > 0.08]
    return round(sum(gaps), 2), len(gaps)


def dropouts(path):
    """Number of audio dropouts (5 ms holes in otherwise loud sound): crackle from a starved page."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    w = 240; n = len(x) // w
    if n < 5: return 999
    r = np.sqrt((x[:n * w].reshape(n, w) ** 2).mean(1) + 1e-12)
    nb = np.minimum(r[:-4], r[4:])
    return int(((r[2:-2] < 0.05 * nb) & (nb > 0.02)).sum())


# ----------------------------------------------------------------- compose --
def font(name, size): return ImageFont.truetype(os.path.join(FONTS, name), size)


def ease(x):
    x = min(1.0, max(0.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


ADDING = ("plus", "chip", "chord")   # the three clicks that add a chord


def keyframes(k):
    """Camera keyframes (t, zoom, cx, cy) in CSS px of the page."""
    ev = k["events"]
    ctr = lambda e: (e["rect"]["x"] + e["rect"]["w"] / 2, e["rect"]["y"] + e["rect"]["h"] / 2)
    FULL = (1.0, VW / 2, 560)   # the full picture: title, lines, transport
    chords = [e for e in ev if e["name"] == "chord"]
    kf = []
    build = [e["rect"] for e in ev if e["name"] in ADDING]
    if build:   # building: hold on the + and its popover (they stay in place), with a slow push-in
        x0, x1 = min(r["x"] for r in build), max(r["x"] + r["w"] for r in build)
        y0, y1 = min(r["y"] for r in build), max(r["y"] + r["h"] for r in build)
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        z = min(2.2, VW / (x1 - x0 + 90), VW * WIN[3] / WIN[2] / (y1 - y0 + 90))
        kf += [(0, 0.88 * z, x, y), (chords[-1]["t"], z, x, y)]
    cv = k.get("chords_view", chords[-1]["t"] + 0.2 if chords else 0)
    kf += [(cv + 0.25, 1.04, VW / 2, 440), (cv + 0.85, 1.04, VW / 2, 440)]   # the whole progression they just built
    for e in ev:
        if e["name"] == "play":
            x, y = ctr(e)
            kf += [(e["t"] - 0.3, 2.3, x + 70, y), (e["t"] + 0.3, 2.3, x + 70, y), (k["full"] + 0.8, *FULL)]
        elif e["name"] in ("drums", "texture"):
            x, y = ctr(e)
            kf += [(e["t"] - 0.75, *FULL), (e["t"] - 0.2, 2.0, x, y), (e["t"] + 0.25, 2.0, x, y), (e["t"] + 0.9, *FULL)]
    kf.append((k["length"] + 1, *FULL))
    kf.sort(key=lambda r: r[0])
    return kf


def beat_pulse(k, t):
    """After the drums drop, the camera pumps on every beat (harder on 1 and 3), so you feel the groove."""
    drums = [e["t"] for e in k["events"] if e["name"] == "drums"]
    if not drums or t < drums[0] or "play" not in k or t > k["end_card"]: return 1.0
    beat = k["beat"]
    bar1 = k["play"] + 4 * beat          # beat grid of the playback (after the one-note intro)
    n = math.floor((t - bar1) / beat)
    tb = bar1 + n * beat
    if tb < drums[0] - 0.05: return 1.0
    amp = 0.045 if n % 2 == 0 else 0.022
    return 1 + amp * math.exp(-(t - tb) / 0.11)


def camera_at(kf, t):
    for (a, *va), (b, *vb) in zip(kf, kf[1:]):
        if t <= b:
            p = ease((t - a) / (b - a)) if b > a else 1
            return [x + (y - x) * p for x, y in zip(va, vb)]
    return kf[-1][1:]


def cursor_sprite(s=34):
    k = 4
    im = Image.new("RGBA", (s * k, s * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pts = [(0, 0), (0, 17), (4.2, 13.2), (7, 19.5), (9.6, 18.4), (6.9, 12.3), (12.2, 12.3)]
    sc = s * k / 22
    poly = [(x * sc + 2 * k, y * sc + 2 * k) for x, y in pts]
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(x, y + 2 * k) for x, y in poly], fill=(0, 0, 0, 140))
    im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(3 * k)))
    d = ImageDraw.Draw(im)
    d.polygon(poly, fill=(255, 255, 255, 255), outline=(17, 17, 17, 255), width=int(1.4 * k))
    return im.resize((s, s), Image.LANCZOS)


def draw_logo(img, x, y, h):
    k = 4
    s = int(h * k)
    lg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(lg)
    sc = s / 120
    for col, pts in LOGO:
        if len(pts) == 2:
            line = pts
        else:   # flat, S-curve, flat
            (x0, y0), (x1, _), (x2, y2), (x3, _) = pts
            line = [(x0, y0), (x1, y0)] + [(x1 + (x2 - x1) * i / 12, y0 + (y2 - y0) * (i / 12) ** 2 * (3 - 2 * i / 12)) for i in range(13)] + [(x3, y2)]
        d.line([(px * sc, py * sc) for px, py in line], fill=col, width=int(8 * sc), joint="curve")
        for px, py in (line[0], line[-1]):
            r = 4 * sc; d.ellipse([px * sc - r, py * sc - r, px * sc + r, py * sc + r], fill=col)
    img.alpha_composite(lg.resize((int(h), int(h)), Image.LANCZOS), (int(x), int(y)))


def text_c(d, y, s, f, fill, x=W / 2):
    w = d.textlength(s, font=f)
    d.text((x - w / 2, y), s, font=f, fill=fill)


def headline_for(k, d, t):
    hl = {"build": "Click. Click. Click.", "chords": "Your progression.", "play": "Hit play.",
          "watch": "Watch every voice move.", "drums": "Now drop the drums.", "texture": "Add a texture.",
          **(d.get("headlines") or {})}
    ev = k["events"]
    phases = [(0, "build")]
    if "chords_view" in k: phases.append((k["chords_view"] + 0.15, "chords"))
    for e in ev:
        if e["name"] == "play": phases += [(e["t"] - 0.35, "play"), (k["full"] + 0.6, "watch")]
        elif e["name"] in ("drums", "texture"): phases.append((e["t"] - 0.6, e["name"]))
    phases.sort()
    cur, start = phases[0][1], 0
    nxt = k["end_card"]
    for i, (a, name) in enumerate(phases):
        if t >= a:
            cur, start = name, a
            nxt = phases[i + 1][0] if i + 1 < len(phases) else k["end_card"]
    return hl[cur], start, nxt


def wrap(d, s, f, width):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if cur and d.textlength(cur + " " + w, font=f) > width:
            lines.append(cur); cur = w
        else: cur = (cur + " " + w).strip()
    return lines + [cur]


def compose(webm, k, spec, out, audio=None, audio_shift=0.0):
    d = spec["demo"]
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=width,height", "-of", "json", webm], capture_output=True, text=True).stdout)
    sw, sh = probe["streams"][0]["width"], probe["streams"][0]["height"]
    sc = sw / VW
    total = k["length"]
    n = int(total * FPS)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", webm, "-vf", f"fps={FPS}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    fade = max(0, total - 1.4)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                            "-i", "-", *(["-ss", f"{audio_shift:.3f}"] if audio_shift > 0 else ["-itsoffset", f"{-audio_shift:.3f}"]),
                            "-i", audio or webm, "-map", "0:v", "-map", "1:a?", "-af", f"loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st={fade:.2f}:d=1.3",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.2f}", "-movflags", "+faststart", out],
                           stdin=subprocess.PIPE)
    kf = keyframes(k)
    cur = cursor_sprite()
    f_head = font("Inter-SemiBold.otf", 80)
    f_word = font("Inter-SemiBold.otf", 34)
    f_pill = font("JetBrainsMono-Medium.ttf", 34)
    f_url = font("JetBrainsMono-Regular.ttf", 30)
    f_end1 = font("Inter-SemiBold.otf", 96)
    f_end2 = font("Inter-Medium.otf", 46)
    wx, wy, ww, wh = WIN
    mask = Image.new("L", (ww, wh), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, ww - 1, wh - 1], 32, fill=255)
    bg = Image.new("RGBA", (W, H), INK + (255,))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([140, 560, 940, 1360], fill=PINK + (40,))
    bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(160)))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([wx, wy + 20, wx + ww, wy + wh + 20], 32, fill=(0, 0, 0, 170))
    bg = Image.alpha_composite(bg, shadow.filter(ImageFilter.GaussianBlur(40)))
    dbg = ImageDraw.Draw(bg)
    tw = dbg.textlength("chords that move", font=f_word)
    bx = (W - (44 + 16 + tw)) / 2
    draw_logo(bg, bx, 102, 44)
    dbg.text((bx + 60, 104), "chords that move", font=f_word, fill=PAPER)
    text_c(dbg, 1836, "chordsthatmove.com", f_url, MUTED)

    # cursor path: from each click it heads to the next target, arriving on the click
    ev = k["events"]
    path = [(0.0, 470.0, 760.0)]
    rest = {e["t"]: 0.1 if e["name"] in ADDING else 0.25 for e in ev}   # how long it stays on a click
    for e in ev:
        r = e["rect"]; path.append((e["t"], r["x"] + r["w"] / 2, r["y"] + r["h"] / 2))

    def cursor_at(t):
        x, y = path[0][1:]
        for (a, x0, y0), (b, x1, y1) in zip(path, path[1:]):
            if t >= b: x, y = x1, y1; continue
            dep = max(a + rest.get(a, 0.25), b - 1.6)
            p = ease((t - dep) / (b - dep)) if t > dep else 0
            return x0 + (x1 - x0) * p, y0 + (y1 - y0) * p
        return x, y

    cam = None
    frame_bytes = sw * sh * 3
    last = None
    for i in range(n):
        t = i / FPS
        buf = dec.stdout.read(frame_bytes)
        if len(buf) == frame_bytes: last = buf
        src = Image.frombuffer("RGB", (sw, sh), last, "raw", "RGB", 0, 1)
        z, fx, fy = camera_at(kf, t)
        if cam is None: cam = [z, fx, fy]
        else:
            a = 1 - math.exp(-9 / FPS)   # quick but smooth camera
            cam = [c + (v - c) * a for c, v in zip(cam, (z, fx, fy))]
        z, fx, fy = cam
        shake = (0.0, 0.0)
        for e in ev:   # the drop: a hard punch-in with a little shake
            dt = t - e["t"]
            if e["name"] == "drums" and 0 <= dt < 0.45:
                z *= 1 + 0.16 * math.sin(math.pi * dt / 0.45) * (1 - dt / 0.45)
                amp = 9 * (1 - dt / 0.45)
                shake = (amp * math.sin(dt * 90), amp * math.cos(dt * 70))
            if e["name"] == "texture" and 0 <= dt < 0.4:
                z *= 1 + 0.06 * math.sin(math.pi * dt / 0.4)
        z *= beat_pulse(k, t)
        fx += shake[0] / z; fy += shake[1] / z
        rw = VW / z; rh = rw * wh / ww
        rh = min(rh, VH); rw = rh * ww / wh
        fx = min(max(fx, rw / 2), VW - rw / 2); fy = min(max(fy, rh / 2), VH - rh / 2)
        rx, ry = fx - rw / 2, fy - rh / 2
        m = ww / rw
        win = src.resize((ww, wh), Image.BILINEAR, box=(rx * sc, ry * sc, (rx + rw) * sc, (ry + rh) * sc)).convert("RGBA")
        P = lambda x, y: ((x - rx) * m, (y - ry) * m)
        ov = ImageDraw.Draw(win)
        for e in ev:
            dt = t - e["t"]
            r = e["rect"]
            stay = 0.08 if e["name"] in ADDING else 1.1   # the popover rearranges after each click: drop its outline at once
            if -0.15 < dt < stay:
                al = (dt + 0.15) / 0.15 if dt < 0 else min(1, max(0, 1 - (dt - 0.7) / 0.4))
                x0, y0 = P(r["x"] - 6, r["y"] - 4); x1, y1 = P(r["x"] + r["w"] + 6, r["y"] + r["h"] + 4)
                ov.rounded_rectangle([x0, y0, x1, y1], 5 * m, outline=PINK + (int(255 * al),), width=3)
            if 0 <= dt < (0.2 if e["name"] == "chip" else 0.6):   # after a chip click other chips slide in under it
                px, py = P(r["x"] + r["w"] / 2, r["y"] + r["h"] / 2); rad = (10 + dt * 70) * m / 2
                ov.ellipse([px - rad, py - rad, px + rad, py + rad], outline=PINK + (int(255 * (1 - dt / 0.6)),), width=4)
        cx, cy = cursor_at(t)
        px, py = P(cx, cy)
        s = max(26, min(54, int(22 * m)))
        if any(e["t"] - 0.06 <= t < e["t"] + 0.12 for e in ev): s = int(s * 0.85)
        win.alpha_composite(cur.resize((s, s), Image.LANCZOS), (int(px - 2), int(py - 2))) if -60 < px < ww and -60 < py < wh else None
        for e in ev:   # a flash on each drop
            dt = t - e["t"]
            if e["name"] in ("drums", "texture") and 0 <= dt < 0.22:
                col = (255, 255, 255) if e["name"] == "drums" else PINK
                fl = Image.new("RGBA", win.size, col + (int((110 if e["name"] == "drums" else 70) * (1 - dt / 0.22)),))
                win = Image.alpha_composite(win, fl)
        frame = bg.copy()
        frame.paste(win, (wx, wy), mask)
        dr = ImageDraw.Draw(frame)
        dr.rounded_rectangle([wx, wy, wx + ww, wy + wh], 32, outline=(255, 255, 255, 24), width=2)
        # headline
        if t < k["end_card"] + 0.3:
            s_, a_, b_ = headline_for(k, d, t)
            fi, fo = min(1, (t - a_) / 0.35), min(1, (b_ - t) / 0.3)
            fi = min(1, (t - a_) / 0.18) if a_ > 0 else 1
            al = ease(min(fi, fo))
            lay = Image.new("RGBA", (W, 300), (0, 0, 0, 0)); ld = ImageDraw.Draw(lay)
            for j, ln in enumerate(wrap(ld, s_, f_head, W - 120)[:2]):
                text_c(ld, 20 + j * 100 + (1 - ease(fi)) * 24, ln, f_head, PAPER + (255,))
            lay.putalpha(lay.getchannel("A").point(lambda v: int(v * al)))
            frame.alpha_composite(lay, (0, 190))
        # callout pill under the window
        act = [e for e in ev if e["label"] and e["t"] <= t <= e["end"]]
        if act:
            e = act[-1]
            fi, fo = min(1, (t - e["t"]) / 0.14), min(1, (e["end"] - t) / 0.2)
            pw = dr.textlength(e["label"], font=f_pill) + 72
            pl = Image.new("RGBA", (int(pw), 78), (0, 0, 0, 0)); pd = ImageDraw.Draw(pl)
            pd.rounded_rectangle([0, 0, pw - 1, 77], 39, fill=PINK + (255,))
            pd.text((36, 16), e["label"], font=f_pill, fill=INK)
            pl.putalpha(pl.getchannel("A").point(lambda v: int(v * min(fi, fo))))
            frame.alpha_composite(pl, (int((W - pw) / 2), int(wy + wh - 120 + (1 - ease(fi)) * 20)))
        # end card
        if t > k["end_card"]:
            a = ease((t - k["end_card"]) / 0.5)
            ec = Image.new("RGBA", (W, H), INK + (255,))
            g2 = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(g2).ellipse([190, 500, 890, 1200], fill=PINK + (50,))
            ec = Image.alpha_composite(ec, g2.filter(ImageFilter.GaussianBlur(150)))
            ed = ImageDraw.Draw(ec)
            tA = lambda s0: ease((t - k["end_card"] - s0) / 0.45)
            lg = Image.new("RGBA", (W, H), (0, 0, 0, 0)); draw_logo(lg, W / 2 - 85, 560, 170)
            lg.putalpha(lg.getchannel("A").point(lambda v: int(v * tA(0.15))))
            ec.alpha_composite(lg)
            end = d.get("end", ["Your next jam", "starts here."])
            col = lambda c, s0: c + (int(255 * tA(s0)),)
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ld = ImageDraw.Draw(lay)
            text_c(ld, 900, end[0], f_end1, col(PAPER, 0.5)); text_c(ld, 1006, end[1], f_end1, col(PAPER, 0.5))
            text_c(ld, 1160, "Free in your browser · link in bio", f_end2, col(MUTED, 1.0))
            text_c(ld, 1290, "chordsthatmove.com", font("JetBrainsMono-Medium.ttf", 42), col(PINK, 1.4))
            ec.alpha_composite(lay)
            ec.putalpha(int(255 * a))
            frame.alpha_composite(ec)
        enc.stdin.write(frame.convert("RGB").tobytes())
    enc.stdin.close(); enc.wait(); dec.kill()
    if enc.returncode: raise SystemExit("ffmpeg failed")


def render(spec, out, site=SITE):
    if not chrome_path():
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
    with tempfile.TemporaryDirectory() as tmp:
        webm = os.path.join(tmp, "rec.webm")
        for i in range(2):   # the picture: a second try if it froze for more than half a second
            k = record(spec, webm, site)
            fz = frozen(webm, next(e["t"] for e in k["events"] if e["name"] == "play") + 0.2)
            log(f"picture pass {i + 1}: frozen {fz[0]} s in {fz[1]} gaps")
            if fz[0] <= 0.5: break
            if i == 0: shutil.copyfile(webm, webm + ".1"); k1, fz1 = k, fz
        else:
            if fz1[0] < fz[0]: shutil.move(webm + ".1", webm); k = k1
        if os.environ.get("DEMO_KEEP"): shutil.copyfile(webm, out + ".rec.webm")
        json.dump(k, open(out + ".log.json", "w"), indent=1)
        # the sound: a light audio-only pass (up to 3 tries, the cleanest wins; the picture pass's
        # own sound is the fallback)
        best, best_n, shift = None, dropouts(webm), 0.0
        log("picture pass audio dropouts:", best_n)
        for i in range(3):
            if best_n == 0: break
            a = os.path.join(tmp, f"audio{i}.webm")
            try:
                ka = record(spec, a, site, audio_only=True)
            except BaseException as e:
                log("audio pass failed:", repr(e)); continue
            n = dropouts(a)
            log(f"audio pass {i + 1}: dropouts {n}")
            if n < best_n:
                played = lambda kk: next(e["t"] for e in kk["events"] if e["name"] == "play")   # actual click times
                best, best_n, shift = a, n, played(ka) - played(k)
        log("composing", f"{k['length']:.1f}s", f"(sound from {'audio pass' if best else 'picture pass'}, shift {shift:+.3f}s)")
        compose(webm, k, spec, out, best, shift)
    return out


def cover(video, png, at=None):
    """A frame of the full picture (just after the zoom-out) as the cover."""
    k = json.load(open(video + ".log.json")) if os.path.exists(video + ".log.json") else None
    t = at if at is not None else (k["full"] + 3.2 if k else 8)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", png], check=True)
    return png


if __name__ == "__main__":
    a = sys.argv[1:]
    site = SITE
    if "--site" in a:
        i = a.index("--site"); site = a[i + 1]; del a[i:i + 2]
    if a[0] == "render": render(json.load(open(a[1])), a[2], site)
    elif a[0] == "cover": cover(a[2], a[3])
    elif a[0] == "compose":   # re-cut an existing recording: compose rec.webm log.json spec out.mp4
        compose(a[1], json.load(open(a[2])), json.load(open(a[3])), a[4])
