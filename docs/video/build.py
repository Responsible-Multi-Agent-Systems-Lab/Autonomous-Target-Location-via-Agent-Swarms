"""Builds the demo video from the line sheet, the voice files and the real demo page.

    gh release upload voices docs/video/audio/* --clobber
    git tag video-<name> && git push origin video-<name>
    gh release download voices --pattern "demo-video*"

GitHub Actions does all the work. The voice files and the finished video stay in a draft release
called voices, because the repository is public and a draft is visible only to its members.
Without options, everything runs on this machine.

Voice files go in docs/video/audio/, named as the line sheet says. A missing one is replaced by a
computer voice and the output is called draft. Every clip is stretched to fit its voice file.
Needs Windows for the computer voice, Google Chrome and ffmpeg. Output goes to docs/video/out/.
"""
import argparse
import csv
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from swarm.web import Server, make_handler

OUT, AUDIO, TIMES = HERE / "out", HERE / "audio", HERE / "times.json"
FPS, LEAD, TAIL, LIMIT = 30, .5, .7, 300
DEMO = "failures-in-search-and-rescue.vercel.app"
CODE = "github.com/Responsible-Multi-Agent-Systems-Lab/<br>Autonomous-Target-Location-via-Agent-Swarms"


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


def seconds(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]))


def line_sheets():
    text = (HERE / "aryaman.md").read_text(encoding="utf-8")
    return {name: said.strip() for name, said in re.findall(r"File name: `([^`]+)`.*?^> (.+?)$", text, re.S | re.M)}


def voice(name, said):
    """The trimmed, levelled voice file, and whether it is a real recording."""
    found = [p for p in AUDIO.glob(name + ".*")] if AUDIO.exists() else []
    raw = found[0] if found else OUT / f"{name}.tts.wav"
    if not found:
        quoted = said.replace("'", "''")
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        f"$s.SelectVoice('Microsoft David Desktop'); $s.SetOutputToWaveFile('{raw}'); $s.Speak('{quoted}'); $s.Dispose()"], check=True)
    wav = OUT / f"{name}.wav"
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05"
    ff("-i", raw, "-af", f"{trim},areverse,{trim},areverse,loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", 48000, "-ac", 1, wav)
    return wav, bool(found)


def when(marks, place):
    """The time a character of the line is spoken, between the nearest words with a known time."""
    for (p0, t0), (p1, t1) in zip(marks, marks[1:]):
        if place <= p1:
            return t0 + (t1 - t0) * (place - p0) / (p1 - p0)


# Drawn over the demo's own picture: the message lines in use, or the robots that believe the lie.
MARK = """(kind, q, t) => {
  $('#comm').style.boxShadow = kind == 'links' ? `0 0 0 5px rgba(255,255,255,${q})` : '';
  if (q) panes.forEach((p, i) => { const v = view(i); for (const o of p.views) {
    const g = o.c.getContext('2d'), { cx, cy, s, tilt, n } = o.ground, ca = Math.cos(o.flat ? 0 : angle), sa = Math.sin(o.flat ? 0 : angle);
    const feet = v.pos.map(([x, y], k) => { const a = x + .5 + Math.cos(k * 2.4) * .42 - n / 2, b = y + .5 + Math.sin(k * 2.4) * .42 - n / 2; return [cx + (a * ca - b * sa) * s, cy + (a * sa + b * ca) * tilt * s]; });
    g.lineWidth = Math.max(1.5, s * .16); g.strokeStyle = `rgba(255,255,255,${.6 * q})`;
    if (kind == 'links') for (const [a, b] of v.now.links) { g.beginPath(); g.moveTo(...feet[a]); g.lineTo(...feet[b]); g.stroke(); }
    g.lineWidth = Math.max(1.5, s * .2); g.strokeStyle = kind == 'links' ? `rgba(255,255,255,${q})` : `rgba(255,192,74,${q})`;
    const size = s * (1.25 + .25 * Math.sin(t * 7));
    for (const k of kind == 'links' ? feet.keys() : v.fooled) { g.beginPath(); g.ellipse(...feet[k], size, size * tilt, 0, 0, 7); g.stroke(); }
  } });
}"""


