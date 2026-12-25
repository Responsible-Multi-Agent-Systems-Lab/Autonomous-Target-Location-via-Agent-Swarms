"""Records the README animation and screenshot from the real demo page.

    uv run --with playwright docs/make_demo_gif.py

Needs Google Chrome; pass --channel msedge to use Edge.
"""
import argparse
import io
import threading
from pathlib import Path

from PIL import Image, ImageColor
from playwright.sync_api import sync_playwright

from swarm.web import Server, make_handler

DOCS = Path(__file__).resolve().parent
WIDTH = 820
# Robots are a few pixels each, so an automatic palette would drop the colours that carry the story.
KEY_COLOURS = ["#6ea8ff", "#ffc04a", "#d3342b", "#ff6054", "#ff7a6e", "#ff9086", "#8ff0b2", "#6ee196", "#23854a", "#ece8de"]


def steps(start, stop, step):
    return list(range(start, stop, step)) + [stop]


def wait_for_run(page):
    page.wait_for_function("run && run.ended", timeout=60_000)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seed", type=int, default=3)
    p.add_argument("--channel", default="chrome")
    args = p.parse_args()

    server = Server(("127.0.0.1", 0), make_handler(args.seed))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    frames, times = [], []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        wait_for_run(page)
        # The page's own loop follows the wall clock. Stopping it lets each frame show an exact tick.
        page.evaluate("requestAnimationFrame = () => 0; placing = false; onstate()")
        page.wait_for_timeout(200)
        clip = page.locator("main").bounding_box()

        def shoot(tick, ms):
            page.evaluate("t => { run.clock = t; render(t / 14); }", tick)
            shot = Image.open(io.BytesIO(page.screenshot(clip=clip))).convert("RGB")
            frames.append(shot.resize((WIDTH, round(WIDTH * shot.height / shot.width)), Image.LANCZOS))
            times.append(ms)

        last = page.evaluate("run.ticks.length - 1")
        for tick in steps(0, last, 2):
            shoot(tick, 90)
        times[0], times[-1] = 1200, 2600

        page.evaluate("t => { run.clock = t; render(0); }", 40)
        page.screenshot(path=DOCS / "live_view.png")
        page.evaluate("t => { run.clock = t; render(0); }", last)
        page.evaluate("document.querySelector('#check').click()")
        wait_for_run(page)
        first = len(frames)
        end = page.evaluate("run.ticks.length - 1")
        for tick in steps(0, last, 4) + steps(last + 12, end, 12):
            shoot(tick, 90)
        times[first], times[-1] = 1200, 3000
        browser.close()
    server.shutdown()

    # One palette for every frame, otherwise still areas flicker and the file grows.
    shown = [frames[first // 3], frames[first - 1], frames[-1]]
    sample = Image.new("RGB", (WIDTH, frames[0].height * len(shown)))
    for i, f in enumerate(shown):
        sample.paste(f, (0, i * f.height))
    base = sample.quantize(80).getpalette()[:240]
    palette = Image.new("P", (1, 1))
    palette.putpalette(base + [v for c in KEY_COLOURS for v in ImageColor.getrgb(c)])
    flat = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    out = DOCS / "demo.gif"
    flat[0].save(out, save_all=True, append_images=flat[1:], duration=times, loop=0, optimize=False)
    print(f"{out}: {len(frames)} frames, {sum(times) / 1000:.0f} s, {out.stat().st_size / 1e6:.1f} MB")


main()
