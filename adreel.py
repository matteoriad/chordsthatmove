#!/usr/bin/env python3
"""Ads for the jam tool (1080x1920), filmed frame by frame so they can't stutter.

Matteo, 2026-12-21: five ads around use cases, a strong visual and audible hook, no camera shake or
pumping on clicks or beats, soft click sounds instead.

  python3 adreel.py <ad id>|all OUTDIR [--site http://localhost:3222] [--stills 0.1,3,8]

The ads are in ads/scripts.py. An ad is a list of scenes; each scene is one continuous take of the real
studio (chordsthatmove.com/jam) in headless Chrome, recorded twice with the same script:
1. sound(): in real time, light, the tab records its own audio.
2. picture(): the page's clock (requestAnimationFrame, performance.now, the AudioContext's currentTime,
   CSS animations) is stepped by exactly 1/30 s per frame and every frame is a sharp screenshot.
compose() then draws camera, cursor, headline and end card, and mixes the clicks under the music.
Needs: playwright, opencv-python-headless, numpy, pillow, scipy, ffmpeg, Chrome.
"""
import asyncio, base64, json, math, os, shutil, subprocess, sys, urllib.parse

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import signal

from demoreel import LOGO, chrome_path, cursor_sprite

ROOT = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(ROOT, "fonts")
SITE = os.environ.get("DEMO_SITE", "https://chordsthatmove.com")
VW, VH, DSF = 720, 1180, 2.5     # the page: narrow, so text and lines are big in 9:16
W, H, FPS, SR = 1080, 1920, 30, 48000
PY, PH = 470, 1130               # where the page sits in the video: full width, y and height
SHOT = DSF                       # screenshots come at 1x unless a scale is asked for
END = 2.6                        # seconds of end card
PINK = (255, 122, 168)
KEYS_EARLY = 0.045               # the Keys synth has its own, faster AudioContext: in the sound pass it is played this much later
LEAD = 0.055                     # the player starts the music this long after Play

INIT = r"""
(() => {
  try { sessionStorage.setItem('ctm_session', 'demo@chordsthatmove.com'); sessionStorage.setItem('ctm_feedback_asked', '1');
        sessionStorage.setItem('ctm_theme', '%(theme)s'); } catch (e) {}
  let seed = %(seed)d;   // both passes must shuffle alike
  Math.random = () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), seed | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  // ---- the steppable clock ----
  const V = window.__V = { on: false, t: 0, q: [], id: 1e6 };
  const raf = window.requestAnimationFrame.bind(window), caf = window.cancelAnimationFrame.bind(window), now = performance.now.bind(performance);
  window.requestAnimationFrame = cb => V.on ? (V.q.push([++V.id, cb]), V.id) : raf(cb);
  window.cancelAnimationFrame = id => { V.q = V.q.filter(e => e[0] !== id); caf(id); };
  performance.now = () => V.on ? V.p0 + V.t : now();
  const d = Object.getOwnPropertyDescriptor(BaseAudioContext.prototype, 'currentTime'), base = new WeakMap();
  Object.defineProperty(BaseAudioContext.prototype, 'currentTime', { configurable: true, get() {
    if (!V.on) return d.get.call(this);
    if (!base.has(this)) base.set(this, d.get.call(this) - V.t / 1000);
    return base.get(this) + V.t / 1000; } });
  for (const k of ['outputLatency', 'baseLatency']) { const o = Object.getOwnPropertyDescriptor(AudioContext.prototype, k);
    if (o) Object.defineProperty(AudioContext.prototype, k, { configurable: true, get() { return V.on ? 0.001 : o.get.call(this); } }); }
  V.start = () => { V.p0 = now(); V.on = true; };
  V.step = ms => { V.t += ms; const q = V.q; V.q = []; for (const [, cb] of q) { try { cb(V.p0 + V.t); } catch (e) { console.error(e); } }
    for (const a of document.getAnimations()) { try { a.pause(); const end = a.effect.getComputedTiming().endTime; const c = (a.currentTime || 0) + ms; if (c >= end) a.finish(); else a.currentTime = c; } catch (e) {} } };
  // ---- finding things ----
  const vis = e => !!e && e.getClientRects().length > 0;
  const lab = b => (b.getAttribute('aria-label') || b.textContent || '').trim().replace(/\s+/g, ' ');
  window.__find = sel => {
    const [kind, ...r] = sel.split(':'), arg = r.join(':');
    const B = [...document.querySelectorAll('button')].filter(vis);
    const pop = [...document.querySelectorAll('[role="dialog"]')].filter(vis).pop();
    if (kind === 'btn') return B.find(b => lab(b) === arg) || B.find(b => lab(b).startsWith(arg));
    if (kind === 'sel') { const s = [...document.querySelectorAll('select')].find(s => (s.getAttribute('aria-label') || '') === arg || (s.parentElement.textContent || '').includes(arg)); return s && s.parentElement; }
    if (kind === 'chord') return document.querySelectorAll('[data-chord-cell]')[+arg];
    if (kind === 'chip') { const m = pop ? [...pop.querySelectorAll('button')].filter(b => lab(b).split(',')[0] === arg) : []; return m[m.length - 1]; }
    if (kind === 'make') { const m = pop ? [...pop.querySelectorAll('button')].filter(b => lab(b).split(',')[0] === arg) : []; return m[0]; }
    if (kind === 'submit') return pop && pop.querySelector('button[type="submit"]');
    if (kind === 'lines') return [...document.querySelectorAll('svg')].find(s => s.querySelector('clipPath rect'));
    if (kind === 'css') return [...document.querySelectorAll(arg)].filter(vis)[0];
    if (kind === 'text') return [...document.querySelectorAll('button,p,h2,label,legend,span')].filter(vis).find(e => lab(e).includes(arg));
  };
  window.__rect = sel => { const e = window.__find(sel); if (!e) return null; const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
  window.__head = () => { const s = window.__find('lines'); if (!s) return null; const l = [...s.querySelectorAll('line')].pop(); if (!l) return null; const r = l.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
  window.__setsel = (name, v) => { const p = window.__find('sel:' + name), s = p && p.querySelector('select'); if (!s) return false;
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, v); s.dispatchEvent(new Event('change', { bubbles: true })); return true; };
  window.__range = (sel, v) => { const e = window.__find(sel); if (!e) return false; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, String(v)); e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); return true; };
})();
"""

