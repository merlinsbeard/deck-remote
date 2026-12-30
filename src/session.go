package main

import (
	_ "embed"
	"encoding/base64"
	"fmt"
	"html/template"
	"net"
	"net/http"
	"os"
	"os/exec"
	"strings"
	"syscall"

	"rsc.io/qr"
)

//go:embed qr.html
var qrHTML string

var qrPort = "8766"

var qrTemplate = template.Must(template.New("qr").Parse(qrHTML))

func serveQRPage(pin string, failed chan<- error) (*qr.Code, error) {
	url, err := remoteURL()
	if err != nil {
		return nil, err
	}
	code, err := qr.Encode(url+"/#"+pin, qr.L)
	if err != nil {
		return nil, err
	}
	listener, err := net.Listen("tcp4", "127.0.0.1:"+qrPort)
	if err != nil {
		return nil, err
	}
	go func() { failed <- serve(listener, qrPage(url, pin, code)) }()
	return code, nil
}

func stopService() error {
	if _, err := os.Stat(unitPath); err != nil {
		return nil
	}
	return systemctl("stop", "deck-remote.service")
}

func terminalQR(code *qr.Code) string {
	const border = 4
	var out strings.Builder
	for y := -border; y < code.Size+border; y += 2 {
		out.WriteString("\x1b[38;5;16;48;5;231m")
		for x := -border; x < code.Size+border; x++ {
			switch top, bottom := code.Black(x, y), code.Black(x, y+1); {
			case top && bottom:
				out.WriteString("█")
			case top:
				out.WriteString("▀")
			case bottom:
				out.WriteString("▄")
			default:
				out.WriteString(" ")
			}
		}
		out.WriteString("\x1b[0m\n")
	}
	return out.String()
}

func qrPage(url, pin string, code *qr.Code) http.Handler {
	picture := template.URL("data:image/png;base64," + base64.StdEncoding.EncodeToString(code.PNG()))
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		if r.Host != "localhost:"+qrPort && r.Host != "127.0.0.1:"+qrPort {
			http.Error(w, "wrong host", http.StatusForbidden)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Frame-Options", "DENY")
		_ = qrTemplate.Execute(w, map[string]any{"URL": url, "PIN": pin, "Picture": picture})
	})
	return mux
}

func openBrowser(url string) {
	browser := exec.Command("xdg-open", url)
	browser.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
	if err := browser.Start(); err != nil {
		fmt.Printf("  To show the QR code in the Deck's browser, open:  %s\n\n", url)
	}
}