class Shot:
    """One part of the video: the stage page, the demo inside it, and the time of each spoken phrase."""

    def __init__(self, page, name, said, spoken):
        self.page, self.name, self.said, self.marks = page, name, said, spoken["marks"]
        self.frames = round((LEAD + spoken["seconds"] + TAIL) * FPS)
        self.end = self.frames / FPS
        self.events, self.path, self.clock, self.mark = [], [], lambda t: 0, None

    def cue(self, phrase):
        assert self.said.count(phrase) == 1, (self.name, phrase)
        return LEAD + when(self.marks, self.said.index(phrase))

    def layout(self, kind, text="", strip="", css=""):
        def fill(html):
            return re.sub(r'(data-(?:in|out|grow))="([^"]*)"', lambda m: f'{m[1]}="{self.cue(m[2]) if m[2] else 0}"', html)
        self.page.evaluate("""([k, text, strip]) => { document.body.className = k;
            document.querySelector('#text').innerHTML = text; document.querySelector('#strip').innerHTML = strip; }""", [kind, fill(text), fill(strip)])
        if kind == "slide":
            self.demo = None
            return
        self.page.evaluate("document.querySelector('iframe').src = '/demo'")
        self.page.wait_for_function("document.querySelector('iframe').contentWindow.document.querySelector('#now')?.textContent")
        self.demo = next(f for f in self.page.frames if f.url.endswith("/demo"))
        self.ready()
        self.demo.evaluate("""css => { requestAnimationFrame = () => 0;
            document.head.append(Object.assign(document.createElement('style'), { textContent: '#tip { display: none !important } ' + css })); }""", f"#legend, .result {{ font-size: {22 if kind == 'split' else 26}px !important }} " + css)

    def ready(self):
        self.demo.wait_for_function("run && run.ended", timeout=60_000)

    def setup(self, **state):
        self.demo.evaluate("""s => { Object.assign(state, s); placing = false; for (const k of ['failure', 'comm']) $('#' + k).value = state[k]; start(); }""", state)
        self.ready()

    def last(self):
        return self.demo.evaluate("run.ticks.length - 1")

    def ticks(self, *points):
        """The clock passes through (time, tick) points, with straight lines between them."""
        def clock(t):
            for (t0, k0), (t1, k1) in zip(points, points[1:]):
                if t < t1:
                    return k0 + (k1 - k0) * max(0, t - t0) / (t1 - t0)
            return points[-1][1]
        self.clock = clock

    def play_from(self, t0, rate):
        last = self.last()
        self.clock = lambda t: min(last, max(0, t - t0) * rate)

    def middle(self, selector):
        b = self.demo.locator(selector).bounding_box()
        return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2

    def on(self, t, do):
        self.events.append((t, do))

    def move(self, t0, t1, where):
        """The pointer glides to where() between the two times."""
        self.path.append([t0, t1, where, None, None])

    def pointer(self, t):
        spot = self.spot
        for step in self.path:
            t0, t1, where, start, stop = step
            if t0 <= t:
                if stop is None:
                    step[3], step[4] = self.spot, where()
                q = min(1, (t - t0) / (t1 - t0))
                q = q * q * (3 - 2 * q)
                spot = [a + (b - a) * q for a, b in zip(step[3], step[4])]
        self.spot = spot
        self.page.mouse.move(*spot)
        self.page.evaluate("p => cursor(...p)", spot)

    def click(self, starts_run=False, rate=14):
        def do():
            self.page.mouse.down()
            self.page.mouse.up()
            if starts_run:
                self.ready()
                self.play_from(self.now, rate)
        return do

    def render(self, path, fade_in=True, fade_out=True, only=None):
        pipe = None if only is not None else subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-", "-c:v", "libx264",
             "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "2", str(path)], stdin=subprocess.PIPE)
        self.spot, events = (1500, 700), sorted(self.events, key=lambda e: e[0])
        for i in range(self.frames):
            t = self.now = i / FPS
            if self.path:
                self.pointer(t)
            while events and events[0][0] <= t:
                events.pop(0)[1]()
            if only is not None and i not in only:
                continue
            fade = max(1 - t / .35 if fade_in else 0, 1 - (self.end - 1 / FPS - t) / .35 if fade_out else 0, 0)
            self.page.evaluate("a => at(...a)", [t, fade])
            if self.demo:
                # The slow turn of the 3D model keeps the picture alive while the clock waits.
                self.demo.evaluate("([k, t, a]) => { if (!run) return; run.fast = false; run.clock = Math.min(k, run.ticks.length - 1); angle = a; render(t); }",
                                   [self.clock(t), t, .62 + .10 * (t / self.end)])
                if self.mark:
                    kind, t0, t1 = self.mark
                    self.demo.evaluate(f"a => ({MARK})(...a)", [kind, max(0, min(1, (t - t0) / .3, (t1 - t) / .3)), t])
            shot = self.page.screenshot(type="jpeg", quality=96)
            if pipe:
                pipe.stdin.write(shot)
            else:
                (OUT / f"{self.name}-{i:04d}.jpg").write_bytes(shot)
        if pipe:
            pipe.stdin.close()
            assert pipe.wait() == 0