CAPTURE = r"""() => new Promise(resolve => { const b = document.createElement('button'); b.id = '__cap'; b.style.cssText = 'position:fixed;left:0;top:0;width:9px;height:9px;opacity:0.01;z-index:99999';
  b.onclick = async () => { try {
    const st = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 2 }, audio: { suppressLocalAudioPlayback: false, echoCancellation: false, noiseSuppression: false, autoGainControl: false }, preferCurrentTab: true });
    const rec = new MediaRecorder(new MediaStream(st.getAudioTracks()), { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 320000 });
    const ch = []; rec.ondataavailable = e => e.data.size && ch.push(e.data); window.__chunks = ch; window.__rec = rec; window.__st = st;
    rec.onstart = () => { window.__t0 = performance.now(); b.remove(); resolve({ ok: st.getAudioTracks().length }); }; rec.start(200);
  } catch (e) { b.remove(); resolve({ error: String(e) }); } }; document.body.appendChild(b); })"""
STOP = r"""async () => { const r = window.__rec; await new Promise(res => { r.onstop = res; r.stop(); }); window.__st.getTracks().forEach(t => t.stop());
  const u = new Uint8Array(await new Blob(window.__chunks).arrayBuffer()); let s = ''; for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode(...u.subarray(i, i + 32768)); return btoa(s); }"""


def log(*a): print(*a, flush=True)


