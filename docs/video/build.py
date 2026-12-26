"""Builds the demo video from the line sheets, the voice files and the real demo page.

    gh release upload voices docs/video/audio/* --clobber
    git tag video-<name> && git push origin video-<name>
    gh release download voices --pattern "demo-video*"

GitHub Actions does all the work. The voice files and the finished video stay in a draft release
called voices, because the repository is public and a draft is visible only to its members.
Without options, everything runs on this machine.

Voice files go in docs/video/audio/, named as the line sheets say. A missing one is replaced by a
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
    lines = {}
    for sheet in ("aryaman.md", "triyansh.md"):
        text = (HERE / sheet).read_text(encoding="utf-8")
        for name, said in re.findall(r"File name: `([^`]+)`.*?^> (.+?)$", text, re.S | re.M):
            lines[name] = said.strip()
    return dict(sorted(lines.items()))


def voice(name, said):
    """The trimmed, levelled voice file, and whether it is a real recording."""
    found = [p for p in AUDIO.glob(name + ".*")] if AUDIO.exists() else []
    raw = found[0] if found else OUT / f"{name}.tts.wav"
    if not found:
        who = "Zira" if "triyansh" in name else "David"
        quoted = said.replace("'", "''")
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        f"$s.SelectVoice('Microsoft {who} Desktop'); $s.SetOutputToWaveFile('{raw}'); $s.Speak('{quoted}'); $s.Dispose()"], check=True)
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
            document.head.append(Object.assign(document.createElement('style'), { textContent: '#tip { display: none !important } ' + css })); }""", css)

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


SOLO = "body { grid-template-columns: minmax(0, 1fr) !important } #panel, #now, section + section { display: none !important } main { grid-template: minmax(0, 1fr) / minmax(0, 1fr) !important; padding: 40px !important }"
WIDE = "body { grid-template-columns: minmax(0, 1fr) !important } #panel { display: none !important }"


def hook(s):
    s.layout("full", strip='<span data-in="" data-out="Watch the others">Same robots. Same map. Three are lying.</span><span data-in="Watch the others">Orange robots believe the lie.</span>', css=WIDE)
    s.setup(failure="byzantine", n_faulty=3)
    s.ticks((0, 0), (s.cue("Watch the others"), 12), (s.cue("and they never"), 46), (s.end - .6, 91))
    s.mark = "fooled", s.cue("Watch the others"), s.cue("and they never")


def problem(s):
    s.layout("split", """<h1 data-in="">Failures in Search and Rescue</h1>
      <p data-in="" style="margin-top:26px">Aryaman Srivastava<br>Triyansh Agrawal<br>Jayati Deshmukh</p>
      <p class="soft" data-in="" style="margin-top:16px;font-size:26px">BITS Pilani, Hyderabad Campus<br>AAMAS 2027 Demonstration Track</p>
      <div data-in="Robot teams find"><h3>The problem</h3><p>Sharing what they sense makes a team faster.</p></div>
      <p data-in="But a message" style="margin-top:10px">The same messages can spread a <span class="bad">mistake</span> or a <span class="bad">lie</span>.</p>
      <div data-in="It is for"><h3>Who it is for</h3><p>Researchers, teachers and students of multi-agent systems.</p></div>""", css=SOLO)
    s.setup(failure="byzantine", n_faulty=3)
    s.ticks((0, 0), (s.end - 1, 91))


def features(s):
    s.layout("split", """<h2 data-in="">What you can do</h2><div class="list">
      <p data-in="A healthy swarm">Healthy and faulty, side by side</p><p data-in="You choose what">Five things that can go wrong</p>
      <p data-in="You choose the total">3 to 30 robots, any number failing</p><p data-in="who hears whom">Four ways to talk</p>
      <p data-in="You can also">Your own place for the leak</p><p data-in="It all runs">In a browser, no network needed</p></div>""")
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
    t = s.cue("how many robots fail") + .9
    s.move(t - .8, t - .1, thumb(3))
    s.on(t, lambda: s.page.mouse.down())
    s.move(t + .1, t + .8, thumb(5))
    s.on(t + .9, release)
    choose("comm", "C", max(t + 2, s.cue("who hears whom") + .5))
    t = s.cue("You can also") + 1.6
    s.move(t - .8, t - .1, lambda: s.middle("#move"))
    s.on(t, s.click())
    s.move(t + .3, t + 1.1, lambda: open_square(s, 30, 24))
    s.on(t + 1.3, s.click(True))


def open_square(s, x, y):
    """The page position of the free square nearest to (x, y) on the healthy swarm's flat map."""
    px, py = s.demo.evaluate("""([x, y]) => { const walls = new Set(run.setup.walls.map(String)), g = panes[0].views[0].ground, c = panes[0].views[0].c, b = c.getBoundingClientRect(), k = c.width / b.width;
        let best, far = 1e9; for (let i = 0; i < g.n; i++) for (let j = 0; j < g.n; j++) { const d = (i - x) ** 2 + (j - y) ** 2; if (!walls.has(i + ',' + j) && d < far) { far = d; best = [i, j]; } }
        return [b.left + (g.cx + (best[0] + .5 - g.n / 2) * g.s) / k, b.top + (g.cy + (best[1] + .5 - g.n / 2) * g.s) / k]; }""", [x, y])
    box = s.page.locator("iframe").bounding_box()
    return box["x"] + px, box["y"] + py