ONE = "body { grid-template-columns: minmax(0, 1fr) !important } #panel, #now { display: none !important } main { grid-template: minmax(0, 1fr) auto / minmax(0, 1fr) !important; padding: 40px !important } "
SOLO, FAULTY = ONE + "section + section { display: none !important }", ONE + "section:has(+ section) { display: none !important }"
WIDE = "body { grid-template-columns: minmax(0, 1fr) !important } #panel { display: none !important }"


def hook(s):
    s.layout("full", strip='<span data-in="" data-out="Watch the others">Same robots. Same map. Three are lying.</span><span data-in="Watch the others">Orange robots believe the lie.</span>', css=WIDE)
    s.setup(failure="byzantine", n_faulty=3)
    s.ticks((0, 0), (s.cue("Watch the others"), 12), (s.cue("and they never"), 46), (s.end - .6, 91))
    s.mark = "fooled", s.cue("Watch the others"), s.cue("and they never")


def why(s):
    s.layout("split", """<h1 data-in="">Failures in Search and Rescue</h1>
      <p data-in="" style="margin-top:22px">Aryaman Srivastava<br>Triyansh Agrawal<br>Jayati Deshmukh</p>
      <p class="soft" data-in="" style="margin-top:14px;font-size:26px">BITS Pilani, Hyderabad Campus<br>AAMAS 2027 Demonstration Track</p>
      <div data-in="Robot teams can"><h3>Where robot teams can help</h3></div>
      <p data-in="a factory with">A factory with a gas leak</p><p data-in="a burning">A burning building</p><p data-in="or the ruins">Ruins after an earthquake</p>
      <div data-in="So one failure"><h3>Why failures matter</h3><p>One failure can slow the rescue,<br>or <span class="bad">send the whole team to the wrong place</span>.</p></div>
      <p data-in="We need to know" style="margin-top:12px">Which failures does a team survive?</p>""", css=SOLO)
    # Only the healthy swarm is shown; without liars the legend lists just what is visible.
    s.setup(failure="lossy")
    s.ticks((0, 0), (s.end - 1, 91))


def failures(s):
    items = [("run out of", "silent", "Crash", "no power, the robot stops"), ("Smoke or damage", "biased", "Bad sensor", "smoke or damage, it reads wrong"),
             ("Thick walls", "lossy", "Lost message", "blocked by thick walls"), ("or delay it", "stale", "Late message", "a weak link, old news"), ("And someone", "byzantine", "Liar", "taken over, it spreads a lie")]
    s.layout("split", '<h2 data-in="">What can go wrong</h2><div class="list">' + "".join(f'<p data-in="{cue}"><b class="bad">{name}</b><br><span class="soft" style="font-size:29px">{text}</span></p>' for cue, _, name, text in items)
             + '</div><p data-in="A broken robot" style="margin-top:26px">Broken robots cost time.</p><p data-in="A lying robot" class="bad">A lying robot can cost the rescue.</p>', css=FAULTY)
    s.setup(failure="silent", n_faulty=3)
    s.play_from(0, 12)

    def show(fault):
        def do():
            s.setup(failure=fault)
            s.play_from(s.now, 12)
        return do
    for cue, fault, *_ in items[1:]:
        s.on(s.cue(cue), show(fault))