async def open_page(p, sc, site):
    args = ["--auto-accept-this-tab-capture", "--autoplay-policy=no-user-gesture-required", "--no-sandbox", "--hide-scrollbars",
            "--audio-buffer-size=4096", "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows"]
    b = await p.chromium.launch(executable_path=chrome_path(), headless=True, args=args, ignore_default_args=["--mute-audio"])
    ctx = await b.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=sc.get("_dsf", 1), accept_downloads=True)
    await ctx.add_init_script(INIT % {"theme": sc.get("theme", "night"), "seed": sc.get("seed", 1)})
    pg = await ctx.new_page()
    pg.on("pageerror", lambda e: log("page error:", str(e)[:200]))
    q = {"t": sc["title"], "k": sc["key"], "bpm": sc["bpm"], "s": sc["sound"], "c": "_".join(sc["chords"])}
    if sc.get("intro"): q["u"] = 1
    await pg.goto(site.rstrip("/") + "/jam?" + urllib.parse.urlencode(q), wait_until="networkidle", timeout=60000)
    await pg.add_style_tag(content="nextjs-portal{display:none!important} *{cursor:none!important;caret-color:transparent!important} button:focus-visible,select:focus-visible{outline:none!important}")
    await pg.wait_for_selector('button[aria-label="Play"]', timeout=20000)
    await pg.wait_for_timeout(1200)   # fonts, the engine
    for name, v in sc.get("set", {}).items():
        if not await pg.evaluate("([n, v]) => window.__setsel(n, v)", [name, v]): raise SystemExit(f"no select {name!r}")
        await pg.wait_for_timeout(80)
    if "glide" in sc: await pg.evaluate("v => window.__range('css:input[type=range]', v)", round(1000 * math.log(sc["glide"] / 0.04) / math.log(30)))   # the slider is logarithmic
    for name, on in sc.get("toggles", {}).items():
        e = await pg.evaluate("n => { const b = window.__find('btn:' + n); return b ? b.getAttribute('aria-pressed') : 'missing'; }", name)
        if e == "missing": raise SystemExit(f"no toggle {name!r}")
        if (e == "true") != on: await pg.evaluate("n => window.__find('btn:' + n).click()", name)
        await pg.wait_for_timeout(80)
    for a in sc.get("before", []): await act(pg, a, []); await pg.wait_for_timeout(400)
    if sc.get("before"): await pg.wait_for_timeout(2500)   # let any sound from the setup die away
    await pg.evaluate("y => { document.activeElement && document.activeElement.blur(); window.scrollTo(0, y); }", sc.get("scroll", 0))
    await pg.wait_for_timeout(300)
    return b, pg


async def act(pg, e, done):
    """Does one event of the script. e = dict(do=..., at=selector, ...). Returns its rect."""
    do, sel = e["do"], e.get("at")
    r = await pg.evaluate("s => window.__rect(s)", sel) if sel else None
    if sel and not r:
        labs = await pg.evaluate("() => [...document.querySelectorAll('button')].filter(b => b.offsetParent).map(b => (b.getAttribute('aria-label') || b.textContent).trim().slice(0, 24)).join(' | ')")
        raise SystemExit(f"can't find {sel!r}: {labs}")
    if do == "click": await pg.mouse.click(r[0] + r[2] / 2, r[1] + min(r[3], 44) / 2)
    elif do == "pick": await pg.evaluate("([n, v]) => window.__setsel(n, v)", [sel[4:], e["value"]])
    elif do == "range": await pg.evaluate("([s, v]) => window.__range(s, v)", [sel, e["value"]])
    elif do == "down": await pg.keyboard.down(e["key"])
    elif do == "up": await pg.keyboard.up(e["key"])
    elif do == "drag":
        x, y = r[0] + e.get("grab", 60), r[1] + 12
        await pg.mouse.move(x, y); await pg.mouse.down(); await pg.mouse.move(x + e["dx"], y + e["dy"], steps=4); await pg.mouse.up()
    elif do == "js": await pg.evaluate(e["js"])
    done.append({**{k: v for k, v in e.items() if k != "js"}, "rect": r})
    return r


def timeline(sc):
    """Play comes first, at 0; times are seconds after it."""
    return sorted([{"t": 0, "do": "click", "at": "btn:Play", "quiet": True}] + sc["events"], key=lambda e: e["t"])


async def sound(p, sc, site, path):
    b, pg = await open_page(p, {**sc, "_dsf": 1}, site)
    cap = asyncio.ensure_future(pg.evaluate(CAPTURE))
    await pg.wait_for_selector("#__cap", state="attached"); await pg.click("#__cap", force=True)
    info = await cap
    if "error" in info: raise SystemExit("tab capture: " + info["error"])
    now = lambda: pg.evaluate("(performance.now() - window.__t0) / 1000")
    t0, done = 0.6, []
    for e in timeline(sc):
        dt = t0 + e["t"] + (KEYS_EARLY if e["do"] in ("down", "up") else 0) - await now()
        if dt > 0.004: await asyncio.sleep(dt - 0.003)
        if e["t"] == 0: t0 = await now()
        await act(pg, e, done)
        late = await now() - t0 - e["t"]
        if late > 0.12: log(f"  sound pass: {e.get('at') or e.get('key')} {late * 1000:.0f} ms late")
    await asyncio.sleep(max(0, t0 + sc["len"] + END + 0.8 - await now()))
    open(path + ".webm", "wb").write(base64.b64decode(await pg.evaluate(STOP)))
    await b.close()
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path + ".webm", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.float32).reshape(-1, 2)
    # t0 is the Play click; find the first sound after it to line the two passes up exactly
    env = np.abs(x).max(1); i0 = int(max(0, t0 - 0.05) * SR); thr = 0.02 * env.max()
    on = i0 + int(np.argmax(env[i0:] > thr))
    log(f"  sound: first sound {on / SR - t0:+.3f} s after Play")
    # the first sound sits at LEAD + the capture's delay, always 0.25 s; a soft or an early sound would fool the search
    return x, int((t0 + 0.25) * SR)


