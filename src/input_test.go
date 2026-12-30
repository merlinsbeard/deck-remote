package main

import (
	"encoding/binary"
	"os"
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
