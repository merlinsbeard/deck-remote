package deck

import (
	"encoding/binary"
	"os"
	"slices"
	"testing"
	"time"
)

func capture(t *testing.T) (*input, func() []int32) {
	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	fd := int(w.Fd())
	return &input{mouse: &device{"m", fd}, keys: &device{"k", fd}}, func() (codes []int32) {
		_ = w.Close()
		buf := make([]byte, 24)
		for {
			if n, _ := r.Read(buf); n < 24 {
				return
			}
			kind, code := binary.LittleEndian.Uint16(buf[16:]), binary.LittleEndian.Uint16(buf[18:])
			value := int32(binary.LittleEndian.Uint32(buf[20:]))
			if kind == evRel && code == relX {
				codes = append(codes, value)
			} else if kind == evKey {
				codes = append(codes, 10000+value)
			}
		}
	}
}

func TestBurstsAreSpreadOut(t *testing.T) {
	in, read := capture(t)
	s := newSmoother(in)
	for burst := 0; burst < 6; burst++ {
		for i := 0; i < 5; i++ {
			s.move(40, 0)
		}
		time.Sleep(80 * time.Millisecond)
	}
	time.Sleep(150 * time.Millisecond)
	steps := read()
	var total int32
	jumps := 0
	for _, n := range steps {
		total += n
		if n > 90 {
			jumps++
		}
	}
	t.Logf("%d steps, biggest %d px (was 200 px at once)", len(steps), slices.Max(steps))
	if total != 1200 {
		t.Errorf("moved %d px, want 1200", total)
	}
	if jumps > 2 {
		t.Errorf("%d steps of more than 90 px in 6 bursts", jumps)
	}
}

func TestClickWaitsForMovement(t *testing.T) {
	in, read := capture(t)
	s := newSmoother(in)
	s.move(300, 0)
	s.button("l", true)
	var before int32
	for _, n := range read() {
		if n >= 10000 {
			break
		}
		before += n
	}
	if before != 300 {
		t.Errorf("moved %d px before the click, want 300", before)
	}
}

func TestCtrlIsReleased(t *testing.T) {
	r, w, _ := os.Pipe()
	fd := int(w.Fd())
	s := newSmoother(&input{mouse: &device{"m", fd}, keys: &device{"k", fd}})
	s.zoom(2)
	s.zoom(-1)
	s.button("l", true)
	s.zoom(1)
	time.Sleep(300 * time.Millisecond)
	_ = w.Close()
	var got []event
	buf := make([]byte, 24)
	for {
		if n, _ := r.Read(buf); n < 24 {
			break
		}
		e := event{binary.LittleEndian.Uint16(buf[16:]), binary.LittleEndian.Uint16(buf[18:]), int32(binary.LittleEndian.Uint32(buf[20:]))}
		if e.kind == evKey || e.code == relWheel {
			got = append(got, e)
		}
	}
	want := []event{{evKey, keyCtrl, 1}, {evRel, relWheel, 1}, {evRel, relWheel, 1}, {evRel, relWheel, -1},
		{evKey, keyCtrl, 0}, {evKey, 0x110, 1}, {evKey, keyCtrl, 1}, {evRel, relWheel, 1}, {evKey, keyCtrl, 0}}
	if !slices.Equal(got, want) {
		t.Errorf("got  %v\nwant %v", got, want)
	}
}