def features(s):
    s.layout("split", """<h2 data-in="">What you can do</h2><div class="list">
      <p data-in="a healthy swarm">Healthy and faulty, side by side</p><p data-in="You choose what">Five things that can go wrong</p>
      <p data-in="how many robots fail">3 to 30 robots, any number failing</p><p data-in="who hears whom">Four ways to talk</p>
      <p data-in="You can also">Your own place for the leak</p><p data-in="After each run">Results after every run</p></div>
      <div data-in="It is for"><h3>Who it is for</h3><p>Researchers, teachers and students who build resilient systems.</p></div>""")
    s.setup(failure="byzantine", n_faulty=3)
    s.play_from(0, 12)

    def option(select, value):
        return lambda: s.middle(f"#{select} option[value={value}]")

    def choose(select, value, t):
        s.move(t - .9, t - .1, lambda: s.middle("#" + select))
        s.on(t, s.click())
        s.move(t + .35, t + .85, option(select, value))
        s.on(t + 1, s.click(True))

    def thumb(value):
        def where():
            b = s.demo.locator("#n_faulty").bounding_box()
            return b["x"] + 9 + (b["width"] - 18) * (value - 1) / 10, b["y"] + b["height"] / 2
        return where

    def release():
        s.page.mouse.up()
        s.ready()
        s.play_from(s.now, 14)

    choose("failure", "silent", s.cue("You choose what"))
    t = max(s.cue("how many robots fail"), s.cue("You choose what") + 1.1) + .8
    s.move(t - .7, t - .1, thumb(3))
    s.on(t, lambda: s.page.mouse.down())
    s.move(t + .1, t + .6, thumb(5))
    s.on(t + .7, release)
    t = max(t + 1.7, s.cue("who hears whom") + .5)
    choose("comm", "C", t)
    t = max(t + 2, s.cue("You can also") + .9)
    s.move(t - .8, t - .1, lambda: s.middle("#move"))
    s.on(t, s.click())
    s.move(t + .3, t + 1, lambda: open_square(s, 30, 24))
    s.on(t + 1.2, s.click(True))
    # Back to the setting of the paper, played to its end, so the results are on screen while they are named.
    t = max(t + 2.2, s.cue("After each run") - .4)

    def finish():
        s.setup(failure="silent", n_faulty=3, comm="A", source=None)
        s.ticks((s.now, 40), (s.now + 1.6, s.last()))
    s.on(t, finish)


def open_square(s, x, y):
    """The page position of the free square nearest to (x, y) on the healthy swarm's flat map."""
    px, py = s.demo.evaluate("""([x, y]) => { const walls = new Set(run.setup.walls.map(String)), g = panes[0].views[0].ground, c = panes[0].views[0].c, b = c.getBoundingClientRect(), k = c.width / b.width;
        let best, far = 1e9; for (let i = 0; i < g.n; i++) for (let j = 0; j < g.n; j++) { const d = (i - x) ** 2 + (j - y) ** 2; if (!walls.has(i + ',' + j) && d < far) { far = d; best = [i, j]; } }
        return [b.left + (g.cx + (best[0] + .5 - g.n / 2) * g.s) / k, b.top + (g.cy + (best[1] + .5 - g.n / 2) * g.s) / k]; }""", [x, y])
    box = s.page.locator("iframe").bounding_box()
    return box["x"] + px, box["y"] + py


