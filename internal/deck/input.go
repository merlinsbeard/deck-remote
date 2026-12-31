package deck

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"sync"
	"syscall"
	"unsafe"
)

const (
	evSyn, evKey, evRel = 0, 1, 2

	relX, relY, relHWheel, relWheel = 0, 1, 6, 8
	relWheelHi, relHWheelHi         = 11, 12

	uiDevCreate  = 0x5501
	uiDevDestroy = 0x5502
	uiDevSetup   = 0x405C5503
	uiSetEvBit   = 0x40045564
	uiSetKeyBit  = 0x40045565
	uiSetRelBit  = 0x40045566
)

var (
	buttons = map[string]uint16{"l": 0x110, "r": 0x111, "esc": 1, "tab": 15, "backspace": 14,
		"up": 103, "left": 105, "right": 106, "down": 108}
	mediaKeys  = map[string]uint16{"playpause": 164, "next": 163, "prev": 165}
	volumeKeys = map[string]uint16{"up": 115, "down": 114, "mute": 113}
	shortcuts  = map[string][2]uint16{"copy": {keyCtrl, 110}, "paste": {keyCtrl, 47},
		"prevtab": {keyCtrl, 104}, "nexttab": {keyCtrl, 109},
		"zoomin": {keyCtrl, 13}, "zoomout": {keyCtrl, 12}, "zoomreset": {keyCtrl, 11},
		"closetab": {keyCtrl, 17}, "closewindow": {keyAlt, 62}}
)

const (
	keyCtrl  = 29
	keyAlt   = 56
	closedFD = -2
)

type event struct {
	kind, code uint16
	value      int32
}

type device struct {
	name string
	fd   int
}

func ioctl(fd int, request, arg uintptr) error {
	if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), request, arg); errno != 0 {
		return errno
	}
	return nil
}

func newDevice(name string, product uint16, keys, rels []uint16, dryRun bool) (*device, error) {
	if dryRun {
		return &device{name, -1}, nil
	}
	fd, err := syscall.Open("/dev/uinput", syscall.O_WRONLY|syscall.O_NONBLOCK|syscall.O_CLOEXEC, 0)
	if err != nil {
		return nil, fmt.Errorf("can't open /dev/uinput: %w", err)
	}
	fail := func(err error) (*device, error) {
		_ = syscall.Close(fd)
		return nil, fmt.Errorf("can't create %s: %w", name, err)
	}
	type bit struct{ request, value uintptr }
	bits := []bit{{uiSetEvBit, evKey}}
	for _, k := range keys {
		bits = append(bits, bit{uiSetKeyBit, uintptr(k)})
	}
	if len(rels) > 0 {
		bits = append(bits, bit{uiSetEvBit, evRel})
	}
	for _, r := range rels {
		bits = append(bits, bit{uiSetRelBit, uintptr(r)})
	}
	for _, b := range bits {
		if err := ioctl(fd, b.request, b.value); err != nil {
			return fail(err)
		}
	}
	setup := struct {
		bus, vendor, product, version uint16
		name                          [80]byte
		effects                       uint32
	}{bus: 6, vendor: 0x1209, product: product, version: 1}
	copy(setup.name[:79], name)
	if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), uiDevSetup,
		uintptr(unsafe.Pointer(&setup))); errno != 0 {
		return fail(errno)
	}
	if err := ioctl(fd, uiDevCreate, 0); err != nil {
		return fail(err)
	}
	return &device{name, fd}, nil
}

func (d *device) emit(events ...event) {
	if d.fd == closedFD {
		return
	}
	if d.fd < 0 {
		fmt.Printf("[%s] %v\n", d.name, events)
		return
	}
	var buf bytes.Buffer
	for _, e := range append(events, event{evSyn, 0, 0}) {
		buf.Write(make([]byte, 16))
		_ = binary.Write(&buf, binary.LittleEndian, e)
	}
	_, _ = syscall.Write(d.fd, buf.Bytes())
}

func (d *device) close() {
	if d.fd >= 0 {
		_ = ioctl(d.fd, uiDevDestroy, 0)
		_ = syscall.Close(d.fd)
	}
	d.fd = closedFD
}

type input struct {
	mu          sync.Mutex
	mouse, keys *device
	wheel       [2]int32
}

func keyCodes() []uint16 {
	codes := []uint16{buttons["up"], buttons["left"], buttons["right"], buttons["down"]}
	for code := uint16(1); code <= 57; code++ {
		codes = append(codes, code)
	}
	for _, group := range []map[string]uint16{mediaKeys, volumeKeys} {
		for _, code := range group {
			codes = append(codes, code)
		}
	}
	for _, keys := range shortcuts {
		codes = append(codes, keys[:]...)
	}
	return codes
}

func newInput(dryRun bool) (*input, error) {
	mouse, err := newDevice("Deck Remote Mouse", 1, []uint16{buttons["l"], buttons["r"]},
		[]uint16{relX, relY, relWheel, relHWheel, relWheelHi, relHWheelHi}, dryRun)
	if err != nil {
		return nil, err
	}
	keys, err := newDevice("Deck Remote Keyboard", 2, keyCodes(), nil, dryRun)
	if err != nil {
		mouse.close()
		return nil, err
	}
	return &input{mouse: mouse, keys: keys}, nil
}

func (in *input) move(dx, dy int32) {
	in.mu.Lock()
	defer in.mu.Unlock()
	in.mouse.emit(event{evRel, relX, dx}, event{evRel, relY, dy})
}

func (in *input) scroll(dx, dy int32) {
	in.mu.Lock()
	defer in.mu.Unlock()
	var events []event
	for i, axis := range []struct {
		amount       int32
		hiRes, notch uint16
	}{{dx, relHWheelHi, relHWheel}, {dy, relWheelHi, relWheel}} {
		if axis.amount == 0 {
			continue
		}
		events = append(events, event{evRel, axis.hiRes, axis.amount})
		in.wheel[i] += axis.amount
		if n := in.wheel[i] / 120; n != 0 {
			in.wheel[i] -= n * 120
			events = append(events, event{evRel, axis.notch, n})
		}
	}
	if len(events) > 0 {
		in.mouse.emit(events...)
	}
}

func (in *input) button(which string, down bool) {
	in.mu.Lock()
	defer in.mu.Unlock()
	var value int32
	if down {
		value = 1
	}
	dev := in.mouse
	if buttons[which] < 0x110 {
		dev = in.keys
	}
	dev.emit(event{evKey, buttons[which], value})
}

func (in *input) key(code uint16, down bool) {
	in.mu.Lock()
	defer in.mu.Unlock()
	var value int32
	if down {
		value = 1
	}
	in.keys.emit(event{evKey, code, value})
}

func (in *input) notch(direction int32) {
	in.mu.Lock()
	defer in.mu.Unlock()
	in.wheel = [2]int32{}
	in.mouse.emit(event{evRel, relWheelHi, 120 * direction}, event{evRel, relWheel, direction})
}

func (in *input) tapKey(code uint16) {
	in.mu.Lock()
	defer in.mu.Unlock()
	in.keys.emit(event{evKey, code, 1})
	in.keys.emit(event{evKey, code, 0})
}

func (in *input) close() {
	in.mu.Lock()
	defer in.mu.Unlock()
	in.mouse.close()
	in.keys.close()
}
