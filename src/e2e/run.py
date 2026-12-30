#!/usr/bin/env python3
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="deck-remote-"))
URL = "http://127.0.0.1:8765/"
env = dict(os.environ, HOME=str(TMP), E2E_DIR=str(TMP), PATH=f"{HERE / 'bin'}:{os.environ['PATH']}")
log = open(TMP / "log", "w")
server = subprocess.Popen([HERE.parent / "deck-remote", "run", "--dry-run"], env=env, stdout=log, stderr=log)


def output():
    return (TMP / "log").read_text()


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
    time.sleep(1)
    pin = re.search(r"PIN:\s+(\d{6})", output())[1]
    wrong = "000000" if pin != "000000" else "111111"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 390, "height": 760}, has_touch=True,
                                      is_mobile=True, device_scale_factor=2)
        page = context.new_page()
        errors = []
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
finally:
    server.terminate()
    server.wait(5)

print(f"\n{sum(results)} of {len(results)} passed. Screenshots: {TMP}")
raise SystemExit(not all(results))
