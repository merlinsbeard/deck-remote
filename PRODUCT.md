# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

The owner of a Steam Deck that is connected to a TV, controlling it from the couch or bed with a phone held in one hand and used with the right thumb. Their eyes are mostly on the TV, not on the phone.

The owner's own use decides what gets built. Others are welcome to download it, but nothing is added only for them.

## Product Purpose

Deck Remote turns the phone's browser into a touchpad, keyboard and media remote for the Deck, so nobody has to get up or keep a mouse and keyboard nearby. It works when the Deck does what the thumb meant, without looking down to check.

## Positioning

Nothing to install on the phone, and one file on the Deck. Scan the QR code and the phone is signed in. Ctrl+C stops everything, and nothing is saved on the Deck.

## Operating Context

- The Deck runs `./deck-remote` when it is wanted, not all the time. Each start has a new PIN, so each session begins by scanning.
- The phone and the Deck are on the same home Wi-Fi.
- Used for moving around the desktop, browsing in Firefox, typing, and controlling media and volume.
- Whether it is also used in Game Mode is not known.

## Capabilities and Constraints

Works today:

- Move, click, right click, drag, two-finger scroll in both directions, and pinch to zoom
- Scroll strips at the edges of the pad, one vertical and one horizontal, for one thumb
- Live typing with the phone's own keyboard, plus Tab, Backspace, Esc and arrow keys
- Previous, play/pause, next, volume and mute
- A panel, opened like the keyboard's, with a fixed set of buttons: copy, paste, close window, close tab, switch tabs, zoom in, zoom out, and "=" to reset the zoom to 100%
- Pointer speed, remembered on each phone

Constraints:

- The page is one HTML file inside the Go program. It loads nothing from the internet.
- Plain HTTP, by choice. Browsers give a page some features, such as the microphone, only over HTTPS.
- Typing covers English letters, numbers and symbols, on a US layout.
- "Behaviour to keep" in `HANDOVER.md` lists fixes for bugs that already happened. Design changes must not undo them.

Undecided: seeing the Deck's screen on the phone, voice commands, and an iOS app. They are ideas, not commitments.

## Brand Commitments

The name is Deck Remote. Text on the page is short, plain English that says what to do next, such as "That PIN didn't match. Check it on your Deck."

## Evidence on Hand

- The working page: `internal/phone/page.html`. The QR page: `qr.html`.
- `e2e/run.py` drives the real program in a phone-sized Chromium and saves screenshots.
- `HANDOVER.md` says what was checked on a real Deck and phone, and what was not.
- There are no testimonials, usage numbers or user research.

## Product Principles

1. **Eyes on the TV.** Anything used often works by feel, without looking at the phone.
2. **The right thumb reaches it.** One hand is the normal way to hold the phone.
3. **The pad comes first.** New controls must not make moving and clicking worse.
4. **Never a wrong press.** An action that closes or loses something must be hard to hit by accident.
5. **Lean.** Fixed buttons before settings, and nothing to install.

## Accessibility & Inclusion

No standard has been chosen. The page already has labels for screen readers, visible keyboard focus, buttons that work from a physical keyboard, and no transitions when the phone asks for reduced motion. Keep these.
