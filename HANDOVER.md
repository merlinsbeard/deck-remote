# Deck Remote handover

A phone-browser remote for a Steam Deck. One Go binary runs on the Deck, serves a touchpad page over Wi-Fi, and turns touches and typing into mouse, keyboard, media and volume input.

## Status

**First iteration finished on 30 December 2026.** Ben is using it on his Deck, typing from his phone included, and called it a good first iteration. There are no known open bugs in that version.

**Second iteration built on 31 December 2026.** `./deck-remote` now starts the remote and shows a QR code that signs the phone in, and Ctrl+C stops it. Each start makes a new PIN. The terminal prints what the phone does. GitHub Actions checks each pull request and publishes releases. This iteration has only run with `--dry-run`, never on a Deck or with a real phone.

**Third iteration built on 31 December 2026.** Two strips beside the pad scroll with one thumb, and a panel has nine shortcuts, such as copy, paste and close tab. This iteration has also only run with `--dry-run`, never on a Deck or with a real phone.

There are no open decisions.

## Features

| On the phone | On the Deck |
|---|---|
| Scan the QR code | Signs in, with nothing typed |
| Drag on the pad | Move the cursor, faster swipe goes further |
| Tap | Left click |
| Two-finger tap | Right click |
| Two-finger slide | Scroll |
| Slide on the right strip | Scroll up and down, with one thumb. Hidden while the keyboard is open and leaves little room, as with the phone sideways |
| Slide on the strip under the pad | Scroll sideways. Hidden while the keyboard is open |
| Pinch | Zoom, sent as Ctrl + scroll |
| Left, Right, Esc | Pressed for as long as you hold them, so Left + drag works |
| Keyboard button | Opens the phone's keyboard and types live, with Tab, Backspace and arrow keys on the page |
| Shortcuts button | Swaps media and volume for nine buttons: close window, copy, paste, close tab, previous and next tab, zoom out, reset the zoom, zoom in. Tap it again to swap back |
| Hold Close window or Close tab | Closes it after half a second. The button fills while you hold, and the phone vibrates when it is sent. Letting go earlier or sliding off does nothing |
| Slider button | Pointer speed from 0.4 to 4, remembered on each phone |
| Previous, play/pause, next | Sent to the active media player |
| − and + | Volume in 5% steps, hold to repeat |
| Tap the percentage | Mute or unmute |

While it runs:

- The QR code is in the terminal and on a page that opens by itself in the Deck's browser. The address and PIN are next to it.
- The terminal prints one line per action, with the time. Moving, scrolling, zooming and typing print one line per burst.
- Ctrl+C releases every button and stops everything, and the phone loses its connection. The Deck's browser stays open.
- The next start has a new PIN. A phone page that stayed open asks for it, and scanning the new QR code connects.

## Commands

Run the build and test commands from the top of the repo.

```
# build (Go 1.22 or later, one dependency that go build downloads)
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o deck-remote .

# on the Deck: start it and show a QR code, Ctrl+C stops it
./deck-remote

# try it anywhere: prints mouse and key events, doesn't need /dev/uinput
./deck-remote --dry-run

# tests
go vet ./... && go test ./...
python3 e2e/run.py        # needs Playwright and a built ./deck-remote
golangci-lint run         # v2.16.0, the version the pipeline uses
```

Anything else after `./deck-remote` prints the help and starts nothing. A dry run prints mouse and key events instead of sending them, but everything else is real: it runs `wpctl` and `busctl`, and opens the browser.

After an update, close the page on the phone, then scan the QR code again or open the address in a new tab. A page that stays open keeps running the old JavaScript, also after a new scan, and a refresh can bring back an old zoom.

Browsers rename repeat downloads to `deck-remote(1).tar.gz`, which once led to an old version being used again. To see which version the Deck is serving, look for something new in the page, for example `curl -s http://localhost:8765 | grep -c undoZoom`. It prints 0 on older versions.

It prints to its terminal, and nothing is saved.

## Files

At the top, the program itself:

| File | What it does |
|---|---|
| `main.go` | Start and stop order, the PIN, the address, the help |
| `qr.go` | Draws the QR code, serves the QR page, opens the browser |
| `qr.html` | The QR page, embedded in the binary at build time |

In `internal/phone/`, everything the phone talks to:

| File | What it does |
|---|---|
| `server.go` | HTTP, a minimal WebSocket, sign-in, routing of phone messages |
| `actions.go` | Turns phone actions into log lines, and joins bursts |
| `page.html` | The whole phone page, embedded in the binary at build time |