def how(s):
    def step(x, word, small, cue):
        return f'<g data-in="{cue}"><rect x="{x}" y="60" width="166" height="96" rx="8" fill="#34352f" stroke="#ece8de" stroke-width="1.5"/><text x="{x + 83}" y="102" text-anchor="middle" font-size="28" font-weight="700">{word}</text><text x="{x + 83}" y="136" text-anchor="middle" font-size="21" style="fill:#aaa598">{small}</text></g>'

    def fault(x, *rows):
        return f'<path data-in="{rows[0][0]}" d="M{x + 83} 212V190" stroke="#ff7a6e" stroke-width="2.5" marker-end="url(#r)"/>' + "".join(
            f'<text data-in="{cue}" x="{x + 83}" y="{242 + 30 * i}" text-anchor="middle" font-size="24" style="fill:#ff7a6e">{word}</text>' for i, (cue, word) in enumerate(rows))
    told = [("A bad sensor", "Bad sensor", "reads 30 too low, so it can miss the leak"), ("A lost message", "Lost message", "half of all messages never arrive"),
            ("A late message", "Late message", "arrives 5 ticks late, with old news"), ("A liar tells", "Liar", "says the leak is at a false place"), ("The exception", "Crash", "the robot stops: no sensing, no talking, no moving")]
    s.layout("split", f"""<h2 data-in="">How it works</h2><svg viewBox="0 0 556 320" width="556" height="320">
      <defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 8 4 0 8z" fill="#ece8de"/></marker>
      <marker id="r" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 8 4 0 8z" fill="#ff7a6e"/></marker></defs>
      {step(2, "Sense", "nearby squares", "It senses the")}{step(195, "Share", "best claim", "shares its best")}{step(388, "Move", "one square", "and then moves")}
      <g data-in="and then moves" stroke="#ece8de" stroke-width="2" fill="none"><path d="M168 108h25" marker-end="url(#a)"/><path d="M361 108h25" marker-end="url(#a)"/><path d="M471 60V18H85v40" marker-end="url(#a)"/></g>
      {fault(2, ("A bad sensor", "bad sensor"))}{fault(195, ("A lost message", "lost message"), ("A late message", "late message"), ("A liar tells", "liar"))}{fault(388, ("The exception", "crash: stops"), ("The exception", "all three"))}</svg>"""
             + "".join(f'<p data-in="{cue}" style="margin-top:16px;font-size:27px"><b class="bad">{name}:</b> {text}</p>' for cue, name, text in told), css=SOLO)
    s.setup(failure="lossy")
    s.ticks((0, 0), (s.end - 1, 91))


def architecture(s):
    def box(x, y, w, h, title, small, cue, edge="#aaa598"):
        rows = "".join(f'<text x="{x + w / 2}" y="{y + 92 + 34 * i}" text-anchor="middle" font-size="27" style="fill:#aaa598">{line}</text>' for i, line in enumerate(small))
        return f'<g data-in="{cue}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="#262724" stroke="{edge}" stroke-width="2.5"/><text x="{x + w / 2}" y="{y + 52}" text-anchor="middle" font-size="36" font-weight="700">{title}</text>{rows}</g>'

    def inner(x, word):
        return f'<rect x="{x}" y="330" width="136" height="70" rx="8" fill="#34352f" stroke="#ece8de" stroke-width="1.5"/><text x="{x + 68}" y="374" text-anchor="middle" font-size="28">{word}</text>'

    def arrow(d, cue):
        return f'<path data-in="{cue}" d="{d}" stroke="#ece8de" stroke-width="3" fill="none" marker-end="url(#a)"/>'
    s.layout("slide", f"""<h1 data-in="">The whole system</h1><svg viewBox="0 0 1700 850" width="1700" height="850">
      <defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 8 4 0 8z" fill="#ece8de"/></marker></defs>
      {box(0, 270, 330, 230, "Seed", ["map and walls", "place of the leak", "robots that fail"], "A seed fixes")}
      {box(480, 200, 540, 370, "One simulator", ["every robot repeats this loop"], "One simulator", "#6ea8ff")}
      <g data-in="One simulator">{inner(512, "Sense")}{inner(682, "Share")}{inner(852, "Move")}<path d="M648 365h30M818 365h30M920 400v36H580v-32" stroke="#ece8de" stroke-width="2.5" fill="none" marker-end="url(#a)"/>
      <path d="M648 365h28" stroke="#ece8de" stroke-width="2.5" marker-end="url(#a)"/><path d="M818 365h28" stroke="#ece8de" stroke-width="2.5" marker-end="url(#a)"/>
      <text x="750" y="500" text-anchor="middle" font-size="28" style="fill:#ff7a6e">each failure enters at its own step</text></g>
      {box(1180, 80, 500, 230, "Browser demo", ["one map, live", "healthy and faulty", "side by side"], "It feeds this demo")}
      {box(1180, 460, 500, 230, "Experiments", ["100 maps for every failure", "and every way to talk", "results as a table"], "It also feeds")}
      {arrow("M330 385H476", "One simulator")}{arrow("M1020 330C1100 330 1090 195 1176 195", "It feeds this demo")}{arrow("M1020 440C1100 440 1090 575 1176 575", "It also feeds")}
      <text data-in="So what you see" x="850" y="800" text-anchor="middle" font-size="42" style="fill:#6ee196">What you see is what we measure.</text></svg>""")


