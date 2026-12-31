#!/usr/bin/env python3
import contextlib
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="deck-remote-"))
URL = "http://127.0.0.1:8765/"
QR_URL = "http://localhost:8766"
QR_START = "\x1b[38;5;16;48;5;231m"
HOME = TMP / "home"
HOME.mkdir()
env = dict(os.environ, HOME=str(HOME), E2E_DIR=str(TMP), PATH=f"{HERE / 'bin'}:{os.environ['PATH']}")
assert shutil.which("xdg-open", path=env["PATH"]) == str(HERE / "bin/xdg-open"), "the stand-in for xdg-open isn't used"
log = open(TMP / "log", "w")
started = []


def output():
    return (TMP / "log").read_text()


def recorded(name):
    path = TMP / name
    return path.read_text().splitlines() if path.exists() else []


def start(*args):
    before = len(output())
    process = subprocess.Popen([HERE.parent / "deck-remote", *args], env=env, stdout=log, stderr=log,
                               start_new_session=True)
    started.append(process)
    for _ in range(50):
        if "PIN:" in output()[before:] or process.poll() is not None:
            break
        time.sleep(0.1)
    time.sleep(0.3)
    return process


def shown_pin():
    return re.findall(r"PIN:\s+(\d{6})", output())[-1]


def not_the_pin():
    return "000000" if pin != "000000" else "111111"


def terminal_squares():
    lines = re.findall(re.escape(QR_START) + "(.*?)\x1b", output())
    return ["".join("1" if c in dark else "0" for c in line) for line in lines for dark in ("▀█", "▄█")]


PAGE_SQUARES = """() => {
  const img = document.querySelector("img"), canvas = document.createElement("canvas");
  const size = canvas.width = canvas.height = img.naturalWidth, square = 8;
  const context = canvas.getContext("2d");
  context.drawImage(img, 0, 0);
  const pixels = context.getImageData(0, 0, size, size).data;
  const middles = Array.from({ length: size / square }, (_, i) => i * square + square / 2);
  return middles.map(y => middles.map(x => pixels[(y * size + x) * 4] < 128 ? "1" : "0").join(""));
}"""


def ctrl_c(process):
    os.killpg(process.pid, signal.SIGINT)
    return process.wait(5)


def is_open(host, port):
    try:
        socket.create_connection((host, port), 2).close()
        return True
    except ConnectionRefusedError:
        return False


def action_lines(text):
    return re.findall(r"^\d\d:\d\d:\d\d  (.*)$", text, re.M)


def outside_events(text):
    return "\n".join(line for line in text.splitlines() if not line.startswith("[Deck Remote "))


def events(text):
    return [tuple(map(int, e)) for e in re.findall(r"\{(\d+) (\d+) (-?\d+)\}", text)]


def check(name, ok, detail=""):
    print("ok  " if ok else "FAIL", name, "" if ok else detail)
    results.append(ok)


results = []
KEY, REL = 1, 2
LEFT, RIGHT, ESC, CTRL, WHEEL = 272, 273, 1, 29, 8
HWHEEL, WHEEL_FINE, HWHEEL_FINE = 6, 11, 12
BACKSPACE, ENTER, SHIFT, ARROW_UP = 14, 28, 42, 103
LETTERS = dict(zip("qwertyuiop", range(16, 26))) | dict(zip("asdfghjkl", range(30, 39))) \
    | dict(zip("zxcvbnm", range(44, 51))) | {" ": 57, "'": 40, "1": 2, "\b": BACKSPACE, "\n": ENTER}
ALT, F4, INSERT, PAGE_UP, PAGE_DOWN, MINUS, ZERO, EQUAL = 56, 62, 110, 104, 109, 12, 11, 13
SHORTCUTS = {
    "Close window": ("close window", ALT, F4), "Copy": ("copy", CTRL, INSERT), "Paste": ("paste", CTRL, LETTERS["v"]),
    "Close tab": ("close tab", CTRL, LETTERS["w"]), "Previous tab": ("previous tab", CTRL, PAGE_UP),
    "Next tab": ("next tab", CTRL, PAGE_DOWN), "Zoom out": ("zoom out", CTRL, MINUS),
    "Reset zoom to 100%": ("zoom reset", CTRL, ZERO), "Zoom in": ("zoom in", CTRL, EQUAL)}

PANEL_LAYOUT = """() => {
  const all = selector => [...document.querySelectorAll(selector)];
  const box = el => el.getBoundingClientRect();
  const inside = (a, b) => a.left >= b.left && a.right <= b.right && a.top >= b.top && a.bottom <= b.bottom;
  const apart = (a, b) => a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;
  const content = el => { const range = document.createRange(); range.selectNodeContents(el); return box(range); };
  const overlapping = boxes => boxes.flatMap((a, i) => boxes.slice(i + 1).filter(b => !apart(a, b))).length;
  const bottom = id => box(document.getElementById(id)).bottom;
  const buttons = all("#tools button, #clicks button, #shortcuts button, .strip");
  const blocks = all("#touch, #shortcuts button").map(box);
  const besideStrips = all(".strip, #tools button, #clicks button").map(box);
  return {
    cutOff: buttons.filter(b => !inside(box(b), box(document.documentElement)) || !inside(content(b), box(b)))
      .map(b => b.ariaLabel || b.innerText),
    overlaps: overlapping(blocks),
    stripOverlaps: overlapping([...besideStrips, content(document.getElementById("hint"))]),
    ends: { strip: bottom("updown"), sideways: bottom("sideways"), pad: bottom("pad") },
    clicks: all("#clicks button").map(b => box(b).height),
    places: all("#shortcuts button").map(b => [box(b).top, box(b).left, b.ariaLabel || b.innerText]),
    heights: all("#shortcuts button").map(b => box(b).height),
    pad: box(document.getElementById("pad")).height,
  };
}"""

