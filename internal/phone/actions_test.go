package phone

import (
	"bufio"
	"bytes"
	"context"
	"fmt"
	"io"
	"net"
	"net/http/httptest"
	"os"
	"os/exec"
	"regexp"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/merlinsbeard/deck-remote/internal/deck"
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

func dryRun(t *testing.T) *deck.Deck {
	t.Helper()
	d, err := deck.Open(true)
	if err != nil {
		t.Fatal(err)
	}
	return d
}

func serverWithoutWorkers(t *testing.T, out io.Writer) *Server {
	t.Helper()
	return &Server{deck: dryRun(t), pin: "123456", actions: newActionLog(out),
		jobs: make(chan [2]string, 20), text: make(chan string, 6), clients: map[*client]bool{}}
}

func logged(t *testing.T, messages ...string) []string {
	t.Helper()
	var out bytes.Buffer
	s := serverWithoutWorkers(t, &out)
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
	web := httptest.NewServer(serverWithoutWorkers(t, w).Routes())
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

func TestEachMessageHasItsLine(t *testing.T) {
	for message, want := range map[string]string{
		"c l": "left click", "c r": "right click",
		"b l 1": "left button", "b r 1": "right button", "b esc 1": "Esc",
		"b up 1": "arrow up", "b down 1": "arrow down", "b left 1": "arrow left", "b right 1": "arrow right",
		"m 1 0": "moved the cursor", "s 0 120": "scrolled", "z -1": "zoomed",
		"k playpause": "play/pause", "k next": "next", "k prev": "previous",
		"v up": "volume up", "v down": "volume down", "v mute": "mute",
		"x copy": "copy", "x paste": "paste", "x prevtab": "previous tab", "x nexttab": "next tab",
		"x zoomin": "zoom in", "x zoomout": "zoom out", "x zoomreset": "zoom reset",
		"x closetab": "close tab", "x closewindow": "close window",
		"b l 0": "", "c x": "", "b x 1": "", "k x": "", "v x": "", "x x": "", "z x": "", "m 1 x": "", "x 1 2": "", "hello": "",
	} {
		if got := strings.Join(logged(t, message), ", "); got != want {
			t.Errorf("%q logged %q, want %q", message, got, want)
		}
	}
}

func TestTheNextMessageWaitsForAShortcut(t *testing.T) {
	s := serverWithoutWorkers(t, io.Discard)
	start := time.Now()
	s.handle(&client{held: map[string]bool{}}, []string{"x", "copy"})
	if took := time.Since(start); took < 10*time.Millisecond {
		t.Errorf("handle returned after %v, so the next message can overtake the shortcut", took)
	}
}

type pausedTerminal struct{}

func (pausedTerminal) Write([]byte) (int, error) { select {} }

func TestPausedTerminalBlocksNothing(t *testing.T) {
	if os.Getenv("PAUSED_TERMINAL") != "" {
		s := NewServer(dryRun(t), "123456", pausedTerminal{})
		c := &client{held: map[string]bool{}}
		s.handle(c, []string{"b", "l", "1"})
		s.actions.flush()
		for range 2 * cap(s.actions.lines) {
			s.handle(c, []string{"b", "esc", "1"})
		}
		s.handle(c, []string{"b", "l", "0"})
		s.actions.flush()
		os.Exit(0)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	child := exec.CommandContext(ctx, os.Args[0], "-test.run=^TestPausedTerminalBlocksNothing$")
	child.Env = append(os.Environ(), "PAUSED_TERMINAL=1")
	out, err := child.Output()
	if ctx.Err() != nil {
		t.Fatal("a paused terminal holds up the phone")
	}
	if err != nil {
		t.Fatal(err)
	}
	events := strings.Split(strings.TrimSpace(string(out)), "\n")
	if got, want := events[len(events)-1], "[Deck Remote Mouse] [{1 272 0}]"; got != want {
		t.Errorf("the last event is %q, want the button released, %q", got, want)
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
