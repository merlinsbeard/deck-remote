# Deck Remote

Use your phone's browser as a touchpad, keyboard and media remote for a Steam Deck. There is no app to install on the phone, and the Deck runs a single Go binary with no dependencies.

## What it does

| On the phone | On the Deck |
|---|---|
| Drag | Move the cursor |
| Tap / two-finger tap | Left click / right click |
| Two-finger slide | Scroll |
| Pinch | Zoom (Ctrl + scroll) |
| Left, Right, Esc buttons | Held for as long as you press them, so Left + drag works |
| Keyboard button | Type live with the phone's own keyboard |
| Media and volume buttons | Control the active player, volume and mute |

> [!WARNING]
> Deck Remote uses plain HTTP. Anyone on the same network could read the PIN and whatever you type, including passwords. Use it only on Wi-Fi you trust.

## Build

You need Go 1.22 or later.

```sh
cd src
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o deck-remote .
```

## Install

Copy `deck-remote` to the Deck, then run this in Desktop Mode's terminal as your normal user, without sudo:

```sh
chmod +x deck-remote
./deck-remote install
```

It prints an address and a six-digit PIN. Open the address on your phone, on the same Wi-Fi, and enter the PIN. Deck Remote starts by itself after a reboot. Everything is installed in your home folder, so SteamOS stays read-only.

| Command | What it does |
|---|---|
| `./deck-remote install` | Install, or update an existing install and keep the PIN |
| `./deck-remote info` | Show the address and PIN again |
| `./deck-remote new-pin` | Make a new PIN |
| `./deck-remote uninstall` | Remove everything |
| `./deck-remote run --dry-run` | Run in the terminal and only print input events |

After an update, close the page on your phone and open the address in a new tab.

## Troubleshooting

- **The phone can't open the page:** the Deck's firewall may be blocking it. Run `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`.
- **The address stopped working:** the Deck's IP address may have changed. Run `./deck-remote info`, or reserve the address in your router.
- **The cursor stutters:** turn off Wi-Fi power management in the Deck's Developer settings, and use 5 GHz.
- **Anything else:** read the logs with `journalctl --user -u deck-remote -f`.

Typing covers English letters, numbers and symbols, and expects a US keyboard layout on the Deck.

## Development

Run these from `src/`:

```sh
go vet ./... && go test ./...

pip install playwright && playwright install chromium
go build -o deck-remote . && python3 e2e/run.py
```

The browser test drives the real binary in dry-run mode, so it needs port 8765 free but not a Steam Deck.

[HANDOVER.md](HANDOVER.md) covers the design, the message format, the settings to tune and the optional HTTPS patch.
