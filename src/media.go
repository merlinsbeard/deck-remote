package main

import (
	"context"
	"fmt"
	"math"
	"os/exec"
	"strconv"
	"strings"
	"time"
)

const (
	volumeStep = 5
	sink       = "@DEFAULT_AUDIO_SINK@"
	mprisPath  = "/org/mpris/MediaPlayer2"
	mprisIface = "org.mpris.MediaPlayer2.Player"
)

type media struct {
	in         *input
	lastPlayer string
}

func command(name string, args ...string) (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, name, args...).Output()
	return string(out), err
}

func (m *media) press(action string) {
	if player := m.pickPlayer(); player != "" {
		method := map[string]string{"playpause": "PlayPause", "next": "Next", "prev": "Previous"}[action]
		if _, err := command("busctl", "--user", "--timeout=2", "call",
			player, mprisPath, mprisIface, method); err == nil {
			m.lastPlayer = player
			return
		}
	}
	m.in.tapKey(mediaKeys[action])
}

func (m *media) pickPlayer() string {
	list, _ := command("busctl", "--user", "list", "--no-legend", "--acquired")
	best, bestRank := "", -1
	for _, line := range strings.Split(list, "\n") {
		if !strings.HasPrefix(line, "org.mpris.MediaPlayer2.") {
			continue
		}
		player := strings.Fields(line)[0]
		status, _ := command("busctl", "--user", "--timeout=2", "get-property",
			player, mprisPath, mprisIface, "PlaybackStatus")
		rank := 0
		if player == m.lastPlayer {
			rank = 2
		}
		if strings.Contains(status, "Playing") {
			rank += 4
		} else if strings.Contains(status, "Paused") {
			rank++
		}
		if rank > bestRank {
			best, bestRank = player, rank
		}
	}
	return best
}

func (m *media) volume(action string) {
	var err error
	switch action {
	case "mute":
		_, err = command("wpctl", "set-mute", sink, "toggle")
	case "up":
		_, _ = command("wpctl", "set-mute", sink, "0")
		_, err = command("wpctl", "set-volume", "-l", "1.0", sink, fmt.Sprintf("%d%%+", volumeStep))
	case "down":
		_, err = command("wpctl", "set-volume", sink, fmt.Sprintf("%d%%-", volumeStep))
	}
	if err != nil {
		m.in.tapKey(volumeKeys[action])
	}
}

func volumeState() string {
	out, err := command("wpctl", "get-volume", sink)
	fields := strings.Fields(out)
	if err != nil || len(fields) < 2 {
		return ""
	}
	level, err := strconv.ParseFloat(fields[1], 64)
	if err != nil {
		return ""
	}
	muted := 0
	if strings.Contains(out, "MUTED") {
		muted = 1
	}
	return fmt.Sprintf("v %d %d", int(math.Round(level*100)), muted)
}
