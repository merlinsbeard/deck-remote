package main

import (
	"bufio"
	"crypto/sha1"
	"crypto/subtle"
	_ "embed"
	"encoding/base64"
	"errors"
	"io"
	"net"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

//go:embed page.html
var page []byte

const (
	maxTries = 5
	lockout  = 30 * time.Second
)

type server struct {
	in      *smoother
	media   *media
	pin     string
	jobs    chan [2]string
	text    chan string
	mu      sync.Mutex
	clients map[*client]bool
	actions *actionLog

	failures    int
	lockedUntil time.Time
}

func newServer(in *input, pin string) *server {
	s := &server{in: newSmoother(in), media: &media{in: in}, pin: pin,
		jobs: make(chan [2]string, 20), text: make(chan string, 200), clients: map[*client]bool{}}
	go s.work()
	go func() {
		for text := range s.text {
			s.in.typeText(text)
		}
	}()
	go s.refresh()
	return s
}

func (s *server) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Frame-Options", "DENY")
		_, _ = w.Write(page)
	})
	mux.HandleFunc("GET /ws", s.websocket)
	return mux
}

type client struct {
	conn net.Conn
	rd   *bufio.Reader
	mu   sync.Mutex
	held map[string]bool
}

func (c *client) write(opcode byte, payload []byte) {
	c.mu.Lock()
	defer c.mu.Unlock()
	_ = c.conn.SetWriteDeadline(time.Now().Add(3 * time.Second))
	if _, err := c.conn.Write(append([]byte{0x80 | opcode, byte(len(payload))}, payload...)); err != nil {
		_ = c.conn.Close()
	}
}

func (c *client) send(text string) { c.write(1, []byte(text)) }

func (c *client) receive() (string, error) {
	for {
		_ = c.conn.SetReadDeadline(time.Now().Add(12 * time.Second))
		var head [6]byte
		if _, err := io.ReadFull(c.rd, head[:]); err != nil {
			return "", err
		}
		opcode, length := head[0]&0x0F, head[1]&0x7F
		if head[0]&0x80 == 0 || head[1]&0x80 == 0 || length > 125 {
			return "", errors.New("unsupported frame")
		}
		data := make([]byte, length)
		if _, err := io.ReadFull(c.rd, data); err != nil {
			return "", err
		}
		for i := range data {
			data[i] ^= head[2+i%4]
		}
		switch opcode {
		case 1:
			return string(data), nil
		case 9:
			c.write(10, data)
		case 10:
		default:
			return "", io.EOF
		}
	}
}

func (s *server) websocket(w http.ResponseWriter, r *http.Request) {
	if r.Header.Get("Origin") != "http://"+r.Host {
		http.Error(w, "wrong origin", http.StatusForbidden)
		return
	}
	key := r.Header.Get("Sec-WebSocket-Key")
	if key == "" || !strings.EqualFold(r.Header.Get("Upgrade"), "websocket") {
		http.Error(w, "expected a WebSocket", http.StatusBadRequest)
		return
	}
	conn, rw, err := http.NewResponseController(w).Hijack()
	if err != nil {
		return
	}
	defer func() { _ = conn.Close() }()
	sum := sha1.Sum([]byte(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"))
	_, _ = io.WriteString(conn, "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"+
		"Connection: Upgrade\r\nSec-WebSocket-Accept: "+
		base64.StdEncoding.EncodeToString(sum[:])+"\r\n\r\n")

	c := &client{conn: conn, rd: rw.Reader, held: map[string]bool{}}
	first, err := c.receive()
	if err != nil {
		return
	}
	reply := s.login(strings.TrimPrefix(first, "a "))
	if reply != "ok" {
		c.send(reply)
		return
	}
	s.mu.Lock()
	s.clients[c] = true
	s.mu.Unlock()
	defer func() {
		s.mu.Lock()
		delete(s.clients, c)
		s.mu.Unlock()
		for b, down := range c.held {
			if down {
				s.in.button(b, false)
			}
		}
	}()
	c.send("ok")
	s.enqueue("refresh", "")
	for {
		text, err := c.receive()
		if err != nil {
			return
		}
		if typed, ok := strings.CutPrefix(text, "t "); ok {
			select {
			case s.text <- typed:
				s.actions.add(typing, utf8.RuneCountInString(typed))
			default:
			}
			continue
		}
		s.handle(c, strings.Fields(text))
	}
}

func (s *server) login(pin string) string {
	s.mu.Lock()
	defer s.mu.Unlock()
	if time.Now().Before(s.lockedUntil) {
		return "locked"
	}
	if subtle.ConstantTimeCompare([]byte(pin), []byte(s.pin)) == 1 {
		s.failures = 0
		return "ok"
	}
	if s.failures++; s.failures >= maxTries {
		s.failures, s.lockedUntil = 0, time.Now().Add(lockout)
	}
	return "badpin"
}

func (s *server) handle(c *client, msg []string) {
	if len(msg) == 2 {
		switch kind, arg := msg[0], msg[1]; {
		case kind == "c" && buttons[arg] != 0:
			s.actions.say(actionNames["c "+arg])
			go func() {
				s.in.button(arg, true)
				time.Sleep(30 * time.Millisecond)
				s.in.button(arg, false)
			}()
		case kind == "k" && mediaKeys[arg] != 0, kind == "v" && volumeKeys[arg] != 0:
			s.actions.say(actionNames[kind+" "+arg])
			s.enqueue(kind, arg)
		case kind == "z":
			if n, err := strconv.Atoi(arg); err == nil {
				s.actions.add("zoomed", 1)
				s.in.zoom(int32(max(-10, min(10, n))))
			}
		}
	} else if len(msg) == 3 {
		if msg[0] == "b" && buttons[msg[1]] != 0 {
			switch {
			case msg[2] != "1":
			case msg[1] == "tab" || msg[1] == "backspace":
				s.actions.add(typing, 1)
			default:
				s.actions.say(actionNames["b "+msg[1]])
			}
			c.held[msg[1]] = msg[2] == "1"
			s.in.button(msg[1], msg[2] == "1")
			return
		}
		x, errX := strconv.Atoi(msg[1])
		y, errY := strconv.Atoi(msg[2])
		if errX != nil || errY != nil {
			return
		}
		dx, dy := int32(max(-2000, min(2000, x))), int32(max(-2000, min(2000, y)))
		switch msg[0] {
		case "m":
			s.actions.add("moved the cursor", 1)
			s.in.move(dx, dy)
		case "s":
			s.actions.add("scrolled", 1)
			s.in.scroll(dx, dy)
		}
	}
}

func (s *server) enqueue(kind, arg string) {
	select {
	case s.jobs <- [2]string{kind, arg}:
	default:
	}
}

func (s *server) connected() []*client {
	s.mu.Lock()
	defer s.mu.Unlock()
	list := make([]*client, 0, len(s.clients))
	for c := range s.clients {
		list = append(list, c)
	}
	return list
}

func (s *server) work() {
	for job := range s.jobs {
		switch job[0] {
		case "k":
			s.media.press(job[1])
			continue
		case "v":
			s.media.volume(job[1])
		}
		if state := volumeState(); state != "" {
			for _, c := range s.connected() {
				c.send(state)
			}
		}
	}
}

func (s *server) refresh() {
	for range time.Tick(4 * time.Second) {
		list := s.connected()
		for _, c := range list {
			c.write(9, nil)
		}
		if len(list) > 0 {
			s.enqueue("refresh", "")
		}
	}
}

func (s *server) releaseAll() {
	for b := range buttons {
		s.in.button(b, false)
	}
}
