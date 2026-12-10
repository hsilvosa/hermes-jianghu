"""Screenshot both themes in light and dark through the preview harness.

uv run --with playwright python test/shots.py [out_dir]
Uses the installed Chrome (channel "chrome"), headless, with SwiftShader WebGL.
Also checks behavioural invariants (portal transparency, route-covered dimming,
prefix isolation, clarify keycap contrast, narrow sheet paper backing).
"""

import functools
import http.server
import pathlib
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "test" / "shots")
OUT.mkdir(parents=True, exist_ok=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


handler = functools.partial(Quiet, directory=str(ROOT))
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/test/harness.html"

# (theme, mode, clock, extra query)
CASES = [
    ("feisheng", "light", 0, "shell=portal"),
    ("feisheng", "dark", 0, "shell=portal"),
    ("feisheng", "light", 0, "shell=portal&intro=0"),
    ("feisheng", "light", 0, "shell=portal&covered=1"),
    ("cangfeng", "light", 120, "shell=portal"),
    ("cangfeng", "dark", 120, "shell=portal"),
    ("cangfeng", "dark", 40, "shell=portal"),  # raining
    ("cangfeng", "light", 120, "shell=portal&intro=0"),
    ("cangfeng", "dark", 120, "shell=portal&covered=1"),
    ("feisheng", "light", 0, "shell=portal&glass=1&intro=0"),
    ("cangfeng", "light", 120, "shell=portal&glass=1&intro=0"),
    ("feisheng", "light", 0, "shell=classic"),
    ("cangfeng", "dark", 120, "shell=classic"),
]

with sync_playwright() as p:
    browser = p.chromium.launch(
        channel="chrome", headless=True, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    )
    page = browser.new_page(viewport={"width": 1400, "height": 860})
    errors = []
    page.on(
        "console",
        lambda m: errors.append(m.text)
        if m.type in ("error", "warning") and "GL Driver Message" not in m.text
        else None,
    )
    page.on("pageerror", lambda e: errors.append(str(e)))

    for theme, mode, t, extra in CASES:
        page.goto(f"{base}?theme={theme}&mode={mode}&t={t}&{extra}")
        page.wait_for_function("document.title === 'ready'", timeout=30000)
        name = f"{theme}-{mode}-{t}-{extra.replace('&', '-').replace('=', '')}.png"
        page.screenshot(path=str(OUT / name))
        print("saved", OUT / name)

        if "shell=portal" in extra:
            info = page.evaluate("""() => {
                const art = document.querySelector('[data-jianghu-scene] .jh-art')
                const shell = document.querySelector('[data-contrib-shell]')
                const kbd = document.querySelector('[data-slot="kbd"].bg-primary')
                return {
                    hasStage: !!art,
                    artOpacity: art ? Number(getComputedStyle(art).opacity) : null,
                    shellBg: shell ? getComputedStyle(shell).backgroundColor : null,
                    kbdBg: kbd ? getComputedStyle(kbd).backgroundColor : null,
                }
            }""")
            assert info["hasStage"], f"missing stage on {name}"
            assert info["shellBg"] == "rgba(0, 0, 0, 0)", f"portal shell not transparent on {name}: {info['shellBg']}"
            if "covered=1" in extra or "intro=0" in extra:
                assert info["artOpacity"] < 0.5, f"scene did not dim on {name}: {info['artOpacity']}"
            else:
                assert info["artOpacity"] == 1.0, f"empty chat scene not full strength on {name}: {info['artOpacity']}"
            if "intro=0" in extra:
                assert info["kbdBg"] not in (None, "rgba(0, 0, 0, 0)"), f"picked kbd lost fill on {name}: {info['kbdBg']}"

    # Prefix isolation: `feisheng-cli` must NOT mount a stage; `feisheng-accent-123456` MUST.
    page.goto(f"{base}?theme=feisheng&mode=light&shell=portal&themeAttr=feisheng-cli")
    page.wait_for_function("document.title === 'ready'", timeout=30000)
    assert page.evaluate("document.querySelector('[data-jianghu-scene]') === null"), "bare prefix leaked to feisheng-cli"

    page.goto(f"{base}?theme=feisheng&mode=light&shell=portal&themeAttr=feisheng-accent-123456")
    page.wait_for_function("document.title === 'ready'", timeout=30000)
    assert page.evaluate("document.querySelector('[data-jianghu-scene=\"feisheng\"]') !== null"), "accent retint did not mount stage"

    # Narrow sheet: rail sheet must restore opaque paper canvas under 640px.
    page.set_viewport_size({"width": 520, "height": 800})
    page.goto(f"{base}?theme=cangfeng&mode=dark&shell=portal&sheet=1")
    page.wait_for_function("document.title === 'ready'", timeout=30000)
    rail_bg = page.evaluate("getComputedStyle(document.getElementById('portal-sheet-rail')).backgroundColor")
    assert rail_bg != "rgba(0, 0, 0, 0)", f"narrow sheet rail stayed transparent: {rail_bg}"
    print("assertions: all passed (portal transparency, route-covered dim, clarify kbd, prefix isolation, narrow sheet)")

    browser.close()
server.shutdown()
print("console errors:", errors or "none")
if errors:
    sys.exit(1)