def one_fault(fault, ticks, caption, result, cue, mark=None):
    """A run of one failure at the paper's demo setting, which ends when the voice reaches cue."""
    def shot(s):
        s.layout("full", strip=f'<span data-in="" data-out="{cue}">{caption}</span><span data-in="{cue}">{result}</span>')
        s.setup(failure=fault, n_faulty=3)
        assert s.last() == ticks, (fault, s.last())
        s.ticks((0, 0), (min(s.cue(cue) + 1, s.end - 1.8), ticks))
        if mark:
            s.mark = "links", s.cue(mark), s.cue(cue)
    return shot


def one_liar(s):
    s.layout("full", strip='<span data-in="" data-out="Robots that believe">1 robot of 12 is lying.</span><span data-in="Robots that believe" data-out="By tick forty-six">Orange: robots that believe the lie.</span><span data-in="By tick forty-six">Tick 46: all 11 honest robots are at the false leak.</span>')
    s.setup(failure="byzantine", n_faulty=1)
    assert s.demo.evaluate("run.ticks.at(-1)[1].trapped") == 46
    s.ticks((0, 0), (s.cue("By tick forty-six"), 46), (s.end - 1, 91))


def rule(s):
    s.layout("full", strip='<span data-in="">New rule: ignore claims about a place you have already checked.</span>')
    s.setup(failure="byzantine", n_faulty=3)
    end, t = s.last(), s.end - .5
    # The button only exists once the page has drawn the fooled swarm.
    s.demo.evaluate("k => { run.clock = k; render(0); }", end)
    s.ticks((0, 0), (t - 1.5, end))
    s.move(t - 2.5, t - .2, lambda: s.middle("#check"))
    s.on(t, s.click(True, 0))


def recovery(s):
    s.layout("full", strip='<span data-in="" data-out="and keep searching">Three liars, and robots that double-check.</span><span data-in="and keep searching" data-out="It takes much">Still searching (fast forward)</span><span data-in="It takes much">They find the real leak at tick 462. Healthy: 91.</span>')
    s.setup(failure="byzantine", n_faulty=3, check=True)
    assert s.last() == 462
    s.ticks((0, 0), (s.cue("and keep searching"), 60), (s.cue("It takes much"), 462))


def rate(part, fault, comm):
    with open(ROOT / "paper/data/robots_30" / part / "summary.csv", newline="") as f:
        r = next(r for r in csv.DictReader(f) if (r["failure_mode"], r["comm_mode"]) == (fault, comm))
    return float(r["converged_pct"]), float(r["converged_lo"]), float(r["converged_hi"])


