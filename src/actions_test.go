package main

import (
	"bufio"
	"bytes"
	"fmt"
	"io"
	"net"
	"net/http/httptest"
	"regexp"
	"slices"
	"strings"
	"testing"
	"time"
)

var actionLine = regexp.MustCompile(`^\d\d:\d\d:\d\d  (\S.*)$`)

func withoutTime(t *testing.T, line string) string {
	t.Helper()
	match := actionLine.FindStringSubmatch(line)
	if match == nil {
		t.Fatalf("got %q, want a time, two spaces and an action", line)
	}
	return match[1]
}

func serverWithoutWorkers(out io.Writer) *server {
	in := &input{mouse: &device{"m", -1}, keys: &device{"k", -1}}
	return &server{in: newSmoother(in), pin: "123456", actions: newActionLog(out),
		jobs: make(chan [2]string, 20), text: make(chan string, 6), clients: map[*client]bool{}}
}

func logged(t *testing.T, messages ...string) []string {
	t.Helper()
	var out bytes.Buffer
	s := serverWithoutWorkers(&out)
	c := &client{held: map[string]bool{}}
	for _, message := range messages {
		s.handle(c, strings.Fields(message))
	}
	s.actions.flush()
	var got []string
	for _, line := range strings.Split(strings.TrimSuffix(out.String(), "\n"), "\n") {
		if line != "" {
			got = append(got, withoutTime(t, line))
		}
	}
	return got
}

func TestActionsAreLoggedOncePerBurst(t *testing.T) {
	got := logged(t, strings.Split(strings.Repeat("m 3 4,", 20)+"c l,z 1,z 1,s 0 1,s 0 1", ",")...)
	if want := []string{"moved the cursor", "left click", "zoomed", "scrolled"}; !slices.Equal(got, want) {
		t.Errorf("got %q, want %q", got, want)
	}
}

func TestTypedTextIsCountedNotShown(t *testing.T) {
	r, w := io.Pipe()
	defer time.AfterFunc(10*time.Second, func() { _ = w.Close() }).Stop()
	web := httptest.NewServer(serverWithoutWorkers(w).routes())
	defer web.Close()
	host := web.Listener.Addr().String()
	conn, err := net.Dial("tcp", host)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = conn.Close() }()
	_, _ = fmt.Fprintf(conn, "GET /ws HTTP/1.1\r\nHost: %s\r\nOrigin: http://%[1]s\r\n"+
		"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: key\r\n\r\n", host)
	for _, message := range []string{"a 123456", "t h", "t e", "t l", "t l", "t o", "c l",
		"t \n", "c l", "t dropped, the queue holds 6", "c r"} {
		frame := append([]byte{0x81, 0x80 | byte(len(message)), 0, 0, 0, 0}, message...)
		if _, err := conn.Write(frame); err != nil {
			t.Fatal(err)
		}
	}
	lines := bufio.NewScanner(r)
	for _, want := range []string{"typed 5 characters", "left click", "typed 1 character", "left click", "right click"} {
		lines.Scan()
		if got := withoutTime(t, lines.Text()); got != want {
			t.Errorf("got %q, want %q", got, want)
		}
	}
}

func TestTabAndBackspaceButtonsCountAsTyping(t *testing.T) {
	got := logged(t, "b tab 1", "b tab 0", "b backspace 1")
	if want := []string{"typed 2 characters"}; !slices.Equal(got, want) {
		t.Errorf("got %q, want %q", got, want)
	}
}

func TestNoActionLogForTheService(t *testing.T) {
	in, read := capture(t)
	s := newServer(in, "123456")
	if s.actions != nil {
		t.Error("the service has an action log")
	}
	c := &client{held: map[string]bool{}}
	for _, message := range []string{"m 5 0", "b tab 1", "b l 1"} {
		s.handle(c, strings.Fields(message))
	}
	s.actions.flush()
	if got, want := read(), []int32{5, 10001, 10001}; !slices.Equal(got, want) {
		t.Errorf("got events %v, want %v", got, want)
	}
}

func TestEachMessageHasItsLine(t *testing.T) {
	for message, want := range map[string]string{
		"c l": "left click", "c r": "right click",
		"b l 1": "left button", "b r 1": "right button", "b esc 1": "Esc",
		"b up 1": "arrow up", "b down 1": "arrow down", "b left 1": "arrow left", "b right 1": "arrow right",
		"m 1 0": "moved the cursor", "s 0 120": "scrolled", "z -1": "zoomed",
		"k playpause": "play/pause", "k next": "next", "k prev": "previous",
		"v up": "volume up", "v down": "volume down", "v mute": "mute",
		"b l 0": "", "c x": "", "b x 1": "", "k x": "", "v x": "", "z x": "", "m 1 x": "", "x 1 2": "", "hello": "",
	} {
		if got := strings.Join(logged(t, message), ", "); got != want {
			t.Errorf("%q logged %q, want %q", message, got, want)
		}
	}
}

type pausedTerminal struct{}

func (pausedTerminal) Write([]byte) (int, error) { select {} }

func TestPausedTerminalBlocksNothing(t *testing.T) {
	in, read := capture(t)
	s := newServer(in, "123456")
	s.actions = newActionLog(pausedTerminal{})
	done := make(chan struct{})
	go func() {
		defer close(done)
		c := &client{held: map[string]bool{}}
		s.handle(c, []string{"b", "l", "1"})
		s.actions.flush()
		for range 2 * cap(s.actions.lines) {
			s.handle(c, []string{"b", "esc", "1"})
		}
		s.handle(c, []string{"b", "l", "0"})
		s.actions.flush()
	}()
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		t.Fatal("a paused terminal holds up the phone")
	}
	if got := read(); got[len(got)-1] != 10000 {
		t.Errorf("the last event is %d, want the button released", got[len(got)-1])
	}
}

func TestPauseEndsABurst(t *testing.T) {
	r, w := io.Pipe()
	defer time.AfterFunc(10*time.Second, func() { _ = w.Close() }).Stop()
	l := newActionLog(w)
	l.add("scrolled", 1)
	time.Sleep(burstPause / 2)
	l.add("scrolled", 1)
	lastAdd := time.Now()
	lines := bufio.NewScanner(r)
	lines.Scan()
	if got := withoutTime(t, lines.Text()); got != "scrolled" {
		t.Errorf("got %q, want %q", got, "scrolled")
	}
	if waited := time.Since(lastAdd); waited < burstPause*9/10 {
		t.Errorf("the burst ended %v after the last scroll, want %v", waited, burstPause)
	}
}