In `internal/deck/`, everything that acts on the Deck:

| File | What it does |
|---|---|
| `deck.go` | The only functions that the other packages can use |
| `input.go` | Virtual mouse and keyboard through `/dev/uinput` |
| `smooth.go` | Spreads movement into 4 ms steps, handles Ctrl for pinch zoom, and presses the shortcuts |
| `typing.go` | Turns text into key presses on a US layout |
| `media.go` | Volume through `wpctl`, media through MPRIS using `busctl` |

Each test is next to the code it tests. The rest:

| File | What it does |
|---|---|
| `e2e/` | Browser test with stand-ins for `wpctl`, `busctl` and `xdg-open` |
| `.github/workflows/ci.yml` | Lint, then tests |
| `.github/workflows/release.yml` | Builds and publishes a release |
| `.golangci.yml` | Linter settings: the standard checks plus `gofmt` |
| `PRODUCT.md` | Who it is for, what it does, and what design changes must respect |
| `THIRD_PARTY_LICENSES.txt` | The licences of Go and `rsc.io/qr`. Both ask for it to go with the program |

Movement path: `page.html` → WebSocket → `Server.handle` → `Deck.Move` → `smoother` → `input` → `/dev/uinput`.
Media and volume go through a separate queue (`Server.work`), so a slow command never holds up the cursor.
Log path: `Server.handle`, and the typing branch of `Server.websocket`, → `actionLog` → terminal.

On the Deck it is one file, and it writes no others. The PIN is only in memory.

## Messages

Text over WebSocket at `/ws`, 125 bytes at most. The first message must be the PIN.

| Phone sends | Meaning |
|---|---|
| `a 123456` | Sign in |
| `m dx dy` | Move, in pixels |
| `s dx dy` | Scroll, 120 is one wheel notch |
| `z n` | Zoom n steps, positive is in |
| `c l`, `c r` | Click |
| `b l 1`, `b l 0` | Press and release: `l`, `r`, `esc`, `tab`, `backspace`, `up`, `down`, `left`, `right` |
| `t text` | Type printable ASCII. `\b`, `\t` and `\n` characters press Backspace, Tab and Enter |
| `k playpause`, `k next`, `k prev` | Media |
| `v up`, `v down`, `v mute` | Volume |
| `x copy`, `x paste` | Ctrl+Insert, Ctrl+V |
| `x prevtab`, `x nexttab`, `x closetab` | Ctrl+Page Up, Ctrl+Page Down, Ctrl+W |
| `x zoomin`, `x zoomout`, `x zoomreset` | Ctrl+=, Ctrl+-, Ctrl+0 |
| `x closewindow` | Alt+F4 |

| Deck sends | Meaning |
|---|---|
| `ok`, `badpin`, `locked` | Sign-in result |
| `v 40 0` | Volume percent, then 1 if muted |

The QR code holds `http://<address>:8765/#<PIN>`. The page reads the PIN from the part after `#`, removes it from the address bar and signs in with the normal `a` message.

What the terminal prints:

| Phone sends | Line |
|---|---|
| `c l`, `c r` | `left click`, `right click` |
| `b l 1`, `b r 1`, `b esc 1`, `b up 1` and the other arrows | `left button`, `right button`, `Esc`, `arrow up`. Nothing on release |
| `t text`, `b tab 1`, `b backspace 1` | `typed 5 characters`, one line per burst |
| `m`, `s`, `z` | `moved the cursor`, `scrolled`, `zoomed`, one line per burst |
| `k playpause`, `k next`, `k prev` | `play/pause`, `next`, `previous` |
| `v up`, `v down`, `v mute` | `volume up`, `volume down`, `mute` |
| `x copy`, `x paste` | `copy`, `paste` |
| `x prevtab`, `x nexttab`, `x closetab` | `previous tab`, `next tab`, `close tab` |
| `x zoomin`, `x zoomout`, `x zoomreset` | `zoom in`, `zoom out`, `zoom reset` |
| `x closewindow` | `close window` |

## Settings to tune

| Setting | Where | Now | Effect |
|---|---|---|---|
| `POINTER` | `internal/phone/page.html` | 1.6 | Standard cursor speed, until changed with the slider |
| `SCROLL` | `internal/phone/page.html` | 1 | Negative flips the direction. Also change `e2e/run.py`, which expects 1 |
| `ZOOM` | `internal/phone/page.html` | 0.14 | Lower zooms faster |
| `smoothing` | `internal/deck/smooth.go` | 14 ms | Higher is smoother but lags more |
| `volumeStep` | `internal/deck/media.go` | 5 | Percent per press |
| `port` | `main.go` | 8765 | Also change the firewall rule, `README.md`, `qr_test.go` and `e2e/run.py` |
| `qrPort` | `qr.go` | 8766 | Also change `README.md`, `qr_test.go` and `e2e/run.py` |
| `burstPause` | `internal/phone/actions.go` | 1 s | A pause this long ends a burst in the log |

