# Deck Remote

Use your phone's browser as a touchpad, keyboard and media remote for a Steam Deck. There is no app to install on the phone, and the Deck runs a single program with nothing else to install.

## What it does

| On the phone | On the Deck |
|---|---|
| Scan the QR code | Sign in, with nothing to type |
| Drag | Move the cursor |
| Tap / two-finger tap | Left click / right click |
| Two-finger slide | Scroll |
| Slide on the strip right of the pad / under it | Scroll up and down / sideways, with one thumb |
| Pinch | Zoom (Ctrl + scroll) |
| Left, Right, Esc buttons | Held for as long as you press them, so Left + drag works |
| Keyboard button | Type live with the phone's own keyboard |
| Shortcuts button | Copy, paste, switch tabs and zoom. Hold Close tab or Close window for half a second |
| Media and volume buttons | Control the active player, volume and mute |

> [!WARNING]
> Deck Remote uses plain HTTP. Anyone on the same network could read the PIN and whatever you type, including passwords. Use it only on Wi-Fi you trust.

## Get it

On the Deck, in Desktop Mode, open a terminal and run:

```sh
curl -fL -o deck-remote https://github.com/merlinsbeard/deck-remote/releases/latest/download/deck-remote
chmod +x deck-remote
```

The same two commands get a newer version. If Deck Remote is running, stop it with Ctrl+C first. After an update, close the page on your phone before you scan the code or open the address again, or it keeps running the old version.

You can also build it yourself, with Go 1.22 or later. The first build downloads one small library, so it needs the internet.

```sh
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o deck-remote .
```

Then copy `deck-remote` to the Deck and run `chmod +x deck-remote` there.

## Use it

Run it as your normal user, without sudo:

```sh
./deck-remote
```

A QR code shows in the terminal, and in the Deck's browser at `http://localhost:8766`. Scan either one with your phone's camera, on the same Wi-Fi. The touchpad opens, already signed in. The QR code holds the PIN, so only show it to people who may control your Deck.

Without a camera, open the address shown next to the QR code and enter the PIN.

The terminal prints a line for each thing the phone does, such as `21:04:10  left click`. Typing shows only as a number of characters, never the text.

Press Ctrl+C to stop. The phone loses its connection, and nothing keeps running.

Each start makes a new PIN, so scan the new QR code every time. It saves nothing on the Deck.

## Troubleshooting

- **The phone can't open the page:** the Deck's firewall may be blocking it. Run `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`.
- **The address stopped working:** the Deck's IP address may have changed. Stop `./deck-remote` and start it again for a new QR code. Reserving the address in your router prevents this.
- **The cursor stutters:** turn off Wi-Fi power management in the Deck's Developer settings, and use 5 GHz.
- **It says the address is already in use:** another copy is running. Stop that one first.
- **Anything else:** errors show in the terminal.

Typing covers English letters, numbers and symbols, and expects a US keyboard layout on the Deck.

## Development

Run these from the top of the repo:

```sh
go vet ./... && go test ./...

pip install playwright && playwright install chromium
go build -o deck-remote . && python3 e2e/run.py
```

`./deck-remote --dry-run` prints mouse and keyboard events instead of sending them. Media and volume buttons still work for real.

The browser test drives the real binary in dry-run mode, so it needs a network connection and ports 8765 and 8766 free, but not a Steam Deck.

Each pull request is checked by GitHub Actions. Each merge that changes the program publishes a new release.

[HANDOVER.md](HANDOVER.md) covers the design, the message format, the settings to tune and how releases are made.

[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) has the licences of Go and of the QR code library.
