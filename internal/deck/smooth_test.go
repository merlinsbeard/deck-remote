package deck

import (
	"encoding/binary"
	"errors"
	"io"
	"os"
	"slices"
	"sync"
	"syscall"
	"testing"
	"time"
)

func nextEvent(r io.Reader) (event, error) {
	buf := make([]byte, 24)
	_, err := io.ReadFull(r, buf)
	return event{binary.LittleEndian.Uint16(buf[16:]), binary.LittleEndian.Uint16(buf[18:]), int32(binary.LittleEndian.Uint32(buf[20:]))}, err
}

func keysMovesAndNotches(r io.Reader) (got []event) {
	for {
		e, err := nextEvent(r)
		if err != nil {
			return
		}
		if e.kind == evKey || e.kind == evRel && (e.code == relX || e.code == relWheel) {
			got = append(got, e)
		}
	}
}

func piped(t *testing.T) (s *smoother, r, w *os.File) {
	t.Helper()
	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	fd := int(w.Fd())
	return newSmoother(&input{mouse: &device{"m", fd}, keys: &device{"k", fd}}), r, w
}

func record(t *testing.T) (*smoother, func() []event) {
	t.Helper()
	s, r, w := piped(t)
	events := make(chan []event, 1)
	go func() { events <- keysMovesAndNotches(r) }()
	return s, func() []event {
		_ = w.Close()
		return <-events
	}
}

func TestBurstsAreSpreadOut(t *testing.T) {
	s, read := record(t)
	for burst := 0; burst < 6; burst++ {
		for i := 0; i < 5; i++ {
			s.move(40, 0)
		}
		time.Sleep(80 * time.Millisecond)
	}
	time.Sleep(150 * time.Millisecond)
	steps := read()
	var total, biggest int32
	jumps := 0
	for _, e := range steps {
		if e.kind != evRel || e.code != relX {
			t.Fatalf("got %v, want only movement", e)
		}
		total += e.value
		biggest = max(biggest, e.value)
		if e.value > 90 {
			jumps++
		}
	}
	if total != 1200 {
		t.Fatalf("moved %d px, want 1200", total)
	}
	t.Logf("%d steps, biggest %d px (was 200 px at once)", len(steps), biggest)
	if jumps > 2 {
		t.Errorf("%d steps of more than 90 px in 6 bursts", jumps)
	}
}

func TestClickAndShortcutWaitForMovement(t *testing.T) {
	for name, press := range map[string]func(*smoother){
		"click":    func(s *smoother) { s.button("l", true) },
		"shortcut": func(s *smoother) { s.shortcut("copy") },
	} {
		s, read := record(t)
		s.move(300, 0)
		press(s)
		var before int32
		for _, e := range read() {
			if e.kind == evKey {
				break
			}
			before += e.value
		}
		if before != 300 {
			t.Errorf("moved %d px before the %s, want 300", before, name)
		}
	}
}

func TestCtrlIsReleased(t *testing.T) {
	s, read := record(t)
	s.zoom(2)
	s.zoom(-1)
	s.button("l", true)
	s.zoom(1)
	time.Sleep(300 * time.Millisecond)
	got := read()
	want := []event{{evKey, keyCtrl, 1}, {evRel, relWheel, 1}, {evRel, relWheel, 1}, {evRel, relWheel, -1},
		{evKey, keyCtrl, 0}, {evKey, 0x110, 1}, {evKey, keyCtrl, 1}, {evRel, relWheel, 1}, {evKey, keyCtrl, 0}}
	if !slices.Equal(got, want) {
		t.Errorf("got  %v\nwant %v", got, want)
	}
}

func TestShortcutIsReleasedBeforeAClick(t *testing.T) {
	s, read := record(t)
	s.zoom(1)
	s.shortcut("copy")
	s.button("l", true)
	want := []event{{evKey, keyCtrl, 1}, {evRel, relWheel, 1}, {evKey, keyCtrl, 0},
		{evKey, keyCtrl, 1}, {evKey, 110, 1}, {evKey, 110, 0}, {evKey, keyCtrl, 0}, {evKey, 0x110, 1}}
	if got := read(); !slices.Equal(got, want) {
		t.Errorf("got  %v\nwant %v", got, want)
	}

	s, read = record(t)
	for range 50 {
		var both sync.WaitGroup
		both.Add(2)
		go func() { defer both.Done(); s.shortcut("closewindow") }()
		go func() { defer both.Done(); s.button("l", true) }()
		both.Wait()
	}
	held, clicks := false, 0
	for _, e := range read() {
		switch e.code {
		case keyAlt:
			held = e.value == 1
		case 0x110:
			clicks++
			if held {
				t.Errorf("click %d landed while Alt was held", clicks)
			}
		}
	}
	if held || clicks != 50 {
		t.Errorf("Alt still held: %v, clicks: %d, want false and 50", held, clicks)
	}
}

func TestShortcutHoldsItsKeysAndThenTheLock(t *testing.T) {
	s, r, w := piped(t)
	defer func() { _ = w.Close() }()
	until := func(want event) time.Time {
		for {
			e, err := nextEvent(r)
			if err != nil {
				t.Fatal(err)
			}
			if e == want {
				return time.Now()
			}
		}
	}
	var held, locked time.Duration
	for range 5 {
		go s.shortcut("closewindow")
		pressed := until(event{evKey, 62, 1})
		held = max(held, until(event{evKey, 62, 0}).Sub(pressed))
		released := until(event{evKey, keyAlt, 0})
		s.button("l", true)
		locked = max(locked, time.Since(released))
	}
	if held < keyTime/2 {
		t.Errorf("F4 was down for %v, want about %v", held, keyTime)
	}
	if locked < ctrlSettle/2 {
		t.Errorf("a click got in %v after Alt was up, want about %v", locked, ctrlSettle)
	}
}

func TestCloseWaitsForAShortcut(t *testing.T) {
	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	mouse, errMouse := syscall.Dup(int(w.Fd()))
	keys, errKeys := syscall.Dup(int(w.Fd()))
	if err := errors.Join(errMouse, errKeys, w.Close()); err != nil {
		t.Fatal(err)
	}
	in := &input{mouse: &device{"m", mouse}, keys: &device{"k", keys}}
	d := &Deck{smooth: newSmoother(in)}
	go d.Shortcut("paste")
	if _, err := io.ReadFull(r, make([]byte, 24)); err != nil {
		t.Fatal(err)
	}
	d.Close()
	want := []event{{evKey, 47, 1}, {evKey, 47, 0}, {evKey, keyCtrl, 0}}
	if got := keysMovesAndNotches(r); !slices.Equal(got, want) {
		t.Errorf("after Ctrl went down got %v, want %v", got, want)
	}
}
