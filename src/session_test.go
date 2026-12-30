package main

import (
	"bytes"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"rsc.io/qr"
)

func testCode(t *testing.T) *qr.Code {
	t.Helper()
	code, err := qr.Encode("http://192.0.2.7:8765/#123456", qr.L)
	if err != nil {
		t.Fatal(err)
	}
	return code
}

func change(t *testing.T, variable *string, value string) {
	before := *variable
	*variable = value
	t.Cleanup(func() { *variable = before })
}

func TestQRCodeHoldsAddressAndPIN(t *testing.T) {
	change(t, &probeAddress, "127.0.0.1:9")
	change(t, &qrPort, "0")
	code, err := serveQRPage("123456", make(chan error, 1))
	if err != nil {
		t.Fatal(err)
	}
	want, err := qr.Encode("http://127.0.0.1:8765/#123456", qr.L)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(code.Bitmap, want.Bitmap) {
		t.Error("the QR code doesn't hold the address and the PIN")
	}
}

func TestWithoutWiFiOnlyASessionFails(t *testing.T) {
	dir := t.TempDir()
	change(t, &probeAddress, "")
	change(t, &pinPath, filepath.Join(dir, "pin"))
	change(t, &unitPath, filepath.Join(dir, "unit"))
	called := filepath.Join(dir, "called")
	for path, text := range map[string]string{unitPath: "", filepath.Join(dir, "systemctl"): "#!/bin/sh\ntouch '" + called + "'\n"} {
		if err := os.WriteFile(path, []byte(text), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	t.Setenv("PATH", dir+":"+os.Getenv("PATH"))
	if err := run(true); err == nil || !strings.Contains(err.Error(), "Wi-Fi") {
		t.Errorf("a session returned %v, want the Wi-Fi error", err)
	}
	if _, err := os.Stat(called); err == nil {
		t.Error("a session without Wi-Fi called systemctl")
	}
	if err := printInfo(); err != nil {
		t.Errorf("printInfo returned %v", err)
	}
}

func TestTerminalQRMatchesTheCode(t *testing.T) {
	const border = 4
	code := testCode(t)
	squares := map[rune][2]bool{' ': {false, false}, '▀': {true, false}, '▄': {false, true}, '█': {true, true}}
	var rows [][]bool
	for _, line := range strings.Split(strings.TrimSuffix(terminalQR(code), "\n"), "\n") {
		drawn, black := strings.CutPrefix(line, "\x1b[38;5;16;48;5;231m")
		drawn, reset := strings.CutSuffix(drawn, "\x1b[0m")
		if !black || !reset {
			t.Fatalf("line %q doesn't set black on white and reset it", line)
		}
		var top, bottom []bool
		for _, r := range drawn {
			pair, known := squares[r]
			if !known {
				t.Fatalf("line %q has %q in it", line, r)
			}
			top, bottom = append(top, pair[0]), append(bottom, pair[1])
		}
		rows = append(rows, top, bottom)
	}
	if want := code.Size + 2*border; len(rows) < want {
		t.Fatalf("got %d rows, want at least %d", len(rows), want)
	}
	for y, row := range rows {
		if want := code.Size + 2*border; len(row) != want {
			t.Fatalf("row %d has %d squares, want %d", y, len(row), want)
		}
		for x, dark := range row {
			if want := code.Black(x-border, y-border); dark != want {
				t.Errorf("square %d,%d is dark: %v, want %v", x-border, y-border, dark, want)
			}
		}
	}
}

func TestQRPageAnswersOnlyThisDeck(t *testing.T) {
	page := qrPage("http://192.0.2.7:8765", "123456", testCode(t))
	for host, want := range map[string]int{
		"localhost:8766": 200, "127.0.0.1:8766": 200,
		"evil.example:8766": 403, "localhost.evil.example:8766": 403, "192.0.2.7:8766": 403, "": 403,
	} {
		request := httptest.NewRequest("GET", "/", nil)
		request.Host = host
		reply := httptest.NewRecorder()
		page.ServeHTTP(reply, request)
		if reply.Code != want {
			t.Errorf("Host %q got %d, want %d", host, reply.Code, want)
		}
		body := reply.Body.String()
		if shown := strings.Contains(body, "123456"); shown != (want == 200) {
			t.Errorf("Host %q sees the PIN: %v", host, shown)
		}
		if want != 200 {
			continue
		}
		if !strings.Contains(body, `src="data:image/png;base64,`) || !strings.Contains(body, "http://192.0.2.7:8765") {
			t.Errorf("Host %q doesn't see the picture and the address", host)
		}
		for name, want := range map[string]string{"Cache-Control": "no-store", "X-Frame-Options": "DENY"} {
			if got := reply.Header().Get(name); got != want {
				t.Errorf("%s is %q, want %q", name, got, want)
			}
		}
	}
}
