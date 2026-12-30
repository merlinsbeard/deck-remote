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
BACKSPACE, ENTER, SHIFT, ARROW_UP = 14, 28, 42, 103
LETTERS = dict(zip("qwertyuiop", range(16, 26))) | dict(zip("asdfghjkl", range(30, 39))) \
    | dict(zip("zxcvbnm", range(44, 51))) | {" ": 57, "'": 40, "1": 2, "\b": BACKSPACE, "\n": ENTER}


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
        page.tap("#typebtn")
        page.set_viewport_size({"width": 390, "height": 760})
        page.reload()
        page.wait_for_selector("body.online")
        check("PIN is remembered after a reload", True)

        before = len(output())
        touch("touchStart", left)
        page.wait_for_timeout(100)
        page.close()
        time.sleep(0.4)
        got = events(output()[before:])
        check("closing the page releases a held button", got == [(KEY, LEFT, 1), (KEY, LEFT, 0)], got)

        page = context.new_page()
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
