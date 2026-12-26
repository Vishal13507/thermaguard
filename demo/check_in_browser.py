"""Opens the demo page in a real browser and uses it: WebKit, the engine of Safari on iPhones.

    apt-get install webkit2gtk-driver xvfb
    python3 check_in_browser.py [FOLDER FOR PICTURES]

Checks at five widths that nothing sticks out, then presses every kind of control and compares what the page says with its own calculation.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PAGE = Path(__file__).resolve().parent / "thermaguard_demo.html"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
bad = []


def call(path, body=None, method=None):
    r = urllib.request.Request("http://127.0.0.1:4455" + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"}, method=method)
    return json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=50))["value"]


def check(ok, text):
    print(f"  {'PASS' if ok else 'FAIL'}  {text}")
    if not ok: bad.append(text)


def main(s, frame_file):
    js = lambda code, *a: call(s + "/execute/sync", {"script": code, "args": list(a)})
    find = lambda c: call(s + "/element", {"using": "css selector", "value": c})
    click = lambda c: call(s + f"/element/{find(c)[ELEMENT]}/click", {})
    said = lambda: js("return document.querySelector('#shown').textContent + ' W: ' + document.querySelector('#say').textContent + ' ' + [...document.querySelectorAll('.lane')].map(l => l.dataset.m + ' ' + l.querySelector('.v').textContent).join('; ')")

    def picture(name):
        if OUT: OUT.mkdir(parents=True, exist_ok=True); (OUT / f"{name}.png").write_bytes(base64.b64decode(call(s + "/screenshot")))

    def show(width):                                 # in a frame of exactly this width, as the window can't be as narrow as a phone
        Path(frame_file).write_text(f'<body style="margin:0"><iframe src="file://{PAGE}" style="border:0;width:{width}px;height:844px"></iframe>')
        call(s + "/url", {"url": f"file://{frame_file}"}); time.sleep(.5); call(s + "/frame", {"id": find("iframe")})

    call(s + "/window/rect", {"width": 1300, "height": 1000})
    for width in (320, 360, 390, 768, 1280):
        show(width)
        wide = js("return document.documentElement.scrollWidth"); lanes = js("return document.querySelectorAll('.lane').length"); chart = js("return document.querySelectorAll('#svg path').length")
        small = js("return [...document.querySelectorAll('button, select, summary, input')].filter(e => e.offsetParent && e.offsetHeight < 44).length")
        check(wide == width and lanes == 5 and chart == 2 and small == 0, f"{width} pixels wide: nothing sticks out, 5 methods, 2 curves, every control at least 44 pixels high")
        picture(f"width_{width}")
    show(390); first = said()
    print("  " + first)
    for k, want in enumerate(("Dangerous", "Safe", "Safe", "Safe", "Dangerous"), 1):
        click(f"#tries button:nth-child({k})"); now = said(); name = js("return document.querySelector('#tries [aria-pressed=true]').textContent")
        check(want in now, f"example '{name}': {now}")
    click("#tries button:nth-child(3)"); check("guard ! False" in said(), "the page shows a safe burst that ThermaGuard stops")
    click("#tries button:nth-child(1)"); check(said() == first, "back to the first example gives the first answer")
    click("#more"); check(said().startswith("101 W"), "+ adds 1 W")
    click("#less"); click("#less"); check(said().startswith("99 W"), "- takes 1 W away")
    call(s + f"/element/{find('#power')[ELEMENT]}/value", {"text": "\ue014" * 3}); check(said().startswith("102 W"), "the slider moves with the arrow keys")
    a = said(); click("#times button:nth-child(1)"); check("Safe" in said() and "Dangerous" in a, "102 W for good is dangerous, for 1 ms it is safe")
    click("summary")
    for box, value in (("air", "40"), ("start", "cold"), ("board", "hot"), ("settings", "exact")):
        before = js("return document.querySelector('#lanes').textContent + document.querySelector('#svg').innerHTML")
        click(f"#{box} option[value='{value}']")
        check(before != js("return document.querySelector('#lanes').textContent + document.querySelector('#svg').innerHTML") and js("return document.querySelector('#' + arguments[0]).value", box) == value, f"option '{box}' changes the answer")
    for theme in ("light", "dark"):
        js("document.documentElement.dataset.theme = arguments[0]", theme)
        colours = js("const c = getComputedStyle(document.body); return [c.color, c.backgroundColor]"); check(colours[0] != colours[1], f"{theme} colours: {colours[0]} on {colours[1]}"); picture(theme)
    outside = [w for w in ("src=", "href=", "url(", "import ", "fetch(") if w in PAGE.read_text()]
    check(not outside, "the file loads nothing from anywhere else")


if __name__ == "__main__":
    env = dict(os.environ, DISPLAY=":77", LIBGL_ALWAYS_SOFTWARE="1", WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS="1", WEBKIT_DISABLE_DMABUF_RENDERER="1")     # it only opens our own file
    screen = subprocess.Popen(["Xvfb", ":77", "-screen", "0", "1400x1200x24"], stderr=subprocess.DEVNULL); time.sleep(1.5)
    driver = subprocess.Popen(["WebKitWebDriver", "--port=4455"], env=env, stderr=subprocess.DEVNULL); time.sleep(1)
    try:
        browser = "/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1/MiniBrowser"
        got = call("/session", {"capabilities": {"alwaysMatch": {"webkitgtk:browserOptions": {"binary": browser, "args": ["--automation"]}}}})
        print(f"WebKitGTK {got['capabilities']['browserVersion']}")
        with tempfile.NamedTemporaryFile("w", suffix=".html") as f: main("/session/" + got["sessionId"], f.name)
        call("/session/" + got["sessionId"], method="DELETE")
    finally:
        driver.terminate(); screen.terminate()
    print("ALL PASS" if not bad else f"{len(bad)} FAILED"); sys.exit(bool(bad))
