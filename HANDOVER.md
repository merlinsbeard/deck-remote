# Deck Remote handover

A phone-browser remote for a Steam Deck. One Go binary runs on the Deck, serves a touchpad page over Wi-Fi, and turns touches and typing into mouse, keyboard, media and volume input.

## Status

**First iteration finished on 30 December 2026.** Ben is using it on his Deck, typing from his phone included, and called it a good first iteration. There are no known open bugs in that version.

**Second iteration built on 31 December 2026.** `./deck-remote` now starts the remote and shows a QR code that signs the phone in, and Ctrl+C stops it. The terminal prints what the phone does. GitHub Actions checks each pull request and publishes releases. This iteration has only run with `--dry-run`, on a Mac and on GitHub's machines, never on a Deck or with a real phone.

The one open decision is encryption. Ben asked for it, then stopped that work to get a working version first, and hasn't said yet whether to go ahead. The code is written and tested, but it isn't in this version. See [Encryption](#encryption-optional-not-included).

## Features

| On the phone | On the Deck |
|---|---|
| Scan the QR code | Signs in, with nothing typed |
| Drag on the pad | Move the cursor, faster swipe goes further |
| Tap | Left click |
| Two-finger tap | Right click |
| Two-finger slide | Scroll |
| Pinch | Zoom, sent as Ctrl + scroll |
| Left, Right, Esc | Pressed for as long as you hold them, so Left + drag works |
| Keyboard button | Opens the phone's keyboard and types live, with Tab, Backspace and arrow keys on the page |
| Slider button | Pointer speed from 0.4 to 4, remembered on each phone |
| Previous, play/pause, next | Sent to the active media player |
| − and + | Volume in 5% steps, hold to repeat |
| Tap the percentage | Mute or unmute |

In a session, started with `./deck-remote`:

- The QR code is in the terminal and on a page that opens by itself in the Deck's browser. The address and PIN are next to it.
- The terminal prints one line per action, with the time. Moving, scrolling, zooming and typing print one line per burst.
- An installed service is stopped first.
- Ctrl+C releases every button and stops everything. The browser stays open.

`./deck-remote install` still sets up a service that always runs. It has no QR code and no action lines.

## Commands

Run the build and test commands from `src/`.

```
# build (Go 1.22 or later, one dependency that go build downloads)
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o deck-remote .

# on the Deck: start a session with a QR code, Ctrl+C stops it
./deck-remote

# on the Deck: install the service, or update an existing install (the PIN is kept)
./deck-remote install
./deck-remote info | new-pin | uninstall

# what the service runs
./deck-remote run

# try it anywhere: prints mouse and key events, doesn't need /dev/uinput
./deck-remote --dry-run
./deck-remote run --dry-run

# tests
go vet ./... && go test ./...
python3 e2e/run.py        # needs Playwright and a built ./deck-remote
golangci-lint run         # v2.16.0, the version the pipeline uses
```

`help`, or any command it doesn't know, prints the help. A dry run prints mouse and key events instead of sending them, but everything else is real: it runs `wpctl` and `busctl`, and a dry-run session stops an installed service.

After an update, close the page on the phone, then scan the QR code again or open the address in a new tab. An open page reconnects by itself but keeps running the old JavaScript, and a refresh can bring back an old zoom.

Browsers rename repeat downloads to `deck-remote(1).tar.gz`, which led to an old version being installed again. To see which version the Deck is serving, look for something new in the page, for example `curl -s http://localhost:8765 | grep -c undoZoom`. It prints 0 on older versions.

Logs of the service: `journalctl --user -u deck-remote -f`. A session prints to its terminal, and nothing is saved.

## Files

In `src/`:

| File | What it does |
|---|---|
| `main.go` | Commands, start and stop order, PIN, systemd user service, install and uninstall |
| `session.go` | What only a session does: stop the service, draw the QR code, serve the QR page, open the browser |
| `qr.html` | The QR page, embedded in the binary at build time |
| `actions.go` | Turns phone actions into log lines, and joins bursts |
| `server.go` | HTTP, a minimal WebSocket, sign-in, routing of phone messages |
| `smooth.go` | Spreads movement into 4 ms steps, and handles Ctrl for pinch zoom |
| `typing.go` | Turns text into key presses on a US layout |
| `input.go` | Virtual mouse and keyboard through `/dev/uinput` |
| `media.go` | Volume through `wpctl`, media through MPRIS using `busctl` |
| `page.html` | The whole phone page, embedded in the binary at build time |
| `e2e/` | Browser test with stand-ins for `wpctl`, `busctl`, `systemctl` and `xdg-open` |
| `encryption.patch` | Optional HTTPS support, not applied |

In the root folder:

| File | What it does |
|---|---|
| `.github/workflows/ci.yml` | Lint, then tests |
| `.github/workflows/release.yml` | Builds and publishes a release |
| `.golangci.yml` | Linter settings: the standard checks plus `gofmt` |
| `THIRD_PARTY_LICENSES.txt` | The licences of Go and `rsc.io/qr`. Both ask for it to go with the program |

Movement path: `page.html` → WebSocket → `server.handle` → `smoother` → `input` → `/dev/uinput`.
Media and volume go through a separate queue (`server.work`), so a slow command never holds up the cursor.
Session log path: `server.handle`, and the typing branch of `server.websocket`, → `actionLog` → terminal.

Installed on the Deck, all in the home folder:

- `~/.local/share/deck-remote/deck-remote`
- `~/.config/deck-remote/pin`
- `~/.config/systemd/user/deck-remote.service`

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

| Deck sends | Meaning |
|---|---|
| `ok`, `badpin`, `locked` | Sign-in result |
| `v 40 0` | Volume percent, then 1 if muted |

The QR code holds `http://<address>:8765/#<PIN>`. The page reads the PIN from the part after `#`, removes it from the address bar and signs in with the normal `a` message.

What a session prints:

| Phone sends | Line |
|---|---|
| `c l`, `c r` | `left click`, `right click` |
| `b l 1`, `b r 1`, `b esc 1`, `b up 1` and the other arrows | `left button`, `right button`, `Esc`, `arrow up`. Nothing on release |
| `t text`, `b tab 1`, `b backspace 1` | `typed 5 characters`, one line per burst |
| `m`, `s`, `z` | `moved the cursor`, `scrolled`, `zoomed`, one line per burst |
| `k playpause`, `k next`, `k prev` | `play/pause`, `next`, `previous` |
| `v up`, `v down`, `v mute` | `volume up`, `volume down`, `mute` |

## Settings to tune

| Setting | Where | Now | Effect |
|---|---|---|---|
| `POINTER` | `page.html` | 1.6 | Standard cursor speed, until changed with the slider |
| `SCROLL` | `page.html` | 1 | Negative flips the direction |
| `ZOOM` | `page.html` | 0.14 | Lower zooms faster |
| `smoothing` | `smooth.go` | 14 ms | Higher is smoother but lags more |
| `volumeStep` | `media.go` | 5 | Percent per press |
| `port` | `main.go` | 8765 | Also change the firewall rule, `README.md`, `session_test.go`, `e2e/run.py` and `e2e/bin/systemctl` |
| `qrPort` | `session.go` | 8766 | Also change `README.md`, `session_test.go` and `e2e/run.py` |
| `burstPause` | `actions.go` | 1 s | A pause this long ends a burst in the session's log |

## Decisions, and why

- **Go binary.** Ben asked for it so there is nothing to install. It replaced a first draft in Python.
- **One command starts it, Ctrl+C stops it.** Ben wants the remote only when he needs it. The service stays as an option. The remote and the QR page are one process, so one Ctrl+C stops both.
- **A session stops the service and doesn't start it again.** Both need port 8765. The service comes back at the next reboot, if it is enabled.
- **The QR code carries the PIN.** Scanning is enough to sign in. The PIN is after `#`, a part of the address that browsers never send over the network. Opening the address by hand still asks for the PIN.
- **The QR page has its own port, for this Deck only.** Anyone who can load it gets the PIN, and port 8765 is open to the whole network.
- **One dependency, `rsc.io/qr`.** It has no dependencies of its own and is built into the binary. Writing an encoder by hand would take a few hundred lines. Drawing the code with JavaScript would need a second encoder, because the terminal needs one in Go.
- **Typing is logged as a number of characters.** The log is made from the phone's messages, not in `input.go`. That file sees 4 ms movement steps and key codes, so its log would be noisy and would show the typed text.
- **A pause ends a burst.** A new "finger lifted" message would do it too, but a 1 second pause needs no change to the messages.
- **The service prints no action lines.** They would fill the system log.
- **SteamOS stays read-only.** Everything is in the home folder, and system updates can wipe changes to the system partition.
- **No root.** SteamOS's Steam Input rules let the logged-in user open `/dev/uinput`. `install` refuses to run with sudo, because the service belongs to the user.
- **Hand-written WebSocket.** The build workspace couldn't reach Go's module proxy. It covers only small unfragmented messages. Swapping in `github.com/coder/websocket` is fine if more is needed.
- **Media through MPRIS, not media keys.** Game Mode may have nothing listening for media keys. Key presses are the fallback for media and for volume.
- **Movement is smoothed on the Deck.** Fast swipes used to jump. Wi-Fi delivered movement in bursts, and the speed boost was based on the size of one touch event. The boost now uses average finger speed.
- **Typing copies changes in a real text field.** Phone browsers only open their keyboard for a text field, and phone keyboards rarely send usable key events. So there is an invisible field, and the page compares the field before and after each change, then sends backspaces and new letters. Swipe typing and suggestions work this way.
- **Pinch is Ctrl + scroll.** It zooms in steps, and in browsers it changes the page zoom level. Smooth macOS-style zoom would need an emulated multi-touch touchpad. That is a bigger job, and Game Mode may not support it.

## Behaviour to keep

- Finish pending movement before any press, so clicks land where the finger stopped (`smoother.button`).
- Release Ctrl before any press or normal scroll, and 200 ms after the last zoom step. Otherwise a click becomes Ctrl+click.
- Release held buttons when a phone disconnects.
- Keep the `Origin` check in `server.websocket`. It stops other websites on the phone from connecting.
- Keep the lockout: five wrong PINs block sign-in for 30 seconds.
- Hold the `smoother` lock for each whole keystroke, so Shift can't overlap with a click (`typeText`).
- Keep the text field invisible but full size and in view, with large text. Safari zooms or scrolls to small or hidden fields. Page zoom is turned off for the same reason.
- Never close the keyboard based on page height. Phones change it in steps while the keyboard slides up, and an earlier version closed the keyboard as soon as it opened.
- Keep `undoZoom`. With zoom turned off, a browser that restores an old zoom after a refresh leaves the person stuck zoomed in. This happened on Ben's phone. It couldn't be reproduced in Chromium, where the reset has no effect either, so it is unconfirmed. The tested part is the fallback: while the page is zoomed in, pinching zooms the page back out instead of zooming on the Deck.
- Keep the invisible mark at the start of the text field. Without it, Backspace does nothing when the field is empty.
- Clear the text field after any click or key button. The Deck's cursor may have moved, and a late autocorrect would delete the wrong text.
- Never log what is typed. A session's log only counts the characters. Only `--dry-run` prints key events.
- Keep the start order in `run`: signals, address, port 8766, input devices, stop the service, port 8765, then the QR code, the address and PIN, and the browser. A failure before the service is stopped leaves it running, and a second session fails on port 8766 without touching anything.
- Keep the stop order: release every button, print the open burst, return.
- Keep the QR page on `127.0.0.1`, and keep its `Host` check. Without the check, a website open on the Deck could point its own name at 127.0.0.1 and read the PIN.
- Keep `Cache-Control: no-store` and `X-Frame-Options: DENY` on the QR page, so the PIN isn't stored and other websites can't show the page inside theirs.
- Remove the PIN from the phone's address bar as soon as the page has read it (`pinFromAddress`).
- When a PIN is refused, erase the stored one only if it is the refused one. Another website can open the page with a wrong PIN after the `#`, and that must not wipe a good stored PIN.
- The action log may drop lines, but must never hold up the phone. Ctrl+S pauses a terminal, and anything that prints to it then waits. When the log waited too, a held button was never released.
- Refuse root when there is no command too. Otherwise root could end up owning the PIN file.
- Without Wi-Fi, only a session fails. The service, `install`, `info` and `new-pin` must keep working, so `printInfo` doesn't treat it as an error.
- Keep keys 1 to 31 registered on the virtual keyboard. Without all of them, Linux doesn't class it as a full keyboard.
- Choose scroll or pinch in `flush()`, after both fingers have reported. Choosing on each finger's event mistakes fast scrolls for pinches.

## Details the code relies on

The code has no comments, so the reasons live here.

**Input (`input.go`)**

- `device.fd` is -1 in a dry run, and `closedFD` (-2) after `close`. Then `emit` does nothing. Text can still be on its way when the program stops, and treating a closed device as a dry run would print its key codes, for the service into the system log.
- Button codes from 0x110 are mouse buttons. Lower codes go to the keyboard device.
- The setup struct is the kernel's `uinput_setup`, 92 bytes. Bus type 6 means "virtual".
- Each event starts with 16 empty bytes. The kernel fills in the time.
- `input.scroll` takes 1/120ths of a wheel notch, and also sends whole notches for older apps.

**Movement and zoom (`smooth.go`)**

- `smoother.pending` holds move x, move y, scroll x, scroll y.
- `smoother.ctrlTimer` is set only while Ctrl is held for a pinch. Each zoom step replaces the timer, so an old timer checks that it is still the current one before it releases Ctrl.
- `ctrlSettle` is there because the mouse and keyboard are separate devices. The desktop needs a moment to see Ctrl change before the next wheel turn or click.

**Typing (`typing.go`)**

- `keyTime` is 4 ms because apps can miss keys that are faster.

**Connection and queues (`server.go`)**

- The Deck pings every 4 seconds. After 12 seconds of silence it closes the connection, because the phone slept or left Wi-Fi.
- When a queue is full, new messages are dropped: 200 waiting typing messages (about 20,000 characters), or 20 waiting media and volume presses.

**Media (`media.go`)**

- `pickPlayer` prefers a player that is playing, then the one last controlled.
- `volumeState` returns an empty string when the volume is unknown.

**Session (`main.go`, `session.go`)**

- `signal.Notify` comes first in the start order, so an early Ctrl+C still releases everything.
- `serveQRPage` opens port 8766 and returns the QR code, which the terminal shows too. `qrPort` is a variable so that a test can use any free port.
- `s.actions` is set before the server starts. Setting it later would be a race with the first phone.
- `run` creates the input devices before it opens port 8765, for the service too, because both share one start order.
- `stopService` checks that the service's file exists, not whether the service is active. A service that is waiting to restart says it isn't active, and then takes the port back.
- If another program holds port 8765, the session fails after it has stopped the service. The service stays stopped.
- `terminalQR` sets black and white itself (256-colour 16 and 231). Otherwise a light terminal theme shows the code inverted, and some phones can't read that. One character holds two squares, one above the other.
- The picture on the QR page is a `data:` address inside the page. It is passed as `template.URL`, because Go's templates block `data:` addresses otherwise.
- `openBrowser` uses `Setsid`. Otherwise Ctrl+C in the terminal would also reach the browser and close it. If there is no `xdg-open`, it prints the page's address.

**Action log (`actions.go`)**

- Its functions do nothing on a nil `*actionLog`, which is what the service has.
- `print` puts each line in the channel `actionLog.lines`, and one goroutine writes them to the terminal, in order. The channel holds 100 lines. When it is full, new lines are dropped.
- An empty line in the channel is not printed. It makes the goroutine report on `flushed` that everything before it is written. `flush` waits 200 ms for that at most, so a paused terminal can't stop the program from ending.
- There is one open burst and one timer. Another action, or a burst of another kind, prints the open burst first, so lines stay in order.
- Each `add` replaces `actionLog.timer`. A late old timer checks that it is still the current one before it ends the burst. No test covers this.
- The time on a burst's line is when the burst ended.
- Actions are logged in `server.handle`, not in `enqueue`, because the refresh every 4 seconds goes through `enqueue` too.
- Media and volume presses are logged even when the full queue drops them. Dropped typing isn't logged.
- Messages the page never sends, such as `c esc`, are accepted but print nothing.

**Commands (`main.go`)**

- The `net.Dial` in `remoteURL` sends nothing. It only asks which network card would be used. `probeAddress` is a variable so that a test can act as if there is no Wi-Fi.
- `install` renames the new binary over the old one, because a running program can't be written to.
- `new-pin` restarts the service, but doesn't change a session that is already running. The new PIN counts from the next start, and `new-pin` says so.
- `_ =` marks an error that is ignored on purpose. The linter's `errcheck` stays on, so a new ignored error is still found. Three of them can hide a real failure: `new-pin` when the restart fails, `uninstall` when stopping the service fails, and a failed write to `/dev/uinput`.

**Page (`page.html`)**

- `pinFromAddress` accepts exactly six digits, which win over a stored PIN. It also runs on `hashchange`. Without that, scanning into a tab that already shows the page would do nothing and leave the PIN in the address bar.
- `pinFromAddress` lets go of the old connection before it closes it. Otherwise a late `badpin` for the old PIN would erase the scanned one.
- Pointer speed-up uses finger speed averaged over about 40 ms, so one late or oversized touch event can't make the cursor leap.
- Travel under 5 px is ignored as the wobble of a tap.
- A two-finger touch is decided once as a scroll or a pinch, and stays that way until the fingers lift.
- `noTap` keeps focus in the text field and stops double-tap zoom. The `mousedown` handler also stops the pad and buttons from closing the phone's keyboard.
- Losing focus closes the typing panel only if it lasts 250 ms.
- `readField` does nothing while offline. It catches up on the next letter.
- `fit` stops while the page is zoomed in, because the sizes mean something else then.
- `undoZoom` changes the viewport tag to make the browser reapply it, and puts it back after 150 ms. Any sooner and the change is never applied.
- The `click` handler in `pressable` is for people using a physical keyboard.

**Tests**

- `e2e/run.py` needs a network connection, and ports 8765 and 8766 free, so stop an installed service or a session on the same machine first. It sets its own `HOME`, and stops if the stand-ins for `systemctl` and `xdg-open` aren't the ones used. It prints the folder with its screenshots at the end.
- In the browser test, VLC is paused and Firefox is playing. The `wpctl` stand-in keeps volume and mute in `$E2E_DIR/vol`.
- The `systemctl` stand-in really stops a running `deck-remote run --dry-run`, with the same signal systemd sends. That shows a session can take over port 8765, and that the service exits with 0.
- `TestClosedDevicePrintsNothing` runs itself as a second process, to see everything that is printed.
- `TestPausedTerminalBlocksNothing` uses a terminal that never finishes a write, and more actions than the log can hold.
- `TestWithoutWiFiOnlyASessionFails` and `TestQRCodeHoldsAddressAndPIN` change `probeAddress`, so they need no network.
- The keyboard test shrinks the visible height before the page height, because iPhones do it in that order.
- The stuck-zoom test has to allow zoom first, and waits 2.8 seconds for the page's own `undoZoom` checks to finish.
- `TestBurstsAreSpreadOut` plays a fast swipe, 40 px per 16 ms, with Wi-Fi holding back 5 messages at a time.
- Key codes in `typing_test.go` come from `linux/input-event-codes.h`.

## Pipelines and releases

- `ci.yml` runs on each pull request. `lint` runs first, then `test`: the Go tests, whether the encryption patch still applies, and the browser test. `test` doesn't run when `lint` fails.
- `release.yml` runs when a merge to `main` changes `src/`. It runs `ci.yml` again, because `main` can differ from what the pull request tested. Then it builds the program and publishes it with `THIRD_PARTY_LICENSES.txt`.
- **To make a release, merge a change in `src/`.** The pipeline takes the newest `v*` tag and adds 1 to its last number. The first release is `v0.0.1`. To move to `v0.1`, tag `v0.1.0` by hand, and the next merge makes `v0.1.1`. Changing only the docs makes no release.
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
- **On a Mac with `--dry-run` only:** everything in the second iteration. That covers sessions, both QR codes, signing in by scanning, the action log and Ctrl+C, in Chromium and with stand-ins for `systemctl` and `xdg-open`. OpenCV read the QR codes. No phone has.
- **In tests only:** event sizes and codes against the Linux headers, burst smoothing, Ctrl handling, key mapping, and the full page in a phone-sized Chromium.
- **Not checked:** the downloaded program on a Deck, stopping a real service, whether the QR page opens in Game Mode, the release pipeline on GitHub, a real terminal paused with Ctrl+S (a test with a stand-in terminal shows that the log doesn't hold up the phone, but a dry run still waits, because it prints its events), the automatic zoom reset on a real phone, and Android's back button with the keyboard open. The keyboard button may need two taps after that.

## Encryption (optional, not included)

`encryption.patch` moves the remote to HTTPS on the same port. Plain HTTP is only redirected. It applies cleanly to this version, and all 71 browser checks pass with it. It has never run on a real Deck or phone.

```
# from the repo root: inside src/, git skips every file without an error
git apply --directory=src src/encryption.patch
cd src
go vet ./... && go test ./...
# then build as above, and run python3 e2e/run.py
```

How it works:

- For each home network, the Deck makes a root certificate and a server certificate that covers every address on that network. A changed IP address still works.
- The root's key is never saved. Installing the root on a phone therefore can't be used to impersonate other websites.
- Certificates last 800 days, because Apple refuses more than 825. After that, the phone needs the new one installed.
- Certificates start a day in the past, because the phone's clock may be behind.
- `certStore.forIP` returns the server certificate. `Certificate[1]` in it is the root that phones install.
- New certificates are written to a temporary folder and renamed, so nobody loads half of one.
- One port serves both. `sniffConn` reads the first byte: a TLS connection starts with 0x16, which no HTTP request does.
- `NextProtos` is `http/1.1` because WebSockets need it.
- The QR code and the printed address start with `https://`.
- The QR page stays plain HTTP on `127.0.0.1:8766`, because it never leaves the Deck.
- `wifiIP` is split out of `remoteURL`, because `printInfo` also needs the bare address to find the certificate.

What happens when a phone scans the QR code:

- **With the certificate installed:** it signs in, with nothing typed. This was checked in Chromium set to accept any certificate, not with the certificate installed on a phone.
- **Without it, on Android:** the browser shows its warning first. After accepting it, the phone signs in with nothing typed. This was checked with the real warning in Chromium on a Mac, not on a phone.
- **Without it, on an iPhone:** after the warning, the page opens but can't connect. It then shows the steps to install the certificate, instead of a touchpad that does nothing. After that, scan the code again. This was checked in Chromium with a blocked connection, not in Safari.
- The steps only show by themselves on a phone with no stored PIN. A stored PIN means it has connected before, so the Deck is probably just asleep.
- **With a plain `http://` address that ends in `#<PIN>`:** the browser keeps that part to itself, follows the redirect and adds it to the `https://` address, so signing in still works. This was checked in Chromium only. Plain HTTP can be tampered with on the way, so the QR code never uses it.

What it means for Ben:

- **iPhone:** he must install the certificate once. Safari refuses secure WebSockets on an untrusted certificate, even after accepting the warning. The sign-in page has the steps.
- **Android:** he can accept the browser's warning, or install the certificate to remove it.
- **Both:** the address changes to `https://`, so the phone has to sign in once more, by scanning or with the PIN, and the pointer speed must be set again.

Test it on his actual phone before relying on it. If he has a domain, a real certificate for a name that points to the Deck's home address would avoid installing anything, but needs automatic renewal.

## Known limits

- It uses plain HTTP, so others on the same network could read the PIN and anything typed, including passwords. Use it only on trusted Wi-Fi. The encryption patch fixes this.
- Typing covers English letters, numbers and symbols, and expects a US keyboard layout on the Deck. Other characters, such as ñ and emoji, are skipped and the page says so.
- There are no Ctrl or Alt shortcuts.
- The QR code holds the PIN. Anyone who can see the Deck's screen, or a photo of it, can sign in until `new-pin`.
- The phone's browsing history can keep the scanned address, with the PIN in it. This was seen in Chromium and not checked in Safari. `new-pin` makes that PIN useless.
- Another website that knows the Deck's address can open the phone page with wrong PINs after the `#`, and block sign-in for 30 seconds. It can't read the PIN or erase the stored one.
- Stop the session before you run `install`. Otherwise the service can't open port 8765, and creates and removes its input devices every 3 seconds until the session stops.
- Two phones used at the same moment print many short lines, because their actions interrupt each other's bursts.
- The Deck's address can change. A session doesn't follow it: stop it and start it again. For the service, run `info` again. Reserving the address in the router avoids both.
- It can't wake a sleeping Deck.
- If the phone can't open the page, the Deck's firewall may be blocking it:
  `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`
- If the cursor stutters, turn off Wi-Fi power management in the Deck's Developer settings, and use 5 GHz.

## Ideas, none agreed

- Encryption, by applying the patch above
- Typing ñ and emoji, perhaps by pasting through the clipboard
