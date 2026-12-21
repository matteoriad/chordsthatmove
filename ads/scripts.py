"""The ads (see ../adreel.py). One per use case of the jam tool (Matteo, 2026-12-21).

Times are seconds after Play, `bar` is one 4/4 bar. Text: (from, to, [lines]), *accent*.
"""
P = 0.055   # the music starts this long after the Play click


def click(t, at, label=None, **k): return {"t": t, "do": "click", "at": at, "label": label, **k}
def pick(t, name, value, label=None, **k): return {"t": t, "do": "pick", "at": "sel:" + name, "value": value, "label": label, **k}


# 1 ---------------------------------------------------------------- the songwriter: one chord that hurts
bar = 240 / 100
ONE = {"id": "1-songwriter", "tag": "Find the chord your song needs.", "scenes": [
    {"title": "Verse two", "key": "C-major", "bpm": 100, "sound": "lush-pad", "chords": ["F:0.5", "Fm:0.5", "C:1"], "glide": 0.5, "len": 1.5 * bar,
     "events": [], "cam": [(0, 1.75, (200, 455)), (0.45 * bar, 1.75, (205, 455)), (0.8 * bar, 2.0, (330, 455)), (1.5 * bar, 1.75, (440, 455))],
     "text": [(0, 0.5 * bar - 0.05, ["This chord", "is fine."]), (0.5 * bar, 99, ["This one", "*hurts.*"])]},
    {"title": "Verse two", "key": "C-major", "bpm": 100, "sound": "lush-pad", "chords": ["C:1", "Am:1", "F:1", "G:1"], "glide": 0.5, "len": 3.5 * bar,
     "before": [{"do": "js", "js": "() => { const r = window.__rect('lines:'), e = window.__find('lines:'); e.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: r[0] + r[2] * 0.2505, clientY: r[1] + 60 })); }"}],
     "events": [click(0.75, "chord:3", None), click(1.75, "chip:Fm", None), click(2.75, "submit:", "G OUT  ·  Fm IN", hold=1.6)],
     "cam": [(0, 1.0, (360, 560)), (0.6, 1.12, (420, 620)), (2.9, 1.12, (420, 620)), (3.7, 1.3, (420, 510)), (2 * bar + 0.5, 1.5, (460, 490)), (3 * bar - 0.5, 1.5, (460, 490)), (3 * bar + 0.5, 1.0, (360, 540))],
     "text": [(0, 1.55, ["Got a loop", "that’s just fine?"]), (1.55, 2 * bar - 0.05, ["Swap", "*one* chord."]), (2 * bar, 99, ["*There* it is."])]}]}

# 2 ---------------------------------------------------------------- practising alone: a band instead of a click
bar = 240 / 104
TWO = {"id": "2-practice-band", "tag": "Your practice band never sleeps.", "scenes": [
    {"kind": "metronome", "bpm": 104, "len": bar, "text": [(0, 99, ["Still practising", "to *this?*"])]},
    {"title": "Late funk", "key": "A-minor", "bpm": 104, "sound": "organ", "chords": ["Am7:1", "D7:1"], "len": 5 * bar,
     "set": {"Drum style": "funky", "Bass length": "short", "Texture sound": "sample:tex-synth", "Texture": "pulse"}, "toggles": {"Drums": True, "Texture": True}, "theme": "night",
     "events": [click(1.75 * bar, "btn:What to play", None), click(3.35 * bar, "btn:Close", None), pick(4 * bar - 0.1, "Key", "E-minor", "KEY  ·  E MINOR", hold=2)],
     "cam": [(0, 1.45, "head", 110, 0), (0.9 * bar, 1.4, "head", 110, 0), (1.5 * bar, 1.0, (360, 560)), (1.9 * bar, 1.35, (360, 590)), (3.3 * bar, 1.35, (360, 590)), (3.8 * bar, 1.05, (360, 440)), (5 * bar, 1.05, (360, 440))],
     "text": [(0, 1.55 * bar, ["Play to *this.*"]), (1.55 * bar, 3.45 * bar, ["It even shows you", "*what to play.*"]), (3.45 * bar, 99, ["In *any* key."])]}]}

# 3 ---------------------------------------------------------------- no instrument: the laptop is one
bar = 240 / 80; b = bar / 4
MEL = [(0, 1.5, ";"), (1.5, .5, "l"), (2, 1, "k"), (3, 1, "h"), (4, 1.5, "k"), (5.5, .5, "l"), (6, 2, "h"),
       (8, 1, "g"), (9, 1, "k"), (10, 1.5, ";"), (11.5, .5, "l"), (12, 1.5, "l"), (13.5, .5, "j"), (14, 2, "l"), (16, 3, "k")]
