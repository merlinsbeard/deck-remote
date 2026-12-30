package main

import (
	"crypto/rand"
	"errors"
	"fmt"
	"math/big"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"time"

	"rsc.io/qr"
)

const (
	port   = "8765"
	qrPort = "8766"
	usage  = `Deck Remote: use your phone as a mouse and media remote.

  ./deck-remote              start now and show a QR code to scan, Ctrl+C stops it
  ./deck-remote install      install and start (also starts by itself after a reboot)
  ./deck-remote info         show the address and PIN again
  ./deck-remote new-pin      make a new PIN
  ./deck-remote uninstall    remove everything
  ./deck-remote run          what the installed service runs: no QR code, no action log
  ./deck-remote help         show this help

  Add --dry-run to the first one or to run, to only print events.
`
	unit = `[Unit]
Description=Deck Remote (phone mouse and media control)
StartLimitIntervalSec=0

[Service]
ExecStart="%s" run
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
`
)

var (
	home, _  = os.UserHomeDir()
	appPath  = filepath.Join(home, ".local/share/deck-remote/deck-remote")
	pinPath  = filepath.Join(home, ".config/deck-remote/pin")
	unitPath = filepath.Join(home, ".config/systemd/user/deck-remote.service")
)

func main() {
	arg := ""
	if len(os.Args) > 1 {
		arg = os.Args[1]
	}
	if os.Getuid() == 0 && !dryRun() {
		fail(errors.New("run this as your normal user, without sudo"))
	}
	var err error
	switch arg {
	case "", "--dry-run":
		err = run(true)
	case "install":
		err = install()
	case "uninstall":
		err = uninstall()
	case "info":
		err = printInfo()
	case "new-pin":
		if err = os.Remove(pinPath); err == nil || errors.Is(err, os.ErrNotExist) {
			_ = systemctl("try-restart", "deck-remote.service")
			err = printInfo()
		}
	case "run":
		err = run(false)
	default:
		fmt.Print(usage)
	}
	if err != nil {
		fail(err)
	}
}

func dryRun() bool { return slices.Contains(os.Args[1:], "--dry-run") }

func fail(err error) {
	fmt.Fprintln(os.Stderr, "Error:", err)
	os.Exit(1)
}

func run(session bool) error {
	pin, err := loadPIN()
	if err != nil {
		return err
	}
	var url string
	if session {
		if url, err = remoteURL(); err != nil {
			return err
		}
	}
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	failed := make(chan error, 2)
	var code *qr.Code
	if session {
		if code, err = qr.Encode(url+"/#"+pin, qr.L); err != nil {
			return err
		}
		qrListener, err := net.Listen("tcp4", "127.0.0.1:"+qrPort)
		if err != nil {
			return err
		}
		defer func() { _ = qrListener.Close() }()
		go func() { failed <- serve(qrListener, qrPage(url, pin, code)) }()
	}
	in, err := newInput(dryRun())
	if err != nil {
		return err
	}
	defer in.close()
	if session {
		if err := stopService(); err != nil {
			return err
		}
	}
	listener, err := net.Listen("tcp4", ":"+port)
	if err != nil {
		return err
	}
	s := newServer(in, pin)
	if session {
		s.actions = &actionLog{out: os.Stdout}
		fmt.Print("\n", terminalQR(code))
	}
	go func() { failed <- serve(listener, s.routes()) }()
	if err := printInfo(); err != nil {
		return err
	}
	if session {
		openBrowser("http://localhost:" + qrPort)
	}
	select {
	case err = <-failed:
	case <-stop:
	}
	s.releaseAll()
	s.actions.flush()
	return err
}

func serve(listener net.Listener, handler http.Handler) error {
	web := &http.Server{Handler: handler, ReadHeaderTimeout: 10 * time.Second}
	return web.Serve(listener)
}

func loadPIN() (string, error) {
	if data, err := os.ReadFile(pinPath); err == nil {
		if pin := strings.TrimSpace(string(data)); len(pin) == 6 {
			return pin, nil
		}
	}
	n, err := rand.Int(rand.Reader, big.NewInt(1_000_000))
	if err != nil {
		return "", err
	}
	pin := fmt.Sprintf("%06d", n)
	if err := os.MkdirAll(filepath.Dir(pinPath), 0o700); err != nil {
		return "", err
	}
	return pin, os.WriteFile(pinPath, []byte(pin+"\n"), 0o600)
}

func remoteURL() (string, error) {
	conn, err := net.Dial("udp4", "192.0.2.1:9")
	if err != nil {
		return "", errors.New("the Deck isn't on Wi-Fi yet. Connect it, then try again")
	}
	defer func() { _ = conn.Close() }()
	return fmt.Sprintf("http://%s:%s", conn.LocalAddr().(*net.UDPAddr).IP, port), nil
}

func printInfo() error {
	pin, err := loadPIN()
	if err != nil {
		return err
	}
	if url, err := remoteURL(); err == nil {
		fmt.Printf("\n  On your phone, open:  %s\n", url)
	} else {
		fmt.Println("\n  The Deck isn't on Wi-Fi yet. Connect it, then run: ./deck-remote info")
	}
	fmt.Printf("  PIN:                  %s\n\n", pin)
	return nil
}

func systemctl(args ...string) error {
	out, err := exec.Command("systemctl", append([]string{"--user"}, args...)...).CombinedOutput()
	if err != nil {
		return fmt.Errorf("systemctl %s: %w\n%s", strings.Join(args, " "), err, out)
	}
	return nil
}

func install() error {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	binary, err := os.ReadFile(self)
	if err != nil {
		return err
	}
	for _, path := range []string{appPath, unitPath} {
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			return err
		}
	}
	if err := os.WriteFile(appPath+".new", binary, 0o755); err != nil {
		return err
	}
	if err := os.Rename(appPath+".new", appPath); err != nil {
		return err
	}
	if err := os.WriteFile(unitPath, []byte(fmt.Sprintf(unit, appPath)), 0o644); err != nil {
		return err
	}
	if _, err := loadPIN(); err != nil {
		return err
	}
	for _, args := range [][]string{{"daemon-reload"}, {"enable", "deck-remote.service"}, {"restart", "deck-remote.service"}} {
		if err := systemctl(args...); err != nil {
			return err
		}
	}
	time.Sleep(2 * time.Second)
	if systemctl("is-active", "deck-remote.service") != nil {
		return errors.New("it didn't start. See why with: journalctl --user -u deck-remote -n 20")
	}
	fmt.Println("\nInstalled and running. It starts by itself from now on.")
	if err := printInfo(); err != nil {
		return err
	}
	if exec.Command("systemctl", "is-active", "--quiet", "firewalld").Run() == nil {
		fmt.Printf("The Deck's firewall is on. If your phone can't open the page, run this once\n"+
			"(if you never set a password on the Deck, run passwd first):\n\n"+
			"  sudo firewall-cmd --permanent --add-port=%s/tcp && sudo firewall-cmd --reload\n\n", port)
	}
	return nil
}

func uninstall() error {
	_ = systemctl("disable", "--now", "deck-remote.service")
	for _, path := range []string{unitPath, filepath.Dir(appPath), filepath.Dir(pinPath)} {
		if err := os.RemoveAll(path); err != nil {
			return err
		}
	}
	_ = systemctl("daemon-reload")
	fmt.Printf("Removed. If you opened the firewall port, close it with:\n"+
		"  sudo firewall-cmd --permanent --remove-port=%s/tcp && sudo firewall-cmd --reload\n", port)
	return nil
}