def how(s):
    def step(x, word, small, cue):
        return f'<g data-in="{cue}"><rect x="{x}" y="70" width="166" height="96" rx="8" fill="#34352f" stroke="#ece8de" stroke-width="1.5"/><text x="{x + 83}" y="112" text-anchor="middle" font-size="28" font-weight="700">{word}</text><text x="{x + 83}" y="146" text-anchor="middle" font-size="21" style="fill:#aaa598">{small}</text></g>'

    def fault(x, words):
        rows = "".join(f'<text x="{x + 83}" y="{252 + 30 * i}" text-anchor="middle" font-size="24" style="fill:#ff7a6e">{w}</text>' for i, w in enumerate(words))
        return f'<path d="M{x + 83} 222V200" stroke="#ff7a6e" stroke-width="2.5" marker-end="url(#r)"/>{rows}'

    def tile(x, w, a, b):
        return f'<rect x="{x}" y="570" width="{w}" height="84" rx="8" fill="none" stroke="#aaa598"/><text x="{x + w / 2}" y="606" text-anchor="middle" font-size="26">{a}</text><text x="{x + w / 2}" y="636" text-anchor="middle" font-size="21" style="fill:#aaa598">{b}</text>'
    s.layout("split", f"""<h2 data-in="">How it works</h2><svg viewBox="0 0 556 670" width="556" height="670">
      <defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 8 4 0 8z" fill="#ece8de"/></marker>
      <marker id="r" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 8 4 0 8z" fill="#ff7a6e"/></marker></defs>
      {step(2, "Sense", "nearby squares", "It senses the")}{step(195, "Share", "best claim", "shares its best")}{step(388, "Move", "one square", "and then moves")}
      <g data-in="and then moves" stroke="#ece8de" stroke-width="2" fill="none"><path d="M168 118h25" marker-end="url(#a)"/><path d="M361 118h25" marker-end="url(#a)"/><path d="M471 70V28H85v40" marker-end="url(#a)"/></g>
      <g data-in="Each fault touches"><path d="M2 185h552" stroke="none"/>{fault(2, ["bad sensor"])}{fault(195, ["liar", "late message", "lost message"])}</g>
      <g data-in="The exception">{fault(388, ["crash: stops", "all three"])}</g>
      <g data-in="Both swarms get"><text x="278" y="385" text-anchor="middle" font-size="26">Same walls, start and random draws</text></g>
      <g data-in="The browser and"><rect x="138" y="440" width="280" height="68" rx="8" fill="#34352f" stroke="#6ea8ff" stroke-width="2"/><text x="278" y="483" text-anchor="middle" font-size="28" font-weight="700">One simulator</text>
      <path d="M210 508 142 566M346 508l68 58" stroke="#ece8de" stroke-width="2" fill="none"/>{tile(2, 262, "Browser demo", "one map, live")}{tile(292, 262, "Experiments", "100 maps each")}</g></svg>""", css=SOLO)
    s.setup(failure="byzantine", n_faulty=3)
    s.ticks((0, 0), (s.end - 1, 91))


def crash(s):
    s.layout("full", strip='<span data-in="" data-out="It only takes">3 of 12 robots crash.</span><span data-in="It only takes">3 robots crashed: 99 ticks. Healthy: 91.</span>')
    s.setup(failure="silent", n_faulty=3)
    assert s.last() == 99
    s.ticks((0, 0), (s.cue("It only takes"), 99))


def lost(s):
    s.layout("full", strip='<span data-in="" data-out="when everyone">Half of all messages are lost.</span><span data-in="when everyone" data-out="slow down the swarm">Everyone hears everyone: each robot sends its messages to all the others.</span><span data-in="slow down the swarm">Half the messages lost: 91 ticks. Healthy: 91.</span>')
    s.setup(failure="lossy")
    assert s.last() == 91
    # The highlight needs robots that are still spread out, so most of the run comes after it.
    s.ticks((0, 0), (s.cue("when everyone"), 22), (s.cue("broken robots"), 34), (s.end - 1, 91))
    s.mark = "links", s.cue("when everyone"), s.cue("broken robots")


def one_liar(s):
    s.layout("full", strip='<span data-in="" data-out="By tick forty-six">1 robot of 12 is lying.</span><span data-in="By tick forty-six">Tick 46: all 11 honest robots are at the false leak.</span>')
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
    s.layout("full", strip='<span data-in="" data-out="So they keep">Three liars, and robots that double-check.</span><span data-in="So they keep" data-out="It takes much">Still searching (fast forward)</span><span data-in="It takes much">They find the real leak at tick 462. Healthy: 91.</span>')
    s.setup(failure="byzantine", n_faulty=3, check=True)
    assert s.last() == 462
    s.ticks((0, 0), (s.cue("So they keep"), 60), (s.cue("It takes much"), 462))


