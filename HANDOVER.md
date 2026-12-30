# Deck Remote handover

A phone-browser remote for a Steam Deck. One Go binary runs on the Deck, serves a touchpad page over Wi-Fi, and turns touches and typing into mouse, keyboard, media and volume input.

## Status

**First iteration finished on 30 December 2026.** Ben is using it on his Deck, typing from his phone included, and called it a good first iteration. There are no known open bugs.

The one open decision is encryption. Ben asked for it, then stopped that work to get a working version first, and hasn't said yet whether to go ahead. The code is written and tested, but it isn't in this version. See [Encryption](#encryption-optional-not-included).

## Features

| On the phone | On the Deck |
|---|---|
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

## Commands

Run the build and test commands from `src/`.

```
# build (Go 1.22 or later, standard library only)
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o deck-remote .

# on the Deck: install, or update an existing install (the PIN is kept)
./deck-remote install
./deck-remote info | new-pin | uninstall

# try it anywhere: prints events, doesn't need /dev/uinput
./deck-remote run --dry-run

# tests
go vet ./... && go test ./...
python3 e2e/run.py        # needs Playwright and a built ./deck-remote
```

After an update, close the page on the phone and open the address in a new tab. An open page reconnects by itself but keeps running the old JavaScript, and a refresh can bring back an old zoom.

Browsers rename repeat downloads to `deck-remote(1).tar.gz`, which led to an old version being installed again. To see which version the Deck is serving, look for something new in the page, for example `curl -s http://localhost:8765 | grep -c undoZoom`. It prints 0 on older versions.

Logs on the Deck: `journalctl --user -u deck-remote -f`

## Files

All in `src/`.

| File | What it does |
|---|---|
| `main.go` | Commands, PIN, systemd user service, install and uninstall |
| `server.go` | HTTP, a minimal WebSocket, sign-in, routing of phone messages |
| `smooth.go` | Spreads movement into 4 ms steps, and handles Ctrl for pinch zoom |
| `typing.go` | Turns text into key presses on a US layout |
| `input.go` | Virtual mouse and keyboard through `/dev/uinput` |
| `media.go` | Volume through `wpctl`, media through MPRIS using `busctl` |
| `page.html` | The whole phone page, embedded in the binary at build time |
| `e2e/` | Browser test with stand-ins for `wpctl` and `busctl` |
| `encryption.patch` | Optional HTTPS support, not applied |

Movement path: `page.html` → WebSocket → `server.handle` → `smoother` → `input` → `/dev/uinput`.
Media and volume go through a separate queue (`server.work`), so a slow command never holds up the cursor.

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

## Settings to tune

| Setting | Where | Now | Effect |
|---|---|---|---|
| `POINTER` | `page.html` | 1.6 | Standard cursor speed, until changed with the slider |
| `SCROLL` | `page.html` | 1 | Negative flips the direction |
| `ZOOM` | `page.html` | 0.14 | Lower zooms faster |
| `smoothing` | `smooth.go` | 14 ms | Higher is smoother but lags more |
| `volumeStep` | `media.go` | 5 | Percent per press |
| `port` | `main.go` | 8765 | Also change the firewall rule and `e2e/run.py` |

## Decisions, and why

- **Go binary.** Ben asked for it so there is nothing to install. It replaced a first draft in Python.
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
- Never log what is typed. Only `--dry-run` prints key events.
- Keep keys 1 to 31 registered on the virtual keyboard. Without all of them, Linux doesn't class it as a full keyboard.
- Choose scroll or pinch in `flush()`, after both fingers have reported. Choosing on each finger's event mistakes fast scrolls for pinches.

## Details the code relies on

The code has no comments, so the reasons live here.

**Input (`input.go`)**

- `device.fd` is -1 in a dry run.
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

**Commands (`main.go`)**

- The `net.Dial` in `printInfo` sends nothing. It only asks which network card would be used.
- `install` renames the new binary over the old one, because a running program can't be written to.

**Page (`page.html`)**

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

- `e2e/run.py` needs port 8765 free, so stop the installed service first if it runs on the same machine. It prints the folder with its screenshots at the end.
- In the browser test, VLC is paused and Firefox is playing. The `wpctl` stand-in keeps volume and mute in `$E2E_DIR/vol`.
- The keyboard test shrinks the visible height before the page height, because iPhones do it in that order.
- The stuck-zoom test has to allow zoom first, and waits 2.8 seconds for the page's own `undoZoom` checks to finish.
- `TestBurstsAreSpreadOut` plays a fast swipe, 40 px per 16 ms, with Wi-Fi holding back 5 messages at a time.
- Key codes in `typing_test.go` come from `linux/input-event-codes.h`.

## What has been checked

- **On Ben's Deck and phone:** the cursor, pinch and Esc version, and typing with the phone's keyboard after the fix that keeps it open. Opening the page in a new tab cleared the stuck zoom.
- **Not known:** which phone and browser he uses, whether he uses Desktop or Game Mode, and whether he has tried the speed slider, swipe typing, autocorrect or each media button.
- **In tests only:** event sizes and codes against the Linux headers, burst smoothing, Ctrl handling, key mapping, and the full page in a phone-sized Chromium.
- **Not checked:** the automatic zoom reset on a real phone, and Android's back button with the keyboard open. The keyboard button may need two taps after that.

## Encryption (optional, not included)

`encryption.patch` moves everything to HTTPS on the same port. Plain HTTP is only redirected. It applies cleanly to this version, and all 45 browser checks pass with it. It has never run on a real Deck or phone.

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

What it means for Ben:

- **iPhone:** he must install the certificate once. Safari refuses secure WebSockets on an untrusted certificate, even after accepting the warning. The sign-in page has the steps.
- **Android:** he can accept the browser's warning, or install the certificate to remove it.
- **Both:** the address changes to `https://`, and the PIN and pointer speed must be set again.

Test it on his actual phone before relying on it. If he has a domain, a real certificate for a name that points to the Deck's home address would avoid installing anything, but needs automatic renewal.

## Known limits

- It uses plain HTTP, so others on the same network could read the PIN and anything typed, including passwords. Use it only on trusted Wi-Fi. The encryption patch fixes this.
- Typing covers English letters, numbers and symbols, and expects a US keyboard layout on the Deck. Other characters, such as ñ and emoji, are skipped and the page says so.
- There are no Ctrl or Alt shortcuts.
- The Deck's address can change. Reserve it in the router, or run `info` again.
- It can't wake a sleeping Deck.
- If the phone can't open the page, the Deck's firewall may be blocking it:
  `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`
- If the cursor stutters, turn off Wi-Fi power management in the Deck's Developer settings, and use 5 GHz.

## Ideas, none agreed

- Encryption, by applying the patch above
- A QR code in the terminal, to skip typing the address and PIN
- Typing ñ and emoji, perhaps by pasting through the clipboard