THREE = {"id": "3-laptop-piano", "tag": "No piano? No problem.", "scenes": [
    {"title": "No piano", "key": "A-minor", "bpm": 80, "sound": "dream-pad", "chords": ["Am:1", "F:1", "C:1", "G:1"], "len": 4 * bar + 0.9,
     "set": {"Drum style": "mellow"}, "toggles": {"Drums": False}, "theme": "night",
     "before": [click(0, "btn:Keys"), {"do": "drag", "at": "css:[aria-label=Keys]", "dx": -112, "dy": -117, "grab": 12}, {"do": "down", "key": "a"}, {"do": "up", "key": "a"}],
     "events": [e for s, d, k in MEL for e in ({"t": max(0.02, P + s * b - 0.02), "do": "down", "key": k}, {"t": P + (s + d) * b - 0.05, "do": "up", "key": k})] + [click(2 * bar - 0.12, "btn:Drums", "DRUMS")],
     "cam": [(0, 1.42, (360, 905)), (0.9 * bar, 1.48, (360, 905)), (1.5 * bar, 1.0, (360, 662)), (4 * bar, 1.0, (360, 662))],
     "text": [(0, 0.5 * bar, ["This isn’t", "a piano."]), (0.5 * bar, 1.3 * bar, ["It’s a *laptop.*"]), (1.3 * bar, 2 * bar - 0.1, ["Type a melody", "over your chords."]), (2 * bar - 0.1, 99, ["Add drums.", "Now it’s a *song.*"])]}]}

# 4 ---------------------------------------------------------------- the producer: stuck → an idea → MIDI
FOUR = {"id": "4-producer", "tag": "From stuck to your DAW.", "scenes": [
    {"title": "Untitled 47", "key": "C-major", "bpm": 96, "sound": "neon", "chords": ["C:1", "G:1", "Am:1", "F:1"], "len": 12.6, "seed": 5,
     "set": {"Drum style": "groove", "Bass length": "short"}, "toggles": {"Drums": True}, "theme": "night",
     "events": [click(1.5, "btn:Shuffle", "SHUFFLE", hold=1.0), click(3.3, "btn:Shuffle", "SHUFFLE", hold=1.0), click(5.1, "btn:Shuffle", "SHUFFLE", hold=1.0),
                click(8.0, "btn:Export"), click(9.1, "btn:MIDI"), click(10.6, "btn:Save MIDI file", "MIDI  ·  ONE TRACK PER VOICE", hold=2)],
     "cam": [(0, 1.0, (360, 500)), (7.6, 1.0, (360, 500)), (8.5, 1.3, (360, 590)), (12.6, 1.3, (360, 590))],
     "text": [(0, 1.45, ["C, G, Am, F.", "*Again?*"]), (1.5, 3.25, ["Hit *shuffle.*"]), (3.3, 5.05, ["Not this one?", "*Shuffle.*"]), (5.1, 7.6, ["*That* one."]), (7.6, 99, ["Take it to", "your *DAW.*"])]}]}

# 5 ---------------------------------------------------------------- the mood: same chords, four songs
bar = 240 / 88; h = bar / 2
FIVE = {"id": "5-same-four-chords", "tag": "Find the sound of your song.", "scenes": [
    {"title": "One loop", "key": "A-minor", "bpm": 88, "sound": "lush-pad", "chords": ["Am:0.5", "F:0.5", "C:0.5", "G:0.5"], "len": 9 * h, "theme": "night",
     "set": {"Drum style": "groove", "Texture sound": "sample:tex-harp"}, "toggles": {"Texture": False}, "glide": 0.3,
     "events": [{"t": 0.06, "do": "js", "js": "() => 0", "label": "LUSH STRINGS", "hold": h - 0.15},
                pick(h - 0.12, "Sound", "neon", hidden=True), pick(h + P, "Theme", "riso", "NEON HAZE", hidden=True, hold=h - .1),
                pick(2 * h - 0.12, "Sound", "halo-organ", hidden=True), pick(2 * h + P, "Theme", "blueprint", "HALO ORGAN", hidden=True, hold=h - .1),
                pick(3 * h - 0.12, "Sound", "vapor", hidden=True), pick(3 * h + P, "Theme", "chalk", "VAPOR TAPE", hidden=True, hold=h - .1),
                pick(4 * h - 0.12, "Sound", "supersaw", hidden=True), pick(4 * h + P, "Theme", "night", "BRIGHT SUPERSAW", hidden=True, hold=h),
                pick(6 * h - 0.12, "Sound", "velvet", "VELVET STRINGS", hold=1.6), click(7.5 * h, "btn:Texture", "TEXTURE  ·  HARP", hold=1.6)],
     "cam": [(0, 1.0, (360, 480)), (9 * h, 1.0, (360, 480))],
     "text": [(0, 2 * h, ["Same four", "chords."]), (2 * h, 4 * h, ["Four different", "*songs.*"]), (4 * h, 6 * h - .1, ["Which one", "is *yours?*"]), (6 * h - .1, 99, ["Pick a sound.", "Make it *yours.*"])]}]}

ADS = [ONE, TWO, THREE, FOUR, FIVE]