STATUS_LAYOUT = """() => {
  const range = document.createRange();
  range.selectNodeContents(document.getElementById("status"));
  const text = range.getBoundingClientRect();
  return { lines: range.getClientRects().length, right: text.right, bottom: text.bottom,
           buttons: Math.min(...[...document.querySelectorAll("#tools button")].map(b => b.getBoundingClientRect().left)) };
}"""

TOP_BUTTONS = """() => [...document.querySelectorAll("#tools button")].filter(b => {
  const { left, top, right, bottom } = b.getBoundingClientRect();
  return left >= 0 && top >= 0 && right <= innerWidth && bottom <= innerHeight
    && b.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2));
}).length"""

COUNT_BUZZES = "window.buzzes = []; navigator.vibrate = () => { buzzes.push(performance.now()); };"

WATCH_FILL = """b => b.addEventListener("pointerdown", () => {
  const start = performance.now();
  window.fill = [];
  (function look() {
    const ms = performance.now() - start;
    fill.push([ms, new DOMMatrix(getComputedStyle(b, "::before").transform).a]);
    if (ms < 650) requestAnimationFrame(look);
  })();
}, { once: true })"""


def pressed(*names):
    return [e for name in names for _, held, key in [SHORTCUTS[name]]
            for e in ((KEY, held, 1), (KEY, key, 1), (KEY, key, 0), (KEY, held, 0))]


def typed(got):
    names, shift, text = {v: k for k, v in LETTERS.items()}, False, ""
    for kind, code, value in got:
        if kind == KEY and code == SHIFT:
            shift = value == 1
        elif kind == KEY and value == 1 and code in names:
            c = names[code]
            text += ("!" if c == "1" else c.upper()) if shift else c
    return text