def rate(part, fault, comm):
    with open(ROOT / "paper/data" / part / "summary.csv", newline="") as f:
        r = next(r for r in csv.DictReader(f) if (r["failure_mode"], r["comm_mode"]) == (fault, comm))
    return float(r["converged_pct"]), float(r["converged_lo"]), float(r["converged_hi"])


def results(s):
    x0, wide = 520, 1000
    rows = [(150, "Healthy", rate("main/trust", "none", "A"), "#6ea8ff", "the connected swarm always"), (240, "3 crashed", rate("main/trust", "silent", "A"), "#6ea8ff", "even with three crashes"),
            (330, "1 liar", rate("liars_1/trust", "byzantine", "A"), "#ff7a6e", "One liar cuts"), (420, "3 liars, robots check", rate("main/verify", "byzantine", "A"), "#6ee196", "Checking brings"),
            (630, "Nearby only", rate("liars_1/trust", "byzantine", "B"), "#ff7a6e", "Without it"), (720, "Nearby, passed on", rate("liars_1/trust", "byzantine", "C"), "#ff7a6e", "With it, five")]
    assert [r[2][0] for r in rows] == [100, 100, 10, 99, 43, 5]
    bars = ""
    for y, label, (value, low, high), colour, cue in rows:
        a, b = x0 + wide * low / 100, x0 + wide * high / 100
        bars += f"""<g data-in="{cue}"><text x="{x0 - 28}" y="{y + 39}" text-anchor="end" font-size="34">{label}</text>
          <rect data-grow="{cue}" data-w="{wide * value / 100}" x="{x0}" y="{y}" width="0" height="56" fill="{colour}"/>
          <path d="M{a} {y + 28}H{b}M{a} {y + 17}v22M{b} {y + 17}v22" stroke="#1c1d1b" stroke-width="7"/><path d="M{a} {y + 28}H{b}M{a} {y + 17}v22M{b} {y + 17}v22" stroke="#ece8de" stroke-width="3"/>
          <text x="{max(b, x0 + wide * value / 100) + 24}" y="{y + 42}" font-size="42" font-weight="700">{value:.0f}</text></g>"""
    talk = x0 + wide * rate("main/trust", "none", "none")[0] / 100
    s.layout("slide", f"""<h1 data-in="">100 maps: how often does the swarm find the leak?</h1>
      <svg viewBox="0 0 1700 850" width="1700" height="850" style="margin-top:14px">
      <text data-in="" x="0" y="112" font-size="30" font-weight="700" style="fill:#aaa598">Everyone hears everyone</text>
      <g data-in="Passing messages on"><text x="0" y="592" font-size="30" font-weight="700" style="fill:#aaa598">One liar, robots hear only those nearby</text><path d="M{x0} 610V796" stroke="#aaa598" stroke-width="2"/></g>
      {bars}<g data-in="Robots that never"><path d="M{talk} 128V500" stroke="#ffc04a" stroke-width="4" stroke-dasharray="12 9"/><text x="{talk}" y="112" text-anchor="middle" font-size="30" style="fill:#ffc04a">robots that never talk: 51</text></g>
      <path d="M{x0} 130V500" stroke="#aaa598" stroke-width="2"/>
      <text data-in="" x="{x0}" y="838" font-size="25" style="fill:#aaa598">% of 100 maps where 8 of 12 robots reach the leak within 600 ticks. Thin lines: 95% intervals.</text></svg>""")


def close(s):
    import segno
    code = segno.make("https://" + DEMO, error="m").svg_inline(scale=7, dark="#1c1d1b", light="#ffffff", border=2)
    s.layout("split", f"""<h1 data-in="">Broken robots slow a swarm.</h1><h1 class="bad" data-in="Lying robots stop" style="margin-top:14px">Lying robots stop it.</h1>
      <div data-in="At AAMAS" style="margin-top:44px"><h3 style="margin-top:0">Try it now</h3>{code}<p style="font-size:27px;margin-top:8px">{DEMO}</p>
      <h3>Code, MIT licence</h3><p style="font-size:22px">{CODE}</p></div>""")
    s.setup(failure="byzantine", n_faulty=3)
    s.play_from(0, 10)
    t = s.cue("you can hide")
    s.move(t - .9, t - .1, lambda: s.middle("#move"))
    s.on(t, s.click())
    t, start = s.cue("choose the fault"), t + .3
    s.move(start, t - .3, lambda: open_square(s, 12, 28))
    s.on(t, s.click(True, 14))


SHOTS = {"01": hook, "02": problem, "03": features, "04": how, "05": crash, "06": lost, "07": one_liar, "08": rule, "09": recovery, "10": results, "11": close}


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
            # The click at the end of 08 continues straight into 09.
            shot.render(OUT / f"{name}.mp4", fade_in=name[:2] != "09", fade_out=name[:2] != "08", only=only)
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
    assert [n[:2] for n in lines] == list(SHOTS), "line sheets and shots differ"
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
