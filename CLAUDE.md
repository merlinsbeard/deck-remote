@HANDOVER.md

## Working in this repo

- The Go module is in `src/`. Run the build and test commands from there.
- For `e2e/run.py`, build for this machine first with `go build -o deck-remote .`. The Linux build in the handover is for the Deck and won't start on a Mac. The script needs a network connection and ports 8765 and 8766 free.
- `page.html` and `qr.html` are embedded at build time, so rebuild before running `e2e/run.py` after editing them.
- "Behaviour to keep" in the handover lists fixes for bugs that already happened. Check a change against it before editing `page.html`, `main.go`, `session.go`, `actions.go`, `smooth.go`, `server.go` or `typing.go`.
- Keep `src/encryption.patch` applying cleanly. After editing a file it touches, run `git apply --check --directory=src src/encryption.patch` from the repo root. Run from `src/`, git skips every file and still reports success.
- Code here has no comments. Put the reason for a non-obvious line under "Details the code relies on" in `HANDOVER.md`.
- Update `HANDOVER.md` in the same commit when a message, setting, decision or known limit changes, and `README.md` when install or use changes.
- This repo is public. Keep PINs, home addresses and device details out of it.