try:
    unknown = start("install")
    check("an unknown command prints the help and starts nothing", unknown.poll() == 0
          and "./deck-remote --dry-run" in output() and "PIN:" not in output()
          and not is_open("127.0.0.1", 8765) and not is_open("127.0.0.1", 8766), output())
    server = start("--dry-run")
    pin = shown_pin()
    address = re.search(r"open:\s+(http://([\d.]+):8765)", output())
    wrong = not_the_pin()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        phone = dict(viewport={"width": 390, "height": 760}, has_touch=True, is_mobile=True, device_scale_factor=2)
        errors = []

        def signed_in_without_a_trace(tab):
            try:
                tab.wait_for_selector("body.online", timeout=5000)
            except PlaywrightTimeout:
                return False
            entries = tab.context.new_cdp_session(tab).send("Page.getNavigationHistory")["entries"]
            return (tab.is_visible("#pad") and not tab.is_visible("#login") and tab.input_value("#pin") == ""
                    and tab.evaluate("location.href") == URL and not any(pin in e["url"] for e in entries))

        scans = browser.new_context(**phone)
        scans.on("weberror", lambda e: errors.append(str(e.error)))
        tab = scans.new_page()
        tab.goto(URL + "#" + pin)
        check("scanning signs in with nothing typed and leaves no PIN in the address", signed_in_without_a_trace(tab))
        tab.screenshot(path=TMP / "scanned.png")
        tab.close()
        tab = scans.new_page()
        tab.goto(URL)
        tab.wait_for_selector("body.online")
        tab.evaluate("wrong => localStorage.setItem('pin', wrong)", wrong)
        tab.goto("about:blank")
        tab.goto(URL + "#" + pin)
        check("a scanned PIN wins over a wrong stored one", signed_in_without_a_trace(tab)
              and tab.evaluate("localStorage.getItem('pin')") == pin)
        tab.goto("about:blank")
        tab.goto(URL + "#" + wrong)
        tab.wait_for_selector("#login")
        refused = "didn't match" in tab.inner_text("#loginmsg")
        tab.reload()
        check("a wrong scanned PIN is refused and keeps the stored one", refused and signed_in_without_a_trace(tab))
        tab.evaluate("localStorage.clear()")
        tab.goto("about:blank")
        tab.goto(URL)
        asked = tab.is_visible("#login")
        tab.goto(URL + "#" + pin)
        check("scanning works in a tab that already asks for the PIN", asked and signed_in_without_a_trace(tab))
        scans.close()

        fits = "document.documentElement.scrollWidth <= innerWidth"
        for width, height in ((1280, 800), (390, 760)):
            for scheme in ("dark", "light"):
                deck = browser.new_page(viewport={"width": width, "height": height}, color_scheme=scheme)
                deck.goto(QR_URL)
                check(f"QR page shows the picture, address and PIN at {width}, {scheme}",
                      deck.evaluate("document.querySelector('img').naturalWidth") > 200
                      and "QR code" in deck.get_attribute("img", "alt")
                      and deck.inner_text("#address") == address[1] and deck.inner_text("#pin") == pin
                      and deck.evaluate(fits))
                deck.screenshot(path=TMP / f"qr-{width}-{scheme}.png", full_page=True)
                picture = deck.evaluate(PAGE_SQUARES)
                deck.close()
        opened = recorded("browser")
        check("the QR page opens by itself, without the PIN in its address",
              [line.split()[1:] for line in opened] == [[QR_URL]], opened)
        check("the terminal shows the same QR code and where the QR page is", len(picture) > 20
              and terminal_squares()[:len(picture)] == picture and QR_URL in output())
        check("other devices can't reach the QR page", is_open("127.0.0.1", 8766) and not is_open(address[2], 8766)
              and is_open(address[2], 8765))
        second = start("--dry-run")
        check("a second copy fails and touches nothing", second.poll() == 1 and server.poll() is None
              and len(recorded("browser")) == 1 and is_open("127.0.0.1", 8765), (second.poll(), recorded("browser")))

        context = browser.new_context(**phone)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(COUNT_BUZZES)

        def login(value):
            page.fill("#pin", value)
            page.click("#login button")
            page.wait_for_timeout(300)

        page.goto(URL)
        login(wrong)
        check("wrong PIN is refused", "didn't match" in page.inner_text("#loginmsg"))
        login(pin)
        page.wait_for_selector("body.online")
        page.wait_for_timeout(400)
        check("volume is shown", page.inner_text("#voltext") == "40%")

        cdp = context.new_cdp_session(page)

        def touch(kind, *points):
            cdp.send("Input.dispatchTouchEvent", {
                "type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(points)]})

        def slide(paths, steps=8):
            touch("touchStart", *[a for a, _ in paths])
            for i in range(1, steps + 1):
                touch("touchMove", *[(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps)
                                     for a, b in paths])
                page.wait_for_timeout(16)
            touch("touchEnd")

        def during(action):
            before = len(output())
            action()
            page.wait_for_timeout(400)
            return events(output()[before:])

        def see_only(height):
            page.evaluate("""height => {
                Object.defineProperty(visualViewport, 'height', { configurable: true, get: () => height });
                visualViewport.dispatchEvent(new Event('resize')); }""", height)
            page.wait_for_timeout(200)

        def see_everything():
            page.evaluate("() => { delete visualViewport.height; visualViewport.dispatchEvent(new Event('resize')); }")

        def press_right_near_its_corner():
            box = page.locator("[data-button=r]").bounding_box()
            return during(lambda: (touch("touchStart", (box["x"] + box["width"] - 22, box["y"] + 8)), touch("touchEnd")))

        def buzzes(action):
            page.evaluate("buzzes.length = 0")
            got = during(action)
            return got, page.evaluate("buzzes.length")

        got = during(lambda: slide([((100, 200), (200, 230))]))
        check("drag moves the cursor", sum(v for t, c, v in got if (t, c) == (REL, 0)) > 100, got)
        check("drag does not click", not any(t == KEY for t, _, _ in got), got)

        got = during(lambda: (touch("touchStart", (150, 250)), touch("touchEnd")))
        check("tap is left click", got == [(KEY, LEFT, 1), (KEY, LEFT, 0)], got)
        got = during(lambda: (touch("touchStart", (150, 250), (220, 250)), touch("touchEnd")))
        check("two-finger tap is right click", got == [(KEY, RIGHT, 1), (KEY, RIGHT, 0)], got)

        got = during(lambda: slide([((190, 150), (190, 300)), ((200, 260), (200, 410))], 5))
        check("two fingers scroll, without Ctrl",
              any(c == WHEEL for t, c, _ in got if t == REL) and (KEY, CTRL, 1) not in got, got)

        def directions(got):
            return {(t, c, v > 0) for t, c, v in got}

        def on_strip(name, dx=0, dy=0):
            box = page.locator(name).bounding_box()
            return box["x"] + box["width"] / 2 + dx, box["y"] + box["height"] / 2 + dy

        two_down, pad_down = got, directions(got)
        two_right = during(lambda: slide([((100, 250), (200, 250)), ((170, 250), (270, 250))]))
        pad_right = directions(two_right)
        got, ticks = buzzes(lambda: slide([(on_strip("#updown", dy=-75), on_strip("#updown", dy=75))]))
        one = got
        check("the up/down strip scrolls like two fingers and does nothing else", directions(got) == pad_down
              and {c for _, c, _ in got} == {WHEEL, WHEEL_FINE}, got)
        check("a strip ticks once per wheel notch", ticks == 6, ticks)
        got, ticks = buzzes(lambda: slide([(on_strip("#updown", dy=75), on_strip("#updown", dy=-75))]))
        check("and as often on the way up", ticks == 6, ticks)
        got, ticks = buzzes(lambda: slide([(on_strip("#updown", dy=-50), on_strip("#updown", dy=50))], 4))
        got, again = buzzes(lambda: slide([(on_strip("#updown"), on_strip("#updown", dy=25))], 1))
        check("each touch of a strip counts its ticks from zero", (ticks, again) == (4, 1), (ticks, again))
        got = during(lambda: slide([(on_strip("#sideways", dx=-75), on_strip("#sideways", dx=75))]))
        check("the sideways strip scrolls like two fingers and does nothing else", directions(got) == pad_right
              and {c for _, c, _ in got} == {HWHEEL, HWHEEL_FINE}, got)

        def scrolled(got, wheel=WHEEL_FINE):
            return sum(v for t, c, v in got if (t, c) == (REL, wheel))

        far = scrolled(two_down), scrolled(two_right, HWHEEL_FINE)
        check("two fingers scroll 4 units per px, 150 px down and 100 px to the right", far == (600, -400), far)
        far = scrolled(one), scrolled(got, HWHEEL_FINE)
        check("both strips scroll 4 units per px, down and right as on a touchpad", far == (600, -600), far)
        got = during(lambda: slide([(on_strip("#updown", dy=-30), on_strip("#updown", dy=30))], 30))
        check("a slow slide on a strip scrolls too", scrolled(got) == 240, (scrolled(got), got))
        got = during(lambda: slide([(on_strip("#updown"), on_strip("#updown", dy=8))], 1))
        check("a strip scrolls after a move of 8 px", scrolled(got) == 32, (scrolled(got), got))

        got = during(lambda: slide([(on_strip("#updown", dy=-75), (150, on_strip("#updown", dy=75)[1]))]))
        check("a finger that drifts from the strip onto the pad keeps scrolling", directions(got) == pad_down
              and abs(scrolled(got) - scrolled(one)) < 20, got)

        def second_finger():
            touch("touchStart", on_strip("#updown", dy=-75))
            touch("touchStart", on_strip("#updown", dy=-75), on_strip("#updown", dy=25))
            for first, second in ((-25, 75), (25, 125), (75, 150), (75, 180)):
                touch("touchMove", on_strip("#updown", dy=first), on_strip("#updown", dy=second))
                page.wait_for_timeout(16)
            touch("touchEnd")

        got = during(second_finger)
        check("a second finger on a strip doesn't make it jump", directions(got) == pad_down
              and abs(scrolled(got) - scrolled(one)) < 20, (scrolled(one), got))

        def wobbly_tap(name, dx, dy):
            touch("touchStart", on_strip(name))
            touch("touchMove", on_strip(name, dx, dy))
            page.wait_for_timeout(16)
            touch("touchMove", on_strip(name))
            page.wait_for_timeout(16)
            touch("touchEnd")

        got = during(lambda: (wobbly_tap("#updown", 0, 3), wobbly_tap("#sideways", 3, 0)))
        check("tapping a strip sends nothing", got == [], got)

        def tap_beside(name, dx, dy):
            box = page.locator(name).bounding_box()
            touch("touchStart", (box["x"] + dx, box["y"] + dy))
            touch("touchEnd")

        for name, dx, dy in (("#updown", -5, 150), ("#sideways", 150, -5)):
            got = during(lambda: tap_beside(name, dx, dy))
            check(f"a tap on the pad just beside {name} is a left click", got == [(KEY, LEFT, 1), (KEY, LEFT, 0)], got)

        def mouse_passes():
            page.mouse.move(*on_strip("#updown", dy=-60))
            page.mouse.down()
            page.mouse.up()
            page.mouse.move(*on_strip("#updown", dy=60), steps=6)

        got = during(mouse_passes)
        check("a mouse that passes over a strip after a click scrolls nothing", got == [], got)

        got = during(lambda: (touch("touchStart", on_strip("#updown")),
                              touch("touchStart", on_strip("#updown"), (150, 250)), touch("touchEnd")))
        check("the pad still clicks while a finger rests on a strip", got == [(KEY, LEFT, 1), (KEY, LEFT, 0)], got)
        got = during(lambda: slide([((100, 200), (200, 230))]))
        check("and a drag after that only moves the cursor", sum(v for t, c, v in got if (t, c) == (REL, 0)) > 100
              and {c for _, c, _ in got} == {0, 1}, got)

        for name, near, far, sign in (("out", 30, 60, 1), ("in", 60, 30, -1)):
            got = during(lambda: slide([((195 - near, 250), (195 - far, 250)), ((195 + near, 250), (195 + far, 250))]))
            wheel = [v for t, c, v in got if (t, c) == (REL, WHEEL)]
            check(f"pinch {name} zooms", got[:1] == [(KEY, CTRL, 1)] and got[-1] == (KEY, CTRL, 0)
                  and wheel and all(v == sign for v in wheel), got)

        page.wait_for_timeout(1200)
        before = len(output())
        touch("touchStart", (150, 250))
        touch("touchEnd")
        slide([((100, 200), (200, 230))])
        page.tap("#typebtn")
        page.keyboard.type("hello")
        page.wait_for_timeout(1300)
        page.tap("#typebtn")
        said = output()[before:]
        check("one line for a click, a drag and typing",
              action_lines(said) == ["left click", "moved the cursor", "typed 5 characters"], action_lines(said))
        check("typed text is never shown", typed(events(said)) == "hello"
              and outside_events(said).count("\n") == 2, outside_events(said))

        got = during(lambda: page.tap("[data-button=esc]"))
        check("Esc", got == [(KEY, ESC, 1), (KEY, ESC, 0)], got)

        box = page.locator("[data-button=l]").bounding_box()
        left = (box["x"] + 40, box["y"] + 30)

        def hold_and_drag():
            touch("touchStart", left)
            touch("touchStart", left, (200, 250))
            for i in range(1, 5):
                touch("touchMove", left, (200 + i * 10, 250))
                page.wait_for_timeout(16)
            touch("touchEnd")

        got = during(lambda: (touch("touchStart", left), page.wait_for_timeout(100), touch("touchCancel")))
        check("a touch that the phone cancels releases Left", got == [(KEY, LEFT, 1), (KEY, LEFT, 0)], got)
        got = during(hold_and_drag)
        check("hold Left and drag", got[0] == (KEY, LEFT, 1) and got[-1] == (KEY, LEFT, 0) and len(got) > 4, got)

        def travel():
            return sum(v for t, c, v in during(lambda: slide([((100, 300), (200, 300))])) if (t, c) == (REL, 0))

        normal = travel()
        page.tap("#speedbtn")
        bar = page.locator("#slider").bounding_box()
        page.touchscreen.tap(bar["x"] + bar["width"] - 12, bar["y"] + bar["height"] / 2)
        check("speed slider moves", page.inner_text("#speedval") == "4.0×", page.inner_text("#speedval"))
        page.screenshot(path=TMP / "speed.png")
        fast = travel()
        check("faster setting moves further", 2.2 < fast / normal < 2.8, (normal, fast))
        page.reload()
        page.wait_for_selector("body.online")
        check("speed is remembered", page.inner_text("#speedval") == "4.0×" or
              page.evaluate("document.getElementById('speedval').textContent") == "4.0×")

        page.tap("#typebtn")
        check("keyboard button opens the field", page.evaluate("document.activeElement.id") == "field")
        got = during(lambda: page.keyboard.type("Hi ben!"))
        check("typing", typed(got) == "Hi ben!", typed(got))
        check("the text field can't be seen", page.evaluate("getComputedStyle(document.getElementById('field')).opacity") == "0")
        page.screenshot(path=TMP / "typing.png")
        replace = "v => { const f = document.getElementById('field'); f.value = v; f.dispatchEvent(new Event('input')); }"
        got = during(lambda: page.evaluate(replace, "\u200bHi bell"))
        check("autocorrect replaces only what changed", typed(got) == "\b\bll", repr(typed(got)))
        got = during(lambda: page.keyboard.press("Enter"))
        check("Enter", typed(got) == "\n", repr(typed(got)))
        got = during(lambda: (page.keyboard.press("Backspace"), page.keyboard.press("Backspace")))
        check("Backspace works when the field is empty", typed(got) == "\b\b", repr(typed(got)))
        got = during(lambda: page.evaluate(replace, "\u200bit\u2019s ni\u00f1o"))
        check("curly quote is typed plain, ñ is reported", typed(got) == "it's nio"
              and page.inner_text("#note") == "Can't type ñ on the Deck", (typed(got), page.inner_text("#note")))
        got = during(lambda: page.tap("[data-button=up]"))
        check("arrow key", got == [(KEY, ARROW_UP, 1), (KEY, ARROW_UP, 0)], got)
        got = during(lambda: (touch("touchStart", (150, 200)), touch("touchEnd")))
        check("tapping the pad keeps the keyboard open", got == [(KEY, LEFT, 1), (KEY, LEFT, 0)]
              and page.evaluate("document.activeElement.id") == "field", got)
        page.set_viewport_size({"width": 390, "height": 400})
        page.wait_for_timeout(200)
        page.screenshot(path=TMP / "typing-small.png")
        inside = page.evaluate("[...document.querySelectorAll('#keys button, #clicks button')].every("
                               "b => b.getBoundingClientRect().bottom <= innerHeight)")
        check("everything fits above the phone's keyboard", inside)
        layout = page.evaluate(PANEL_LAYOUT)
        check("above the phone's keyboard the sideways strip is gone and the other ends with the pad",
              not page.is_visible("#sideways") and layout["ends"]["strip"] == layout["ends"]["pad"]
              and not layout["cutOff"] and not layout["stripOverlaps"], layout)
        got = during(lambda: slide([(on_strip("#updown", dy=-75), on_strip("#updown", dy=75))]))
        check("and the up/down strip still scrolls and keeps the keyboard open", directions(got) == pad_down
              and page.evaluate("document.activeElement.id") == "field", got)
        page.set_viewport_size({"width": 375, "height": 330})
        page.wait_for_timeout(200)
        layout = page.evaluate(PANEL_LAYOUT)
        check("the up/down strip stays above the phone's keyboard in a window of 375 x 330",
              page.is_visible("#updown") and not layout["stripOverlaps"], layout)
        page.set_viewport_size({"width": 375, "height": 667})
        for height in (280, 230):
            see_only(height)
            got = press_right_near_its_corner()
            check(f"upright, with {height} px above the phone's keyboard, no strip covers Right",
                  not page.is_visible("#updown") and got == [(KEY, RIGHT, 1), (KEY, RIGHT, 0)], got)
        see_everything()
        page.set_viewport_size({"width": 390, "height": 760})
        page.evaluate("document.getElementById('field').blur()")
        page.wait_for_timeout(500)
        check("closing the phone's keyboard brings media back", page.is_visible("#media") and not page.is_visible("#keys"))
        page.tap("#typebtn")
        check("and it opens again", page.evaluate("document.activeElement.id") == "field")
        page.evaluate("""() => {
            let seen = 400, inner = innerHeight;
            window.realHeight = Object.getOwnPropertyDescriptor(window, 'innerHeight');
            Object.defineProperty(visualViewport, 'height', { configurable: true, get: () => seen });
            Object.defineProperty(window, 'innerHeight', { configurable: true, get: () => inner });
            visualViewport.dispatchEvent(new Event('resize'));
            inner = 400;
            visualViewport.dispatchEvent(new Event('resize')); }""")
        page.wait_for_timeout(400)
        height = page.evaluate("document.getElementById('remote').getBoundingClientRect().height")
        check("keyboard stays open while it slides up", height == 400 and page.is_visible("#keys")
              and page.evaluate("document.activeElement.id") == "field", height)
        page.evaluate("() => { delete visualViewport.height; Object.defineProperty(window, 'innerHeight', window.realHeight); "
                      "visualViewport.dispatchEvent(new Event('resize')); }")
        got = during(lambda: page.keyboard.type("ok"))
        check("and still types", typed(got) == "ok", typed(got))
        page.tap("#typebtn")
        check("the button closes it", page.is_visible("#media") and not page.is_visible("#keys"))
        check("page can't be zoomed", page.evaluate("visualViewport.scale") == 1
              and "user-scalable=no" in page.get_attribute("meta[name=viewport]", "content"))

        zoomable = context.new_page()

        def allow_zoom(route):
            response = route.fetch()
            route.fulfill(response=response, body=response.text().replace(", maximum-scale=1, user-scalable=no", ""))

        zoomable.route(URL, allow_zoom)
        zoomable.goto(URL)
        zoomable.wait_for_timeout(2800)
        zoomable.evaluate("show(false)")
        fingers = context.new_cdp_session(zoomable)
        fingers.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 2})
        zoomable.wait_for_timeout(300)
        state = "[visualViewport.scale, document.body.classList.contains('zoomed')]"
        stuck = zoomable.evaluate(state)
        fingers.send("Input.synthesizePinchGesture", {"x": 190, "y": 300, "scaleFactor": 0.4})
        zoomable.wait_for_timeout(400)
        after = zoomable.evaluate(state)
        check("a page stuck zoomed in can be pinched back out", stuck == [2, True] and after == [1, False], (stuck, after))
        zoomable.close()
        page.bring_to_front()

        page.tap("[data-send='v up']")
        page.wait_for_timeout(500)
        check("volume up", page.inner_text("#voltext") == "45%", page.inner_text("#voltext"))
        page.tap("#mute")
        page.wait_for_timeout(500)
        check("mute", page.inner_text("#voltext") == "Muted")
        for action in ("playpause", "next", "prev"):
            page.tap(f"[data-send='k {action}']")
            page.wait_for_timeout(300)
        calls = re.findall(r"call (\S+) \S+ \S+ (\w+)", (TMP / "calls").read_text())
        check("media goes to the player that's playing",
              calls == [("org.mpris.MediaPlayer2.firefox.i1", m) for m in ("PlayPause", "Next", "Previous")], calls)

        page.screenshot(path=TMP / "portrait.png")
        page.set_viewport_size({"width": 780, "height": 360})
        page.wait_for_timeout(200)
        page.screenshot(path=TMP / "landscape.png")
        page.tap("#typebtn")
        page.wait_for_timeout(200)
        page.screenshot(path=TMP / "landscape-typing.png")
        check("everything fits in landscape", page.evaluate("[...document.querySelectorAll('#keys button, #clicks button')].every("
                                                            "b => b.getBoundingClientRect().bottom <= innerHeight)"))
        see_only(150)
        page.screenshot(path=TMP / "landscape-typing-small.png")
        got = press_right_near_its_corner()
        check("sideways, with little room above the phone's keyboard, no strip covers Right",
              not page.is_visible("#updown") and got == [(KEY, RIGHT, 1), (KEY, RIGHT, 0)], got)
        see_everything()
        page.tap("#typebtn")
        for width, height in ((375, 300), (390, 396), (390, 397)):
            page.set_viewport_size({"width": width, "height": height})
            for name in ("closed", "shortcuts", "speed"):
                page.evaluate("name => panel(name)", name)
                page.wait_for_timeout(200)
                page.screenshot(path=TMP / f"short-{height}-{name}.png")
                reachable, layout = page.evaluate(TOP_BUTTONS), page.evaluate(PANEL_LAYOUT)
                check(f"in a short upright window of {width} x {height} nothing covers the top buttons, panel: {name}",
                      reachable == 3 and not layout["cutOff"] and not layout["stripOverlaps"]
                      and not layout["overlaps"], (reachable, layout))
            check(f"the strips show in windows above 396 px, not lower: {height}",
                  page.is_visible("#updown") == page.is_visible("#sideways") == (height > 396))
        button = page.locator("#speedbtn").bounding_box()
        page.touchscreen.tap(button["x"] + button["width"] / 2, button["y"] + button["height"] / 2)
        check("and a tap on Pointer speed closes its panel there", not page.is_visible("#speed"))
        page.evaluate("panel('')")
        page.set_viewport_size({"width": 320, "height": 550})
        page.wait_for_timeout(200)
        status = page.evaluate(STATUS_LAYOUT)
        check("on a phone 320 px wide the status stays off the top buttons", status["right"] < status["buttons"], status)
        page.set_viewport_size({"width": 345, "height": 550})
        page.evaluate("panel('speed')")
        page.wait_for_timeout(200)
        layout = page.evaluate(PANEL_LAYOUT)
        page.screenshot(path=TMP / "narrow-speed.png")
        check("nothing overlaps at 345 x 550 with Pointer speed open", not layout["stripOverlaps"], layout)
        page.evaluate("panel('')")
        page.set_viewport_size({"width": 390, "height": 760})
        page.reload()
        page.wait_for_selector("body.online")
        check("PIN is remembered after a reload", True)

        for width, height in ((375, 553), (780, 360), (390, 760)):
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(200)
            closed = page.evaluate(PANEL_LAYOUT)
            pad_before = closed["pad"]
            page.screenshot(path=TMP / f"strips-{width}.png")
            page.tap("#shortcutsbtn")
            replaced = page.is_visible("#shortcuts") and not page.is_visible("#media")
            layout = page.evaluate(PANEL_LAYOUT)
            page.screenshot(path=TMP / f"shortcuts-{width}.png")
            check(f"nine shortcuts replace media and the pad keeps its height at {width} x {height}",
                  replaced and layout["pad"] == pad_before
                  and [name for _, _, name in sorted(layout["places"])] == list(SHORTCUTS), (pad_before, layout))
            check(f"no shortcut is cut off, overlaps or is under 44 px high at {width} x {height}",
                  not layout["cutOff"] and not layout["overlaps"] and min(layout["heights"]) >= 44, layout)
            both = closed, layout
            check(f"no strip is cut off or overlaps at {width} x {height}",
                  all(not each["cutOff"] and not each["stripOverlaps"]
                      and each["ends"]["strip"] == each["ends"]["sideways"] for each in both), both)
            check(f"Left, Esc and Right keep their height at {width} x {height}",
                  all(each["clicks"] == [64 if width > height else 84] * 3 for each in both), both)
            page.tap("#shortcutsbtn")
            check(f"and media comes back at {width} x {height}",
                  page.is_visible("#media") and not page.is_visible("#shortcuts"))

        def shortcut(name):
            return page.get_by_role("button", name=name, exact=True)

        def middle(name):
            box = shortcut(name).bounding_box()
            return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

        def hold(name, ms, meanwhile=lambda: None):
            touch("touchStart", middle(name))
            meanwhile()
            page.wait_for_timeout(ms)
            touch("touchEnd")

        def filled(name):
            return shortcut(name).evaluate("b => new DOMMatrix(getComputedStyle(b, '::before').transform).a")

        def seen_fill(name, ms):
            shortcut(name).evaluate(WATCH_FILL)
            got, _ = buzzes(lambda: hold(name, ms))
            touched, *sent = page.evaluate("buzzes")
            fill = page.evaluate("fill")
            full = next((at for at, part in fill if part == 1), 0)
            return got, {part for _, part in fill}, full, sent[0] - touched if sent else 0

        page.tap("#shortcutsbtn")
        page.keyboard.press("Shift")
        page.locator("#shortcutsbtn").focus()
        page.wait_for_timeout(300)
        ring = page.evaluate("(({ outlineStyle, outlineColor, backgroundColor }) => "
                             "[outlineStyle, outlineColor, backgroundColor])(getComputedStyle(document.activeElement))")
        check("the focus ring shows on the button of an open panel", ring[0] == "solid" and ring[1] != ring[2], ring)
        page.screenshot(path=TMP / "focus.png")
        closing = ["Close window", "Close tab"]
        tapped = [name for name in SHORTCUTS if name not in closing]
        before = len(output())
        got = during(lambda: [shortcut(name).tap() for name in tapped])
        check("each shortcut button presses its own keys", got == pressed(*tapped), got)
        said = action_lines(output()[before:])
        check("one line for each shortcut", said == [SHORTCUTS[name][0] for name in tapped], said)

        for name in closing:
            got = during(lambda: (shortcut(name).tap(), hold(name, 400), page.wait_for_timeout(200)))
            check(f"{name}: a tap and a short hold send nothing", got == [], got)
            before = len(output())
            got = during(lambda: hold(name, 700))
            said = action_lines(output()[before:])
            check(f"{name}: holding it presses its keys and prints one line", got == pressed(name)
                  and said == [SHORTCUTS[name][0]], (got, said))
            got = during(lambda: hold(name, 1500))
            check(f"{name}: holding it longer still sends once", got == pressed(name), got)

            def close_the_panel():
                page.wait_for_timeout(200)
                page.evaluate("document.getElementById('shortcutsbtn').click()")

            got, count = buzzes(lambda: hold(name, 500, close_the_panel))
            check(f"{name}: closing the panel during a hold sends nothing and doesn't vibrate again",
                  got == [] and count == 1 and not page.is_visible("#shortcuts"), (got, count))
            page.tap("#shortcutsbtn")

            _, short = buzzes(lambda: hold(name, 100))
            got, fills, full, sent = seen_fill(name, 700)
            check(f"{name}: a short hold vibrates once, a full one again when it sends",
                  (short, page.evaluate("buzzes.length")) == (1, 2), (short, page.evaluate("buzzes")))
            check(f"{name}: the fill is full when it sends, not before, and empties after", len(fills) > 9
                  and sent > 480 and abs(full - sent) < 80 and filled(name) == 0, (full, sent, filled(name)))

            x, y = middle(name)
            emptied = []

            def slide_off_and_back():
                page.wait_for_timeout(100)
                touch("touchMove", (x, y - 60))
                page.wait_for_timeout(50)
                emptied.append(filled(name))
                touch("touchMove", (x, y))

            got = during(lambda: hold(name, 600, slide_off_and_back))
            check(f"{name}: sliding off empties it and sends nothing, also after sliding back", got == []
                  and emptied == [0], (emptied, got))
            got = during(lambda: [hold(name, 600, lambda: touch("touchMove", (to, y))) for to in (x + 124, 4)])
            check(f"{name}: sliding off to the next button or the screen's edge sends nothing", got == [], got)
            got = during(lambda: hold(name, 700, lambda: touch("touchMove", (x + 8, y + 8))))
            check(f"{name}: a wobble inside the button still sends once", got == pressed(name), got)
            got = during(lambda: (touch("touchStart", (x, y)), page.wait_for_timeout(100), touch("touchCancel"),
                                  page.wait_for_timeout(200)))
            check(f"{name}: a touch that the phone cancels sends nothing", got == [], got)
            shortcut(name).focus()
            got = during(lambda: page.keyboard.press("Enter"))
            check(f"{name}: Enter on a physical keyboard sends it once", got == pressed(name), got)
            got = during(lambda: ([page.keyboard.down("Enter") for _ in range(5)], page.keyboard.up("Enter")))
            check(f"{name}: holding Enter sends it once", got == pressed(name), got)

        page.emulate_media(reduced_motion="reduce")
        got, fills, full, sent = seen_fill("Close tab", 700)
        check("with reduced motion the fill appears at once, when a hold sends", fills == {0, 1}
              and abs(full - sent) < 80 and got == pressed("Close tab"), (fills, full, sent, got))
        touch("touchStart", middle("Close tab"))
        for name, ms in (("early", 200), ("sent", 400)):
            page.wait_for_timeout(ms)
            page.screenshot(path=TMP / f"reduced-motion-{name}.png")
        touch("touchEnd")
        page.wait_for_timeout(150)
        check("and it is gone 150 ms after letting go", filled("Close tab") == 0, filled("Close tab"))
        page.emulate_media(reduced_motion="no-preference")
        page.tap("#shortcutsbtn")

        before = len(output())
        touch("touchStart", left)
        page.wait_for_timeout(100)
        page.close()
        time.sleep(0.4)
        got = events(output()[before:])
        check("closing the page releases a held button", got == [(KEY, LEFT, 1), (KEY, LEFT, 0)], got)

        page = context.new_page()
        page.add_init_script(COUNT_BUZZES)
        page.goto(URL)
        page.wait_for_selector("body.online")
        cdp = context.new_cdp_session(page)
        old_tab = browser.new_page()
        old_tab.goto(QR_URL)
        before = len(output())
        touch("touchStart", left)
        page.wait_for_timeout(100)
        held = events(output()[before:])
        touch("touchStart", left, (200, 250))
        for i in range(1, 5):
            touch("touchMove", left, (200 + i * 10, 250))
            page.wait_for_timeout(16)
        page.wait_for_timeout(100)
        code = ctrl_c(server)
        time.sleep(0.3)
        got = events(output()[before:])
        check("Ctrl+C releases a held button and exits with 0", held == [(KEY, LEFT, 1)] and (KEY, LEFT, 0) in got
              and code == 0, (code, got))
        check("Ctrl+C prints the line of an unfinished drag",
              action_lines(output()[before:]) == ["left button", "moved the cursor"], action_lines(output()[before:]))
        check("Ctrl+C frees both ports", not is_open("127.0.0.1", 8765) and not is_open("127.0.0.1", 8766))
        alive = subprocess.run(["ps", "-o", "command=", "-p", recorded("browser")[0].split()[0]],
                               capture_output=True, text=True).stdout
        check("Ctrl+C leaves the browser open", "sleep 600" in alive, alive)
        touch("touchEnd")

        check("Ctrl+C disconnects the phone", not page.evaluate("document.body.classList.contains('online')"))
        for width in (375, 390):
            page.set_viewport_size({"width": width, "height": 760})
            page.wait_for_timeout(100)
            status = page.evaluate(STATUS_LAYOUT)
            check(f"Looking for your Deck wraps beside the top buttons at {width}",
                  page.inner_text("#status") == "Looking for your Deck" and status["lines"] == 2
                  and status["right"] < status["buttons"], status)
            page.screenshot(path=TMP / f"looking-{width}.png")
        page.tap("#shortcutsbtn")
        _, count = buzzes(lambda: hold("Close tab", 700))
        check("a full hold while the Deck is away vibrates once, for the touch", count == 1, count)
        with contextlib.suppress(PlaywrightTimeout):
            old_tab.wait_for_selector("#pin", state="detached", timeout=10000)
        check("a QR page left open stops showing the old PIN", pin not in old_tab.content())
        old_tab.close()

        server = start("--dry-run")
        if server.poll() is None and shown_pin() == pin:
            ctrl_c(server)
            server = start("--dry-run")
        pin = shown_pin()
        wrong = not_the_pin()
        with contextlib.suppress(PlaywrightTimeout):
            page.wait_for_selector("#login", timeout=10000)
        check("after a restart, an open page is refused with its old PIN and asks for the new one",
              page.is_visible("#login") and "didn't match" in page.inner_text("#loginmsg")
              and page.evaluate("localStorage.getItem('pin')") is None, page.inner_text("body"))
        page.goto(URL + "#" + pin)
        check("and scanning the new code connects it with nothing typed", signed_in_without_a_trace(page))
        page.evaluate("localStorage.clear()")
        page.reload()
        for _ in range(6):
            login(wrong)
        check("five wrong PINs lock sign-in", "Too many" in page.inner_text("#loginmsg"))
        check("no page errors", not errors, errors)
        browser.close()

    reply = subprocess.run(
        ["curl", "-si", "-H", "Origin: http://other.example", "-H", "Connection: Upgrade", "-H", "Upgrade: websocket",
         "-H", "Sec-WebSocket-Key: eA==", URL + "ws"], capture_output=True, text=True).stdout
    check("other websites can't connect", " 403 " in reply.split("\n")[0], reply)
    check("nothing is written to the home folder", not list(HOME.rglob("*")), list(HOME.rglob("*")))
    server.terminate()
    check("kill stops it like Ctrl+C, with exit code 0", server.wait(5) == 0, server.returncode)
finally:
    for process in started:
        process.kill()
        process.wait(5)
    for line in recorded("browser"):
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(line.split()[0]), signal.SIGTERM)

print(f"\n{sum(results)} of {len(results)} passed. Screenshots: {TMP}")
raise SystemExit(not all(results))
