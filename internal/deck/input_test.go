package deck

import (
	"encoding/binary"
	"os"
	"os/exec"
	"slices"
	"testing"
)

func TestEventBytes(t *testing.T) {
	r, w, _ := os.Pipe()
	d := &device{"test", int(w.Fd())}
	d.emit(event{evRel, relX, -7}, event{evRel, relY, 3})
	buf := make([]byte, 200)
	n, _ := r.Read(buf)
	if n != 72 {
		t.Fatalf("got %d bytes, want three 24-byte input_events", n)
	}
	le := binary.LittleEndian
	if le.Uint16(buf[16:]) != evRel || int32(le.Uint32(buf[20:])) != -7 || le.Uint16(buf[42:]) != relY {
		t.Fatalf("bad layout % x", buf[:n])
	}
}

func TestClosedDevicePrintsNothing(t *testing.T) {
	if os.Getenv("CLOSED_DEVICE") != "" {
		_, w, _ := os.Pipe()
		for _, fd := range []int{-1, int(w.Fd())} {
			d := &device{"test", fd}
			d.close()
			d.emit(event{evKey, 30, 1})
		}
		os.Exit(0)
	}
	child := exec.Command(os.Args[0], "-test.run=^TestClosedDevicePrintsNothing$")
	child.Env = append(os.Environ(), "CLOSED_DEVICE=1")
	if out, err := child.CombinedOutput(); err != nil || len(out) > 0 {
		t.Errorf("printed %q, error %v", out, err)
	}
}

func TestOnlyKnownNamesAreButtons(t *testing.T) {
	for name, want := range map[string]bool{"l": true, "backspace": true, "x": false, "": false} {
		if got := IsButton(name); got != want {
			t.Errorf("IsButton(%q) is %v, want %v", name, got, want)
		}
	}
}

func TestEveryShortcutKeyIsRegistered(t *testing.T) {
	registered := keyCodes()
	for name, keys := range shortcuts {
		for _, code := range keys {
			if !slices.Contains(registered, code) {
				t.Errorf("%s needs key %d, which the keyboard doesn't register", name, code)
			}
		}
	}
}