## Decisions, and why

- **Go binary.** Ben asked for it so there is nothing to install. It replaced a first draft in Python.
- **Two packages, `phone` and `deck`.** Ben didn't want all the code in one folder. `phone` is everything the phone talks to, and `deck` is everything that acts on the Deck. The program at the top imports both, `phone` imports `deck`, and `deck` imports neither. So nothing outside `deck` can reach key codes or `/dev/uinput`, only the functions in `deck.go`. The folders follow [Go's official layout](https://go.dev/doc/modules/layout): the program at the top, its packages in `internal/`.
- **One command starts it, Ctrl+C stops it.** Ben wants the remote only when he needs it, and wants it simple. He already has the program, so there is no install and no service. The remote and the QR page are one process, so one Ctrl+C stops both.
- **A new PIN each start, only in memory.** Ben asked for it: he uses the remote on his own network only. There is no PIN file and no command to change the PIN, and an old QR code is useless after the next start. The price is that each phone has to scan again.
- **No encryption.** Ben chose on 31 December 2026 to leave it out and keep it simple. An optional HTTPS patch, `src/encryption.patch`, is in git history at `cedb620`.
- **The QR code carries the PIN.** Scanning is enough to sign in. The PIN is after `#`, a part of the address that browsers never send over the network. Opening the address by hand still asks for the PIN.
- **The QR page has its own port, for this Deck only.** Anyone who can load it gets the PIN, and port 8765 is open to the whole network.
- **One dependency, `rsc.io/qr`.** It has no dependencies of its own and is built into the binary. Writing an encoder by hand would take a few hundred lines. Drawing the code with JavaScript would need a second encoder, because the terminal needs one in Go.
- **Typing is logged as a number of characters.** The log is made from the phone's messages, not in `input.go`. That file sees 4 ms movement steps and key codes, so its log would be noisy and would show the typed text.
- **A pause ends a burst.** A new "finger lifted" message would do it too, but a 1 second pause needs no change to the messages.
- **Shortcuts are a fixed list of names.** The phone sends `x copy`, never a key. So nothing on the network that has the PIN can press any key combination it likes.
- **Copy is Ctrl+Insert, not Ctrl+C.** Ctrl+C in the terminal that runs `./deck-remote` stops it. Older versions of KDE's terminal don't copy with Ctrl+Insert, which is harmless.
- **Tabs change with Ctrl+Page Up and Ctrl+Page Down, not Ctrl+Tab.** With one Firefox setting, Ctrl+Tab goes to the last used tab instead of the next one.
- **Close window and Close tab need a hold of half a second.** Closing loses something, and the buttons are pressed without looking. For the same reason they are on the left, farthest from the right thumb.
- **SteamOS stays read-only.** The program is one file in the home folder. System updates can wipe changes to the system partition.
- **No root.** SteamOS's Steam Input rules let the logged-in user open `/dev/uinput`. It refuses to run with sudo, because `wpctl` and `busctl --user` need the user's own session. As root, both would fail without a message, and the media and volume buttons would only send key presses.
- **Hand-written WebSocket.** The build workspace couldn't reach Go's module proxy. It covers only small unfragmented messages. Swapping in `github.com/coder/websocket` is fine if more is needed.
- **Media through MPRIS, not media keys.** Game Mode may have nothing listening for media keys. Key presses are the fallback for media and for volume.
- **Movement is smoothed on the Deck.** Fast swipes used to jump. Wi-Fi delivered movement in bursts, and the speed boost was based on the size of one touch event. The boost now uses average finger speed.
- **Typing copies changes in a real text field.** Phone browsers only open their keyboard for a text field, and phone keyboards rarely send usable key events. So there is an invisible field, and the page compares the field before and after each change, then sends backspaces and new letters. Swipe typing and suggestions work this way.
- **Pinch is Ctrl + scroll.** It zooms in steps, and in browsers it changes the page zoom level. Smooth macOS-style zoom would need an emulated multi-touch touchpad. That is a bigger job, and Game Mode may not support it.

## Behaviour to keep

- Finish pending movement before any press, so clicks land where the finger stopped (`smoother.button`).
- Release Ctrl before any press or normal scroll, and 200 ms after the last zoom step. Otherwise a click becomes Ctrl+click.
- Release held buttons when a phone disconnects.
- Keep the `Origin` check in `Server.websocket`. It stops other websites on the phone from connecting.
- Keep the lockout: five wrong PINs block sign-in for 30 seconds.
- Hold the `smoother` lock for each whole keystroke, so Shift can't overlap with a click (`typeText`).
- Hold the `smoother` lock for a whole shortcut, from before the held key goes down until `ctrlSettle` after it is up (`smoother.shortcut`). Otherwise a click can land as Ctrl+click or Alt+click.
- Take the `smoother` lock to close the input devices (`smoother.close`). Without it, a shortcut that starts after the last release could be cut off with Ctrl or Alt still down.
- Keep the text field invisible but full size and in view, with large text. Safari zooms or scrolls to small or hidden fields. Page zoom is turned off for the same reason.
- Never close the keyboard based on page height. Phones change it in steps while the keyboard slides up, and an earlier version closed the keyboard as soon as it opened.
- Keep `undoZoom`. With zoom turned off, a browser that restores an old zoom after a refresh leaves the person stuck zoomed in. This happened on Ben's phone. It couldn't be reproduced in Chromium, where the reset has no effect either, so it is unconfirmed. The tested part is the fallback: while the page is zoomed in, pinching zooms the page back out instead of zooming on the Deck.
- Keep the invisible mark at the start of the text field. Without it, Backspace does nothing when the field is empty.
- Clear the text field after any click or key button. The Deck's cursor may have moved, and a late autocorrect would delete the wrong text.
- Never log what is typed. The log only counts the characters. Only `--dry-run` prints key events.
- Keep the start order in `run`: signals, address, port 8766, input devices, port 8765, then the QR code, the address and PIN, and the browser. A second copy fails on port 8766 without touching anything.
- Make the PIN and work out the address once per start, in `run`. The QR code, the QR page and the terminal must all show the same ones.
- Keep the stop order: release every button, print the open burst (`Server.Stop`), then close the input devices and return.
- Keep the QR page on `127.0.0.1`, and keep its `Host` check. Without the check, a website open on the Deck could point its own name at 127.0.0.1 and read the PIN.
- Keep `Cache-Control: no-store` and `X-Frame-Options: DENY` on the QR page, so the PIN isn't stored and other websites can't show the page inside theirs.
- Remove the PIN from the phone's address bar as soon as the page has read it (`pinFromAddress`).
- When a PIN is refused, erase the stored one only if it is the refused one. Another website can open the page with a wrong PIN after the `#`, and that must not wipe a good stored PIN.
- The action log may drop lines, but must never hold up the phone. Ctrl+S pauses a terminal, and anything that prints to it then waits. When the log waited too, a held button was never released.
- Refuse root, except in a dry run. The reason is under "No root" above.
- Without Wi-Fi, stop with a message before opening a port. There is no address to put in the QR code.
- Keep keys 1 to 31 registered on the virtual keyboard. Without all of them, Linux doesn't class it as a full keyboard.
- Choose scroll or pinch in `flush()`, after both fingers have reported. Choosing on each finger's event mistakes fast scrolls for pinches.

## Details the code relies on

The code has no comments, so the reasons live here.

**What other packages see (`internal/deck/deck.go`)**

- `Deck` is a struct and not a Go `interface`, because `deck.Open(true)`, a dry run, is the stand-in that tests need.
- `Deck.Media`, `Deck.Volume` and `Deck.VolumeState` are called only from `Server.work`, one at a time. `media.lastPlayer` has no lock.

**Input (`internal/deck/input.go`)**

- `device.fd` is -1 in a dry run, and `closedFD` (-2) after `close`. Then `emit` does nothing. Text can still be on its way when the program stops, and treating a closed device as a dry run would print its key codes.
- Button codes from 0x110 are mouse buttons. Lower codes go to the keyboard device.
- The setup struct is the kernel's `uinput_setup`, 92 bytes. Bus type 6 means "virtual".
- Each event starts with 16 empty bytes. The kernel fills in the time.
- `input.scroll` takes 1/120ths of a wheel notch, and also sends whole notches for older apps.
- Each entry in `shortcuts` is the key that is held, then the key that is tapped. `keyCodes` registers both, because Linux drops keys that a virtual keyboard didn't register.

**Movement, zoom and shortcuts (`internal/deck/smooth.go`)**

- `smoother.pending` holds move x, move y, scroll x, scroll y.
- `smoother.ctrlTimer` is set only while Ctrl is held for a pinch. Each zoom step replaces the timer, so an old timer checks that it is still the current one before it releases Ctrl.
- `ctrlSettle` is there because the mouse and keyboard are separate devices. The desktop needs a moment to see Ctrl change before the next wheel turn or click.
- `smoother.shortcut` waits `keyTime` with both keys down, because apps can miss keys that are faster. It ends with `ctrlSettle`, still under the lock, so a click can't overtake the release.

**Typing (`internal/deck/typing.go`)**

- `keyTime` is 4 ms because apps can miss keys that are faster.

**Connection and queues (`internal/phone/server.go`)**

- `Server.handle` waits until a shortcut is finished. So a phone that disconnects can't leave one half done, and shortcuts aren't in `client.held`.
- The Deck pings every 4 seconds. After 12 seconds of silence it closes the connection, because the phone slept or left Wi-Fi.
- When a queue is full, new messages are dropped: 200 waiting typing messages (about 20,000 characters), or 20 waiting media and volume presses.

**Media (`internal/deck/media.go`)**

- `pickPlayer` prefers a player that is playing, then the one last controlled.
- `volumeState` returns an empty string when the volume is unknown.

**Start and QR code (`main.go`, `qr.go`)**

- `signal.Notify` comes first in the start order, so an early Ctrl+C still releases everything.
- The `net.Dial` in `remoteURL` sends nothing. It only asks which network card would be used. `probeAddress` is a variable so that a test can act as if there is no Wi-Fi.
- `serveQRPage` opens port 8766 and returns the QR code, which the terminal shows too. `qrPort` is a variable so that a test can use any free port.
- `NewServer` makes the action log before it starts anything. Setting it later would be a race with the first phone, and the log's functions crash on a nil `*actionLog`.
- `terminalQR` sets black and white itself (256-colour 16 and 231). Otherwise a light terminal theme shows the code inverted, and some phones can't read that. One character holds two squares, one above the other.
- The QR page reloads itself every 5 seconds. The Deck's browser stays open after Ctrl+C, and a tab from an earlier start would otherwise keep showing its dead QR code and PIN next to the new one.
- The picture on the QR page is a `data:` address inside the page. It is passed as `template.URL`, because Go's templates block `data:` addresses otherwise.
- `openBrowser` uses `Setsid`. Otherwise Ctrl+C in the terminal would also reach the browser and close it. Its errors are ignored, because the terminal always prints the page's address. `xdg-open` can also start and then fail, for example over SSH.
- `_ =` marks an error that is ignored on purpose. The linter's `errcheck` stays on, so a new ignored error is still found. One of them can hide a real failure: a failed write to `/dev/uinput`.

**Action log (`internal/phone/actions.go`)**

- `actionNames` also decides which media, volume and shortcut messages are accepted. A new one needs its key in `mediaKeys`, `volumeKeys` or `shortcuts` in `input.go`, and its name here.
- `print` puts each line in the channel `actionLog.lines`, and one goroutine writes them to the terminal, in order. The channel holds 100 lines. When it is full, new lines are dropped.
- An empty line in the channel is not printed. It makes the goroutine report on `flushed` that everything before it is written. `flush` waits 200 ms for that at most, so a paused terminal can't stop the program from ending.
- There is one open burst and one timer. Another action, or a burst of another kind, prints the open burst first, so lines stay in order.
- Each `add` replaces `actionLog.timer`. A late old timer checks that it is still the current one before it ends the burst. No test covers this.
- The time on a burst's line is when the burst ended.
- Actions are logged in `Server.handle`, not in `enqueue`, because the refresh every 4 seconds goes through `enqueue` too.
- Media and volume presses are logged even when the full queue drops them. Dropped typing isn't logged.
- Messages the page never sends, such as `c esc`, are accepted but print nothing.

**Page (`internal/phone/page.html`)**

- `pinFromAddress` accepts exactly six digits, which win over a stored PIN. It also runs on `hashchange`. Without that, scanning into a tab that already shows the page would do nothing and leave the PIN in the address bar.
- `pinFromAddress` lets go of the old connection before it closes it. Otherwise a late `badpin` for the old PIN would erase the scanned one.
- After a restart, an open page tries its old PIN once. `badpin` clears `pin`, so the page shows the PIN form and doesn't try again by itself.
- Pointer speed-up uses finger speed averaged over about 40 ms, so one late or oversized touch event can't make the cursor leap.
- Travel under 5 px is ignored as the wobble of a tap.
- The empty `click` listener on the pad looks useless, but keep it. Chromium moves a touch to the nearest element with a `click` listener. Without one on the pad, a tap up to 12 px beside a strip went to the strip and did nothing.
- The strips are next to `#pad` in the page, not inside it. Touches on something inside the pad also reach the pad's handlers, and would move the cursor.
- Touches on a strip never go into `fingers`. So the pad doesn't count them, and a strip can share `wheel` and `flush` with it. A tap or drag on the pad works as usual while a finger rests on a strip.
- A strip sends nothing until the finger is 5 px from where it started, the pad's limit for a tap. Then those 5 px count too. It forgets the finger when it lifts, because a mouse keeps moving over the strip after its button is up.
- A strip vibrates when touched, and once per wheel notch, which is 120 units or 30 px.
- `WHEEL` holds the units per pixel, sideways and then up and down. Two fingers and the strips share it, so they always scroll the same way.
- `#touch` has three rows: the pad, 44 px for the sideways strip, and the buttons. With `typing` it has two, because the sideways strip is hidden. Each screen shape sets its own rows, so a new row goes in each of them. Without a row for the strip, Left, Esc and Right shrink to 24 px.
- `#updown` lies over the pad and starts 64 px down, just below the top buttons. Its `box-shadow` is the 3 px gap around it, in the colour behind the pad. `#hint` ends 67 px from the right, so its text doesn't run under the strip.
- While typing, `#updown` is hidden when `#touch` is 180 px high or less. The strip needs 124 px of pad: it starts 64 px down, and has 20 px of padding and two arrows of 20 px. With less, the arrows shrink. Under 138 px the strip also covers Right and takes its touches.
- That rule is a `@container` rule, so `#touch` has `container-type: size`. It looks at the real room. `@media` can't: it never sees the "Can't type" note, and on some phones not the keyboard either.
- The sideways layout needs a width of 480 px. Without that, a short upright window, such as 375 x 300, would get it too, with Pointer speed off the screen.
- In an upright window of 540 px or lower, the speed panel takes the place of media and volume, and the hint is hidden. With both on the page, the pad was 0 px high at 397 px, and the strips covered the top buttons.
- An upright window of 396 px or lower has no room for the strips above media and volume. The arrows no longer fit, and in lower windows the strips would cover the top buttons. So the strips are hidden there, and the buttons under the pad are 44 px high. While typing, media and volume are gone, so only the `@container` rule hides the right strip.
- On a phone narrower than 360 px the three top buttons are 48 px wide, not 54, so that "Connected" doesn't touch them. The hint is hidden there with the speed panel open, because it wraps up under the buttons.
- `.strip` needs `position: relative`. The pad has it too, and would cover the strip otherwise.
- A two-finger touch is decided once as a scroll or a pinch, and stays that way until the fingers lift.
- `noTap` keeps focus in the text field and stops double-tap zoom. The `mousedown` handler also stops the pad and buttons from closing the phone's keyboard.
- Losing focus closes the typing panel only if it lasts 250 ms.
- `readField` does nothing while offline. It catches up on the next letter.
- `fit` stops while the page is zoomed in, because the sizes mean something else then.
- `panel` puts the name of the open panel on `body` as a class. The styles use `typing`, `shortcuts` and `speed`.
- The shortcuts are three rows of 44 px with gaps of 5 px. That is 142 px, the same as media and volume, so the pad keeps its height when they swap.
- `#status` ends 192 px from the right edge of the pad, just before the three top buttons. "Looking for your Deck" would run under them otherwise. Its dot has `flex: none`, or it gets narrower when the text wraps.
- `data-hold` marks the buttons that need a hold. Their timer sends once, and only if `#shortcuts` is still visible. Otherwise closing the panel during a hold would still close the window. It also checks `online`, as `send` does, so the phone doesn't vibrate for something that wasn't sent.
- The hold uses a timer, and the fill is only styling. The timer's 500 ms and the fill's `.5s` must stay equal, or the button looks done before or after it sends.
- When the phone asks for reduced motion, the fill doesn't move. It appears at once after `.5s`, when the shortcut is sent. The fill is a `::before`, which `*` doesn't match, so that rule names `::before` too.
- Sliding off a hold button stops its timer and empties it. Sliding back doesn't start it again. The finger is captured by the button, so its `pointermove` listener has to compare the position with the button's box.
- A hold button vibrates again when it sends, because the person looks at the TV.
- Hold buttons have their own `click` listener for physical keyboards, which sends at once. The one in `pressable` presses and lets go in the same moment, so the timer never ends.
- Holding Enter repeats the click, so hold buttons ignore `keydown` events with `e.repeat`.
- The button of an open panel has a dark focus ring. The normal one has the same colour as the button.
- Hold buttons don't get the lighter colour of a pressed button. Their text would be hard to read on it once the fill is behind it. `isolation` keeps the fill between the button's colour and its text.
- `undoZoom` changes the viewport tag to make the browser reapply it, and puts it back after 150 ms. Any sooner and the change is never applied.
- The `click` handler in `pressable` is for people using a physical keyboard.

**Tests**

- `e2e/run.py` needs a network connection, and ports 8765 and 8766 free, so stop a copy that runs on the same machine first. It stops if the stand-in for `xdg-open` isn't the one used. It prints the folder with its screenshots at the end.
- It gives the program an empty `HOME`, and checks at the end that it is still empty.
- `PAGE_SQUARES` reads the picture on the QR page as squares of 8 px, the size `rsc.io/qr` draws. The picture and the terminal both have a border of 4 squares, so they can be compared line by line.
- The restart test starts the program once more if the new PIN is the same as the old one, which happens 1 time in a million.
- In the browser test, VLC is paused and Firefox is playing. The `wpctl` stand-in keeps volume and mute in `$E2E_DIR/vol`.
- `TestClosedDevicePrintsNothing` runs itself as a second process, to see everything that is printed.
- `TestPausedTerminalBlocksNothing` uses a terminal that never finishes a write, and more actions than the log can hold. It also runs itself as a second process, and reads the events of a dry run there. The last one must be the release of the held button.
- `TestWithoutWiFiItDoesNotStart` and `TestQRCodeHoldsAddressAndPIN` change `probeAddress`, so they need no network.
- The browser test finds the shortcut buttons by the name a screen reader reads, and compares the exact key events. No other test shows that a button, its name in `actionNames` and its keys in `shortcuts` belong together.
- The scroll strips are compared with a two-finger slide in the same run. Both use `WHEEL`, so two checks also expect the exact amounts and directions. The first pixels, before the pad decides on a scroll, count too, so its amounts are exact as well.
- In the test with two fingers on a strip, only the second one moves at the end. While both move, the jumps between them cancel out, and the test would miss them.
- `PANEL_LAYOUT` compares the strips with the top buttons, the hint, Left, Esc and Right. It doesn't compare them with the pad, because the right strip lies over it on purpose.
- After the 400 ms hold, the browser test waits 600 ms. A timer that wasn't stopped would send in that time.
- `COUNT_BUZZES` replaces the phone's vibration, and keeps the time of each one. `WATCH_FILL` keeps the size of the fill in each frame. Both use the page's own clock, so a slow test machine doesn't change the difference between them.
- "Looking for your Deck", and a hold that can't be sent, are checked while the program is stopped.
- `see_only` changes only the visible height, as a phone's keyboard does. The window keeps its size, so the `@media` rules don't change.
- The keyboard test shrinks the visible height before the page height, because iPhones do it in that order.
- The stuck-zoom test has to allow zoom first, and waits 2.8 seconds for the page's own `undoZoom` checks to finish.
- `TestBurstsAreSpreadOut` plays a fast swipe, 40 px per 16 ms, with Wi-Fi holding back 5 messages at a time. Two steps of more than 90 px are allowed, because a pause of the test machine makes one burst jump. Without smoothing, all 6 bursts do.
- `TestShortcutIsReleasedBeforeAClick` checks only the order of the events. That can't show that a wait is missing, because the test's mouse and keyboard share one pipe, so `TestShortcutHoldsItsKeysAndThenTheLock` measures the waits. It takes the longest of 5 tries and expects half of each wait, because a busy machine can make one try look shorter than it was.
- Key codes in `input.go` and `typing_test.go` come from `linux/input-event-codes.h`.

## Pipelines and releases

- `ci.yml` runs on each pull request. `lint` runs first, then `test`: the Go tests and the browser test. `test` doesn't run when `lint` fails.
- `release.yml` runs when a merge to `main` changes what the program is built from: a `.go` or `.html` file, `go.mod` or `go.sum`, but not a `_test.go` file. When the program embeds a new kind of file, add it to `paths` there, or changing that file makes no release. It runs `ci.yml` again, because `main` can differ from what the pull request tested. Then it builds the program and publishes it with `THIRD_PARTY_LICENSES.txt`.
- **To make a release, merge a change to one of those files.** The pipeline takes the newest `v*` tag and adds 1 to its last number. The first release is `v0.0.1`. To move to `v0.1`, tag `v0.1.0` by hand, and the next merge makes `v0.1.1`. Changing only the docs or the tests makes no release.
- The publish job stops without a release when the newest tag already contains its commit. Otherwise, running an old failed release again would publish older code as the newest version. So tag by hand only after that commit's own release is done. Without any tags, git prints `fatal: Not a valid object name` there, which is harmless.
- `cache: false` in the publish job: the published program is built only from downloads that Go checks against `go.sum`, not from a cache that another pipeline run saved.
- The newest build is always at `https://github.com/merlinsbeard/deck-remote/releases/latest/download/deck-remote`. Keep the file's name, because that address depends on it.
- It is a release and not a file attached to the pipeline run, because GitHub deletes those after 90 days by default.
- `gh release create` makes the tag and the release together. `gh` is already on GitHub's machines, so no action made by others gets write access. Only the publish job can write.
- `fetch-depth: 0` is needed to see the tags.
- One release runs at a time, so two quick merges can't pick the same number. A third quick merge cancels the one that is waiting. Its changes ship in the newer release.
- Published builds use the newest Go, not the 1.22 in `go.mod`, to get security fixes.
- Failed checks don't block a merge. That is a repository setting.
- When a dependency is added or updated, update `THIRD_PARTY_LICENSES.txt`.

## What has been checked

- **On Ben's Deck and phone:** the cursor, pinch and Esc version, and typing with the phone's keyboard after the fix that keeps it open. Opening the page in a new tab cleared the stuck zoom.
- **Not known:** which phone and browser he uses, whether he uses Desktop or Game Mode, and whether he has tried the speed slider, swipe typing, autocorrect or each media button.
- **On a Mac with `--dry-run` only:** everything in the second iteration. That covers both QR codes, signing in by scanning, the action log, Ctrl+C, and a restart with a new PIN, in Chromium and with a stand-in for `xdg-open`. OpenCV read the QR codes. No phone has.
- **In tests only:** event sizes and codes against the Linux headers, burst smoothing, Ctrl handling, shortcuts, key mapping, and the full page in a phone-sized Chromium, the scroll strips included.
- **Not checked:** the scroll strips on a real phone, also whether sliding near the edge of the screen sets off the phone's own back gesture, the shortcuts on a Deck, Ctrl+Insert included, the shortcuts panel and the half-second hold on a real phone, the downloaded program on a Deck, that it refuses sudo, whether the QR page opens in Game Mode, the release pipeline on GitHub, a real terminal paused with Ctrl+S (a test with a stand-in terminal shows that the log doesn't hold up the phone, but a dry run still waits, because it prints its events), the automatic zoom reset on a real phone, and Android's back button with the keyboard open. The keyboard button may need two taps after that.