def results(s):
    x0, wide = 520, 1000
    rows = [(150, "Healthy", rate("main/trust", "none", "A"), "#6ea8ff", "When everyone hears"), (240, "8 crashed", rate("main/trust", "silent", "A"), "#6ea8ff", "even when eight robots"),
            (330, "1 liar", rate("liars_1/trust", "byzantine", "A"), "#ff7a6e", "One liar cuts"), (420, "8 liars, robots check", rate("main/verify", "byzantine", "A"), "#6ee196", "Checking brings"),
            (630, "Nearby only", rate("liars_1/trust", "byzantine", "B"), "#ff7a6e", "Without it"), (720, "Nearby, passed on", rate("liars_1/trust", "byzantine", "C"), "#ff7a6e", "With it, seven")]
    assert [r[2][0] for r in rows] == [100, 100, 12, 100, 49, 7]
    bars = ""
    for y, label, (value, low, high), colour, cue in rows:
        a, b = x0 + wide * low / 100, x0 + wide * high / 100
        bars += f"""<g data-in="{cue}"><text x="{x0 - 28}" y="{y + 39}" text-anchor="end" font-size="34">{label}</text>
          <rect data-grow="{cue}" data-w="{wide * value / 100}" x="{x0}" y="{y}" width="0" height="56" fill="{colour}"/>
          <path d="M{a} {y + 28}H{b}M{a} {y + 17}v22M{b} {y + 17}v22" stroke="#1c1d1b" stroke-width="7"/><path d="M{a} {y + 28}H{b}M{a} {y + 17}v22M{b} {y + 17}v22" stroke="#ece8de" stroke-width="3"/>
          <text x="{max(b, x0 + wide * value / 100) + 24}" y="{y + 42}" font-size="42" font-weight="700">{value:.0f}</text></g>"""
    talk = x0 + wide * rate("main/trust", "none", "none")[0] / 100
    s.layout("slide", f"""<h1 data-in="">30 robots, 100 maps: how often does the swarm find the leak?</h1>
      <svg viewBox="0 0 1700 850" width="1700" height="850" style="margin-top:14px">
      <text data-in="" x="0" y="112" font-size="30" font-weight="700" style="fill:#aaa598">Everyone hears everyone</text>
      <g data-in="Passing messages on"><text x="0" y="592" font-size="30" font-weight="700" style="fill:#aaa598">One liar, robots hear only those nearby</text><path d="M{x0} 610V796" stroke="#aaa598" stroke-width="2"/></g>
      {bars}<g data-in="Robots that never"><path d="M{talk} 128V500" stroke="#ffc04a" stroke-width="4" stroke-dasharray="12 9"/><text x="{talk}" y="112" text-anchor="middle" font-size="30" style="fill:#ffc04a">robots that never talk: {rate("main/trust", "none", "none")[0]:.0f}</text></g>
      <path d="M{x0} 130V500" stroke="#aaa598" stroke-width="2"/>
      <text data-in="" x="{x0}" y="838" font-size="25" style="fill:#aaa598">% of 100 maps where 20 of 30 robots reach the leak within 600 ticks. Thin lines: 95% intervals.</text></svg>""")


def close(s):
    import segno
    code = segno.make("https://" + DEMO, error="m").svg_inline(scale=7, dark="#1c1d1b", light="#ffffff", border=2)
    s.layout("split", f"""<h1 data-in="">Broken robots slow a swarm.</h1><h1 class="bad" data-in="Lying robots stop" style="margin-top:14px">Lying robots stop it.</h1>
      <div data-in="You can hide" style="margin-top:44px"><h3 style="margin-top:0">Try it now</h3>{code}<p style="font-size:27px;margin-top:8px">{DEMO}</p>
      <h3>Code, MIT licence</h3><p style="font-size:22px">{CODE}</p></div>""")
    s.setup(failure="byzantine", n_faulty=3)
    s.play_from(0, 10)
    t = s.cue("You can hide")
    s.move(t - .9, t - .1, lambda: s.middle("#move"))
    s.on(t, s.click())
    t, start = s.cue("choose the failure"), t + .3
    s.move(start, t - .3, lambda: open_square(s, 12, 28))
    s.on(t, s.click(True, 14))


SHOTS = {"01": hook, "02": why, "03": failures, "04": how, "05": architecture, "06": features,
         "07": one_fault("silent", 99, "Crash: 3 of 12 robots stop.", "3 robots crashed: 99 ticks. Healthy: 91.", "The others still"),
         "08": one_fault("biased", 91, "Bad sensors: 3 of 12 robots read 30 too low.", "3 bad sensors: 91 ticks. Healthy: 91.", "so there is no"),
         "09": one_fault("lossy", 91, "Lost messages: each has a 1 in 2 chance to vanish.", "Half the messages lost: 91 ticks. Healthy: 91.", "so the news", "Each robot repeats"),
         "10": one_fault("stale", 94, "Late messages: every message arrives 5 ticks late.", "Late messages: 94 ticks. Healthy: 91.", "The swarm is only"),
         "11": one_liar, "12": rule, "13": recovery, "14": results, "15": close}


