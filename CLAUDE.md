@HANDOVER.md

## Working in this repo

- Run the build and test commands from the top of the repo.
- For `e2e/run.py`, build for this machine first with `go build -o deck-remote .`. The Linux build in the handover is for the Deck and won't start on a Mac. The script needs a network connection and ports 8765 and 8766 free.
- `internal/phone/page.html` and `qr.html` are embedded at build time, so rebuild before running `e2e/run.py` after editing them.
- "Behaviour to keep" in the handover lists fixes for bugs that already happened. Check a change against it before editing `main.go`, `qr.go`, `page.html`, `server.go` or `actions.go` in `internal/phone/`, or `smooth.go` or `typing.go` in `internal/deck/`.
- Code here has no comments. Put the reason for a non-obvious line under "Details the code relies on" in `HANDOVER.md`.
- Update `HANDOVER.md` in the same commit when a message, setting, decision or known limit changes, and `README.md` when getting or using the program changes.
- This repo is public. Keep PINs, home addresses and device details out of it.