## Known limits

- It uses plain HTTP, so others on the same network could read the PIN and anything typed, including passwords. Use it only on trusted Wi-Fi.
- Typing covers English letters, numbers and symbols, and expects a US keyboard layout on the Deck. Other characters, such as ñ and emoji, are skipped and the page says so.
- The only Ctrl and Alt shortcuts are the nine on the shortcuts panel.
- A two-finger tap, slide or pinch needs both fingers on the pad. With one of them on a strip, a tap is a left click.
- An upright window under about 290 px high is too short for the pad. At 290 px the pad is 57 px high, just below the top buttons.
- The QR code holds the PIN. Anyone who can see the Deck's screen, or a photo of it, can sign in until you stop it.
- The phone's browsing history can keep the scanned address, with the PIN in it. This was seen in Chromium and not checked in Safari. After the next start, that PIN is useless.
- Another website that knows the Deck's address can open the phone page with wrong PINs after the `#`, and block sign-in for 30 seconds. It can't read the PIN or erase the stored one.
- Each phone page left open from an earlier start tries its old PIN once, which counts as a wrong PIN. Five such pages block sign-in for 30 seconds.
- Two phones used at the same moment print many short lines, because their actions interrupt each other's bursts.
- The Deck's address can change. The QR code doesn't follow it: stop `./deck-remote` and start it again. Reserving the address in the router avoids this.
- It can't wake a sleeping Deck.
- If the phone can't open the page, the Deck's firewall may be blocking it:
  `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`
- If the cursor stutters, turn off Wi-Fi power management in the Deck's Developer settings, and use 5 GHz.

## Ideas, none agreed

- Typing ñ and emoji, perhaps by pasting through the clipboard