def render(numbers, seed, probe):
    from playwright.sync_api import sync_playwright
    server = Server(("127.0.0.1", 0), make_handler(seed))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stage, lines, times = (HERE / "stage.html").read_text(encoding="utf-8"), line_sheets(), json.loads(TIMES.read_text())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for name, said in lines.items():
            if name[:2] not in numbers:
                continue
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.route("**/stage", lambda r: r.fulfill(body=stage, content_type="text/html"))
            page.goto(f"http://127.0.0.1:{server.server_port}/stage")
            shot = Shot(page, name, said, times[name])
            SHOTS[name[:2]](shot)
            only = {round((shot.frames - 1) * q) for q in probe} if probe else None
            # The click at the end of 12 continues straight into 13.
            shot.render(OUT / f"{name}.mp4", fade_in=name[:2] != "13", fade_out=name[:2] != "12", only=only)
            print(name, f"{shot.end:.1f} s", flush=True)
            page.close()
        browser.close()
    server.shutdown()


def stamp(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def assemble(lines, real):
    clips, start, subs, times = [], 0, [], json.loads(TIMES.read_text())
    for name, said in lines.items():
        clip, spoken = OUT / f"{name}.mp4", seconds(OUT / f"{name}.wav")
        length = round((LEAD + spoken + TAIL) * FPS) / FPS
        assert abs(seconds(clip) - length) < .05, f"{name} was rendered for another voice file; render it again"
        ff("-i", OUT / f"{name}.wav", "-af", f"adelay={int(LEAD * 1000)},apad", "-t", length, "-c:a", "pcm_s16le", OUT / f"{name}.pad.wav")
        for m in re.finditer(r"[^.?]+[.?]", said):
            a, b = (start + LEAD + when(times[name]["marks"], p + (said[p:p + 1] == " ")) for p in m.span())
            subs.append(f"{len(subs) + 1}\n{stamp(a)} --> {stamp(b)}\n{m[0].strip()}\n")
        clips.append(name)
        start += length
    for kind in ("mp4", "pad.wav"):
        (OUT / f"list.{kind}.txt").write_text("".join(f"file '{n}.{kind}'\n" for n in clips), encoding="utf-8")
    final = OUT / ("demo-video.mp4" if all(real) else "demo-video-draft.mp4")
    ff("-f", "concat", "-i", OUT / "list.mp4.txt", "-f", "concat", "-i", OUT / "list.pad.wav.txt", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final)
    final.with_suffix(".srt").write_text("\n".join(subs), encoding="utf-8")
    print(f"{final}: {seconds(final):.1f} s, {sum(real)} of {len(real)} parts with a recorded voice")
    assert seconds(final) < LIMIT, "longer than the 5 minutes the call allows"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--parts", nargs="+", default=list(SHOTS), choices=list(SHOTS), help="render only these; the others are reused")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--seed", type=int, default=3)
    p.add_argument("--probe", type=float, nargs="+", help="save stills at these fractions of each part instead of a video")
    p.add_argument("--voices", action="store_true", help="only prepare the voices and write their lengths to times.json")
    p.add_argument("--assemble", action="store_true", help="only join the clips in docs/video/out/ with the voices")
    p.add_argument("--worker", action="store_true", help="only render --parts, with the lengths in times.json")
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.worker:
        return render(args.parts, args.seed, args.probe)
    lines = line_sheets()
    assert [n[:2] for n in lines] == list(SHOTS), "line sheet and shots differ"
    real = [voice(n, said)[1] for n, said in lines.items()]
    if args.assemble:
        return assemble(lines, real)
    times = {n: round(seconds(OUT / f"{n}.wav"), 3) for n in lines}
    TIMES.write_text(json.dumps({n: {"seconds": t, "marks": [[0, 0], [len(lines[n]), t]]} for n, t in times.items()}, indent=1) + "\n", encoding="utf-8")
    if args.voices:
        return print(f"{sum(real)} of {len(real)} parts with a recorded voice; lengths in {TIMES}")
    # Longest first, dealt round, so the workers finish at about the same time.
    order = sorted(args.parts, key=lambda k: -next(len(v) for n, v in lines.items() if n.startswith(k)))
    extra = ["--probe", *map(str, args.probe)] if args.probe else []
    workers = [subprocess.Popen([sys.executable, __file__, "--worker", "--seed", str(args.seed), "--parts", *order[i::args.jobs], *extra])
               for i in range(min(args.jobs, len(order)))]
    if any([w.wait() for w in workers]):
        sys.exit("a part failed to render")
    if not args.probe:
        assemble(lines, real)


if __name__ == "__main__":
    main()
