package main

import (
	"crypto/rand"
	"errors"
	"fmt"
	"math/big"
	"net"
	"net/http"
	"os"
	"os/signal"
	"slices"
	"syscall"
	"time"

	"github.com/merlinsbeard/deck-remote/internal/deck"
	"github.com/merlinsbeard/deck-remote/internal/phone"
)

const (
	port  = "8765"
	usage = `Deck Remote: use your phone as a mouse and media remote.

  ./deck-remote              start and show a QR code to scan, Ctrl+C stops it
  ./deck-remote --dry-run    print mouse and keyboard events instead of sending them
`
)

var probeAddress = "192.0.2.1:9"

func main() {
	if len(os.Args) > 1 && !dryRun() {
		fmt.Print(usage)
		return
	}
	if os.Getuid() == 0 && !dryRun() {
		fail(errors.New("run this as your normal user, without sudo"))
	}
	if err := run(); err != nil {
		fail(err)
	}
}

func dryRun() bool { return slices.Equal(os.Args[1:], []string{"--dry-run"}) }

func fail(err error) {
	fmt.Fprintln(os.Stderr, "Error:", err)
	os.Exit(1)
}

func run() error {
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	url, err := remoteURL()
	if err != nil {
		return err
	}
	pin, err := newPIN()
	if err != nil {
		return err
	}
	failed := make(chan error, 2)
	code, err := serveQRPage(url, pin, failed)
	if err != nil {
		return err
	}
	d, err := deck.Open(dryRun())
	if err != nil {
		return err
	}
	defer d.Close()
	listener, err := net.Listen("tcp4", ":"+port)
	if err != nil {
		return err
	}
	s := phone.NewServer(d, pin, os.Stdout)
	go func() { failed <- serve(listener, s.Routes()) }()
	qrURL := "http://localhost:" + qrPort
	fmt.Printf("\n%s\n  On your phone, open:  %s\n  PIN:                  %s\n  QR code on the Deck:  %s\n\n", terminalQR(code), url, pin, qrURL)
	openBrowser(qrURL)
	select {
	case err = <-failed:
	case <-stop:
	}
	s.Stop()
	return err
}

func serve(listener net.Listener, handler http.Handler) error {
	web := &http.Server{Handler: handler, ReadHeaderTimeout: 10 * time.Second}
	return web.Serve(listener)
}

func newPIN() (string, error) {
	n, err := rand.Int(rand.Reader, big.NewInt(1_000_000))
	if err != nil {
		return "", err
	}
	return fmt.Sprintf("%06d", n), nil
}

func remoteURL() (string, error) {
	conn, err := net.Dial("udp4", probeAddress)
	if err != nil {
		return "", errors.New("the Deck isn't on Wi-Fi yet. Connect it, then try again")
	}
	defer func() { _ = conn.Close() }()
	return fmt.Sprintf("http://%s:%s", conn.LocalAddr().(*net.UDPAddr).IP, port), nil
}