async def picture(p, sc, site, outdir, stills=None):
    b, pg = await open_page(p, {**sc, "_dsf": DSF}, site)
    cdp = await pg.context.new_cdp_session(pg)
    shutil.rmtree(outdir, ignore_errors=True); os.makedirs(outdir)
    await pg.evaluate("() => window.__V.start()")
    ev, done, frames = timeline(sc), [], []
    watch = sorted({k[2] for k in sc["cam"] if isinstance(k[2], str) and k[2] != "head"} | {e["at"] for e in ev if e.get("at")})
    n = int(round(sc["len"] * FPS))
    for i in range(n + 1):
        t = i / FPS
        while ev and ev[0]["t"] <= t + 1e-6:
            e = ev.pop(0); await act(pg, e, done); await pg.wait_for_timeout(120 if i == 0 else 40)
        await pg.evaluate("ms => window.__V.step(ms)", 1000 / FPS)
        await pg.wait_for_timeout(8)
        if stills and i not in stills: continue
        shot, info = await asyncio.gather(
            cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 92, "optimizeForSpeed": True, "clip": {"x": 0, "y": 0, "width": VW, "height": VH, "scale": SHOT}}),
            pg.evaluate("w => ({ head: window.__head(), r: Object.fromEntries(w.map(s => [s, window.__rect(s)])), c: (c => ['bg', 'fg', 'muted', 'accent'].map(k => c.getPropertyValue('--color-' + k).trim()))(getComputedStyle(document.documentElement)) })", watch))
        open(f"{outdir}/{i:05d}.jpg", "wb").write(base64.b64decode(shot["data"]))
        frames.append({"i": i, **info})
    await b.close()
    return {"events": done, "frames": frames}


# ----------------------------------------------------------------- compose --
def font(name, size): return ImageFont.truetype(os.path.join(FONTS, name), size)


F_HEAD, F_WORD = font("Inter-SemiBold.otf", 96), font("Inter-SemiBold.otf", 32)
F_PILL, F_URL = font("JetBrainsMono-Medium.ttf", 32), font("JetBrainsMono-Medium.ttf", 38)
F_END, F_TAG = font("Inter-SemiBold.otf", 104), font("Inter-Medium.otf", 46)


def rgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def ease(x):
    x = min(1.0, max(0.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def tracked(d, x, y, s, f, fill, tr):
    for ch in s:
        d.text((x, y), ch, font=f, fill=fill); x += d.textlength(ch, font=f) + tr
    return x


def width(d, s, f, tr): return sum(d.textlength(c, font=f) + tr for c in s) - (tr if s else 0)


def headline(img, lines, fg, accent, a, y=196, f=F_HEAD, tr=-4.0, step=108):
    """Centred lines; *word* is in the accent colour."""
    if a <= 0: return
    lay = Image.new("RGBA", (W, step * len(lines) + 60), fg + (0,)); d = ImageDraw.Draw(lay)
    for j, ln in enumerate(lines):
        x = (W - width(d, ln.replace("*", ""), f, tr)) / 2
        for k, part in enumerate(ln.split("*")):
            x = tracked(d, x, 14 + j * step, part, f, (accent if k % 2 else fg) + (255,), tr)
    if a < 1: lay.putalpha(lay.getchannel("A").point(lambda v: int(v * a)))
    img.alpha_composite(lay, (0, int(y)))


def logo(img, x, y, h, a=1.0):
    s = h / 120; k = 4
    lay = Image.new("RGBA", (int(h * k), int(h * k)), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    for col, pts in LOGO:
        P = pts
        if len(pts) == 4:   # flat, S-curve, flat
            (x0, y0), (x1, y1), (x2, y2), (x3, y3) = pts
            c = [(x1 + (x2 - x1) * u, y1 + (y2 - y1) * u * u * (3 - 2 * u)) for u in np.linspace(0, 1, 24)]
            P = [(x0, y0)] + c + [(x3, y3)]
        q = [(px * s * k, py * s * k) for px, py in P]; w = 8 * s * k
        d.line(q, fill=col + (255,), width=int(w), joint="curve")
        for px, py in (q[0], q[-1]): d.ellipse([px - w / 2, py - w / 2, px + w / 2, py + w / 2], fill=col + (255,))
    lay = lay.resize((int(h), int(h)), Image.LANCZOS)
    if a < 1: lay.putalpha(lay.getchannel("A").point(lambda v: int(v * a)))
    img.alpha_composite(lay, (int(x), int(y)))


def click_sound(seed=0, key=False):
    """A soft mouse click (press + release), or a duller key tap."""
    r = np.random.default_rng(seed); n = int(0.12 * SR); t = np.arange(n) / SR; y = np.zeros(n)
    for at, g in ((0, 1.0), (0.062, 0.55)):
        u = np.maximum(0, t - at); on = t >= at
        y += on * g * (r.standard_normal(n) * np.exp(-u / 0.0011) * 0.7 + np.sin(2 * np.pi * (1150 if not key else 420) * u) * np.exp(-u / (0.0035 if not key else 0.006)) * 0.6)
    y = signal.sosfilt(signal.butter(2, 5200 if not key else 2200, "low", fs=SR, output="sos"), y)
    return y / np.abs(y).max()


def limit(y, top=0.8):
    """A look-ahead limiter: turns the few peaks above `top` down smoothly (AAC needs the headroom)."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    g = np.minimum(1, top / np.maximum(np.abs(y).max(1), 1e-9)); n = int(0.012 * SR)
    return y * uniform_filter1d(minimum_filter1d(g, 2 * n), n)[:, None]


def tick(hi):
    t = np.arange(int(0.09 * SR)) / SR
    return np.sin(2 * np.pi * (1900 if hi else 1400) * t) * np.exp(-t / 0.012)


def metronome_scene(sc):
    """A drawn opening: a lone metronome. Returns (frame function, stereo sound)."""
    beat = 60 / sc["bpm"]; n = int(sc["len"] * SR); x = np.zeros((n, 2), np.float32)
    for b in range(int(round(sc["len"] / beat))):
        k = tick(b % 4 == 0); i = int(b * beat * SR); m = min(len(k), n - i); x[i:i + m] += 0.5 * k[:m, None]

    def draw(t):
        img = Image.new("RGBA", (W, H), rgb("#0B0B10") + (255,)); S = 2
        lay = Image.new("RGBA", (W * S, 900 * S), (242, 242, 245, 0)); d = ImageDraw.Draw(lay)
        cx, cy, L = W / 2, 780, 620   # an inverted pendulum, at its far end on every tick
        a = math.radians(27) * math.cos(math.pi * t / beat)
        px, py = cx + L * math.sin(a), cy - L * math.cos(a)
        d.line([(cx * S, cy * S), (px * S, py * S)], fill=(242, 242, 245, 255), width=7 * S)
        wx, wy = cx + 0.72 * L * math.sin(a), cy - 0.72 * L * math.cos(a)
        d.ellipse([(wx - 34) * S, (wy - 34) * S, (wx + 34) * S, (wy + 34) * S], fill=(242, 242, 245, 255))
        d.line([(cx - 190) * S, cy * S, (cx + 190) * S, cy * S], fill=(110, 110, 124, 255), width=6 * S)
        img.alpha_composite(lay.resize((W, 900), Image.LANCZOS), (0, 620))
        return img
    return draw, x


def camera(sc, fr, t):
    """(zoom, x, y) in page px. A key is (time, zoom, target[, dx, dy]); the target is 'head' (the playhead),
    a selector, or (x, y)."""
    def aim(k):
        tg = k[2]; dx, dy = (k[3], k[4]) if len(k) > 3 else (0, 0)
        if tg == "head": r = fr["head"]
        elif isinstance(tg, str): r = fr["r"].get(tg) or aim.last.get(tg)
        else: return k[1], tg[0] + dx, tg[1] + dy
        if isinstance(tg, str) and r: aim.last[tg] = r
        return k[1], r[0] + r[2] / 2 + dx, r[1] + r[3] / 2 + dy
    aim.last = sc.setdefault("_last", {})
    K = sc["cam"]
    if t <= K[0][0]: return aim(K[0])
    for a, b in zip(K, K[1:]):
        if t <= b[0]:
            p = ease((t - a[0]) / (b[0] - a[0])); A, B = aim(a), aim(b)
            return tuple(u + (v - u) * p for u, v in zip(A, B))
    return aim(K[-1])


def compose(ad, takes, out, stills=None):
    enc = None
    if not stills:
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                                "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", out + ".v.mp4"], stdin=subprocess.PIPE)
    fade = np.ones((PH, 1, 1), np.float32); k = np.linspace(0, 1, 70) ** 1.5
    fade[:70, 0, 0] = k; fade[-70:, 0, 0] = k[::-1]
    cur0 = cursor_sprite(); got = {}; T = 0.0; fx = []; music = []
    n_total = 0
    for si, (sc, take) in enumerate(zip(ad["scenes"], takes)):
        last_scene = si == len(ad["scenes"]) - 1
        n = int(round(sc["len"] * FPS)); extra = int(END * FPS) if last_scene else 0
        if sc.get("kind") == "metronome": draw, snd = metronome_scene(sc); music.append(snd)
        else:
            x, on = take["sound"]; m = int((n + extra) / FPS * SR); seg = x[on:on + m]
            music.append(np.pad(seg, ((0, max(0, m - len(seg))), (0, 0))))
            ev = [{**e, "v": e["t"] - LEAD} for e in take["pic"]["events"] if not e.get("quiet")]
            pts = [e for e in ev if e["do"] in ("click", "pick", "range") and e["rect"] and not e.get("hidden")]
            for j, e in enumerate(ev):
                if e["do"] in ("click", "pick", "range") and not e.get("hidden"): fx.append((T + e["v"], click_sound(j), 0.17))
                if e["do"] == "down": fx.append((T + e["v"], click_sound(j, True), 0.06))
            cam = None
        held = None
        for i in range(n + extra):
            t = i / FPS; gt = T + t; ending = t - sc["len"]
            want = stills is None or any(abs(gt - s) < 0.5 / FPS for s in stills)
            if sc.get("kind") == "metronome":
                if not want: n_total += 1; continue
                img = draw(t); fg, acc, muted, bg = (242, 242, 245), PINK, (138, 138, 153), rgb("#0B0B10")
            else:
                fr = take["pic"]["frames"][min(i + 1, len(take["pic"]["frames"]) - 1)]
                bg, fg, muted, acc = (rgb(c) for c in fr["c"])
                z, cx, cy = camera(sc, fr, t)
                if cam is None or t < 0.02: cam = [z, cx, cy]
                a = 1 - math.exp(-10 / FPS); cam = [c + (v - c) * a for c, v in zip(cam, (z, cx, cy))]
                if not want: n_total += 1; continue
                z, cx, cy = cam; rw = VW / z; rh = rw * PH / W
                cx = min(max(cx, rw / 2), VW - rw / 2); cy = min(max(cy, rh / 2), VH - rh / 2)
                rx, ry, m = cx - rw / 2, cy - rh / 2, W / rw
                if held is None or held[0] != fr["i"]:
                    held = (fr["i"], cv2.cvtColor(cv2.imread(f"{take['dir']}/{fr['i']:05d}.jpg"), cv2.COLOR_BGR2RGB))
                M = np.array([[m / DSF, 0, -rx * m], [0, m / DSF, -ry * m]], np.float32)   # sub-pixel, so slow moves don't judder
                src = held[1]
                page = cv2.warpAffine(src, M, (W, PH), flags=cv2.INTER_AREA if m < DSF * 0.7 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=bg)
                page = (page * fade + np.array(bg, np.float32) * (1 - fade)).astype(np.uint8)
                full = np.empty((H, W, 3), np.uint8); full[:] = bg; full[PY:PY + PH] = page
                img = Image.fromarray(full).convert("RGBA")
                P = lambda x, y: ((x - rx) * m, PY + (y - ry) * m)
                ov = Image.new("RGBA", (W, H), acc + (0,)); od = ImageDraw.Draw(ov); used = False
                for e in pts:   # a quiet ring where the click lands; the picture itself never moves
                    dt = t - e["v"]
                    if 0 <= dt < (0.1 if (e["at"] or "").startswith("chip:") else 0.4):   # after a chip click other chips slide in under it
                        r = e["rect"]; px, py = P(r[0] + r[2] / 2, r[1] + min(r[3], 44) / 2); rad = 16 + 60 * ease(dt / 0.4)
                        od.ellipse([px - rad, py - rad, px + rad, py + rad], outline=acc + (int(230 * (1 - dt / 0.4)),), width=5); used = True
                if used: img.alpha_composite(ov)
                nx = next((e for e in pts if e["v"] + 0.5 >= t), None)   # the cursor: only around clicks
                if nx:
                    j = pts.index(nx); pv = pts[j - 1] if j and nx["v"] - pts[j - 1]["v"] < 2.2 else None
                    c = lambda e: (e["rect"][0] + e["rect"][2] / 2, e["rect"][1] + min(e["rect"][3], 44) / 2)
                    x1, y1 = c(nx); x0, y0 = c(pv) if pv else (x1 + 120, y1 + 150)
                    dep = max(pv["v"] + 0.12, nx["v"] - 0.9) if pv else nx["v"] - 0.9
                    p = ease((t - dep) / max(0.05, nx["v"] - 0.05 - dep))
                    al = 1.0 if pv else min(1, max(0, (t - nx["v"] + 0.95) / 0.25))
                    if not (j + 1 < len(pts) and pts[j + 1]["v"] - nx["v"] < 2.2): al *= min(1, max(0, (nx["v"] + 0.5 - t) / 0.2))
                    if al > 0:
                        s = 62 if not -0.05 <= t - nx["v"] < 0.1 else 54
                        cs = cur0.resize((s, s), Image.LANCZOS)
                        if al < 1: cs.putalpha(cs.getchannel("A").point(lambda v: int(v * al)))
                        px, py = P(x0 + (x1 - x0) * p, y0 + (y1 - y0) * p)
                        if 0 < px < W - s and 0 < py < H - s: img.alpha_composite(cs, (int(px - 3), int(py - 3)))
                for e in ev:
                    if e.get("label") and 0 <= t - e["v"] < e.get("hold", 1.3) and ending < 0:
                        a_ = min(1, (t - e["v"]) / 0.12, (e["v"] + e.get("hold", 1.3) - t) / 0.2); d = ImageDraw.Draw(img); w = d.textlength(e["label"], font=F_PILL) + 64
                        pl = Image.new("RGBA", (int(w), 72), acc + (0,)); pd = ImageDraw.Draw(pl); pd.rounded_rectangle([0, 0, w - 1, 71], 36, fill=acc + (255,))
                        pd.text((32, 14), e["label"], font=F_PILL, fill=bg + (255,)); pl.putalpha(pl.getchannel("A").point(lambda v: int(v * max(0, a_))))
                        img.alpha_composite(pl, (int((W - w) / 2), 1590))
            d = ImageDraw.Draw(img); w = d.textlength("chords that move", font=F_WORD)
            logo(img, (W - w - 58) / 2, 96, 44); d.text(((W - w - 58) / 2 + 58, 98), "chords that move", font=F_WORD, fill=fg)
            for a_, b_, lines in sc["text"]:
                if a_ <= t < b_ and ending < 0.3:
                    fi = 1 if a_ == 0 else ease((t - a_) / 0.16); fo = ease((b_ - t) / 0.12) if b_ < sc["len"] else 1
                    headline(img, lines, fg, acc, min(fi, fo), 196 + (1 - fi) * 16 + (54 if len(lines) == 1 else 0))
            if ending >= 0:
                p = ease(ending / 0.35); card = Image.new("RGBA", (W, H), rgb("#0B0B10") + (255,))
                f_ = lambda s0: ease((ending - s0) / 0.3); fg2 = (242, 242, 245)
                logo(card, W / 2 - 90, 520, 180, f_(0.1))
                headline(card, ["Chords that", "*move* you."], fg2, PINK, f_(0.2), 800, F_END, -5, 116)
                headline(card, [ad["tag"]], (180, 180, 192), PINK, f_(0.35), 1090, F_TAG, -1, 60)
                cd = ImageDraw.Draw(card); cta = "chordsthatmove.com/jam"; w = cd.textlength(cta, font=F_URL) + 88
                pl = Image.new("RGBA", (int(w), 96), PINK + (0,)); pd = ImageDraw.Draw(pl); pd.rounded_rectangle([0, 0, w - 1, 95], 48, fill=PINK + (255,)); pd.text((44, 22), cta, font=F_URL, fill=(11, 11, 16, 255))
                pl.putalpha(pl.getchannel("A").point(lambda v: int(v * f_(0.5)))); card.alpha_composite(pl, (int((W - w) / 2), 1220))
                headline(card, ["Free, in your browser"], (138, 138, 153), PINK, f_(0.6), 1334, font("Inter-Medium.otf", 36), 0, 50)
                card.putalpha(int(255 * p)); img.alpha_composite(card)
            if stills: got[round(gt, 2)] = img.convert("RGB")
            else: enc.stdin.write(img.convert("RGB").tobytes())
            n_total += 1
        T += sc["len"]
    if stills: return got
    enc.stdin.close(); enc.wait()
    # sound: the takes, joined with 20 ms crossfades, to -14 LUFS, then the clicks on top (soft: the music leads)
    f = int(0.02 * SR); y = np.zeros((int(n_total / FPS * SR) + SR, 2)); at = 0
    for sc, m in zip(ad["scenes"], music):
        m = np.array(m, np.float64); m[:f // 4] *= np.linspace(0, 1, f // 4)[:, None]; m[-f:] *= np.linspace(1, 0, f)[:, None]
        y[at:at + len(m)] += m; at += int(sc["len"] * SR)
    y = y[:int(n_total / FPS * SR)]; q = int(1.2 * SR); y[-q:] *= np.linspace(1, 0, q)[:, None] ** 1.3
    from scipy.io import wavfile
    wavfile.write(out + ".m.wav", SR, y.astype(np.float32))
    r = subprocess.run(["ffmpeg", "-i", out + ".m.wav", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
    lufs = float(json.loads(r[r.rindex("{"):])["input_i"]); y *= 10 ** ((-14 - lufs) / 20)
    for t, c, g in fx:
        i = int(max(0, t) * SR); m = min(len(c), len(y) - i); y[i:i + m] += g * c[:m, None]
    wavfile.write(out + ".m.wav", SR, limit(y).astype(np.float32))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out + ".v.mp4", "-i", out + ".m.wav", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", out], check=True)
    os.remove(out + ".v.mp4"); os.remove(out + ".m.wav")
    log(f"{out}: {n_total / FPS:.1f} s, music was {lufs:.1f} LUFS")


async def film(ad, site, work, quiet=False):
    from playwright.async_api import async_playwright
    takes = []
    async with async_playwright() as p:
        for i, sc in enumerate(ad["scenes"]):
            if sc.get("kind") == "metronome": takes.append(None); continue
            d = f"{work}/{ad['id']}-{i}"; log(ad["id"], "scene", i + 1)
            pic = await picture(p, sc, site, d)
            snd = (np.zeros((int((sc["len"] + END + 1) * SR), 2), np.float32), 0) if quiet else await sound(p, sc, site, d)
            takes.append({"pic": pic, "sound": snd, "dir": d})
    return takes


def main():
    sys.path.insert(0, os.path.join(ROOT, "ads"))
    import pickle
    from scripts import ADS
    a = sys.argv[1:]; site = SITE; stills = None; redo = "--recut" not in a
    if "--recut" in a: a.remove("--recut")
    if "--site" in a: i = a.index("--site"); site = a[i + 1]; del a[i:i + 2]
    if "--stills" in a: i = a.index("--stills"); stills = [float(x) for x in a[i + 1].split(",")]; del a[i:i + 2]
    which, out = a; work = os.environ.get("AD_WORK", "/tmp/adwork"); os.makedirs(work, exist_ok=True); os.makedirs(out, exist_ok=True)
    for ad in ADS:
        if which not in ("all", ad["id"]): continue
        cache = f"{work}/{ad['id']}.pkl"
        if redo: takes = asyncio.run(film(ad, site, work)); pickle.dump(takes, open(cache, "wb"))
        else: takes = pickle.load(open(cache, "rb"))
        if stills:
            got = list(compose(ad, takes, "", stills).values()); s = Image.new("RGB", (360 * len(got), 640))
            for i, g in enumerate(got): s.paste(g.resize((360, 640), Image.LANCZOS), (360 * i, 0))
            s.save(f"{out}/{ad['id']}-stills.png")
        else: compose(ad, takes, f"{out}/{ad['id']}.mp4")


if __name__ == "__main__": main()
