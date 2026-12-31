package phone

import (
	"fmt"
	"io"
	"sync"
	"time"
)

const (
	burstPause = time.Second
	flushWait  = 200 * time.Millisecond
	typing     = "typed"
)

var actionNames = map[string]string{
	"c l": "left click", "c r": "right click",
	"b l": "left button", "b r": "right button", "b esc": "Esc",
	"b up": "arrow up", "b down": "arrow down", "b left": "arrow left", "b right": "arrow right",
	"k playpause": "play/pause", "k next": "next", "k prev": "previous",
	"v up": "volume up", "v down": "volume down", "v mute": "mute",
	"x copy": "copy", "x paste": "paste", "x prevtab": "previous tab", "x nexttab": "next tab",
	"x zoomin": "zoom in", "x zoomout": "zoom out", "x zoomreset": "zoom reset",
	"x closetab": "close tab", "x closewindow": "close window",
}

type actionLog struct {
	lines   chan string
	flushed chan struct{}
	mu      sync.Mutex
	kind    string
	count   int
	timer   *time.Timer
}

func newActionLog(out io.Writer) *actionLog {
	l := &actionLog{lines: make(chan string, 100), flushed: make(chan struct{}, 1)}
	go func() {
		for line := range l.lines {
			if line == "" {
				l.flushed <- struct{}{}
				continue
			}
			_, _ = io.WriteString(out, line)
		}
	}()
	return l
}

func (l *actionLog) say(text string) {
	if text == "" {
		return
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	l.endBurst()
	l.print(text)
}

func (l *actionLog) add(kind string, n int) {
	if n == 0 {
		return
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.kind != kind {
		l.endBurst()
	}
	if l.timer != nil {
		l.timer.Stop()
	}
	l.kind = kind
	l.count += n
	var timer *time.Timer
	timer = time.AfterFunc(burstPause, func() {
		l.mu.Lock()
		defer l.mu.Unlock()
		if l.timer == timer {
			l.endBurst()
		}
	})
	l.timer = timer
}

func (l *actionLog) flush() {
	l.mu.Lock()
	l.endBurst()
	l.mu.Unlock()
	timeout := time.After(flushWait)
	select {
	case l.lines <- "":
	case <-timeout:
		return
	}
	select {
	case <-l.flushed:
	case <-timeout:
	}
}

func (l *actionLog) endBurst() {
	if l.timer == nil {
		return
	}
	l.timer.Stop()
	l.timer = nil
	switch {
	case l.kind != typing:
		l.print(l.kind)
	case l.count == 1:
		l.print("typed 1 character")
	default:
		l.print(fmt.Sprintf("typed %d characters", l.count))
	}
	l.count = 0
}

func (l *actionLog) print(text string) {
	select {
	case l.lines <- fmt.Sprintf("%s  %s\n", time.Now().Format("15:04:05"), text):
	default:
	}
}
