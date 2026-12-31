package deck

import (
	"math"
	"sync"
	"time"
)

const (
	ctrlSettle = 15 * time.Millisecond
	ctrlHold   = 200 * time.Millisecond

	smoothTick = 4 * time.Millisecond
	smoothing  = 14 * time.Millisecond
)

type smoother struct {
	in      *input
	mu      sync.Mutex
	pending [4]float64
	wake    chan struct{}

	ctrlTimer *time.Timer
}

func newSmoother(in *input) *smoother {
	s := &smoother{in: in, wake: make(chan struct{}, 1)}
	go s.run()
	return s
}

func (s *smoother) move(dx, dy int32)   { s.add(0, dx, dy) }
func (s *smoother) scroll(dx, dy int32) { s.add(2, dx, dy) }

func (s *smoother) add(at int, dx, dy int32) {
	s.mu.Lock()
	if at == 2 {
		s.endZoom()
	}
	s.pending[at] += float64(dx)
	s.pending[at+1] += float64(dy)
	s.mu.Unlock()
	select {
	case s.wake <- struct{}{}:
	default:
	}
}

func (s *smoother) button(which string, down bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.endZoom()
	s.play(1)
	s.in.button(which, down)
}

func (s *smoother) shortcut(name string) {
	keys, known := shortcuts[name]
	if !known {
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	s.endZoom()
	s.play(1)
	s.in.key(keys[0], true)
	s.in.key(keys[1], true)
	time.Sleep(keyTime)
	s.in.key(keys[1], false)
	s.in.key(keys[0], false)
	time.Sleep(ctrlSettle)
}

func (s *smoother) close() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.in.close()
}

func (s *smoother) zoom(steps int32) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ctrlTimer == nil {
		s.play(1)
		s.in.key(keyCtrl, true)
		time.Sleep(ctrlSettle)
	} else {
		s.ctrlTimer.Stop()
	}
	for ; steps > 0; steps-- {
		s.in.notch(1)
	}
	for ; steps < 0; steps++ {
		s.in.notch(-1)
	}
	var timer *time.Timer
	timer = time.AfterFunc(ctrlHold, func() {
		s.mu.Lock()
		defer s.mu.Unlock()
		if s.ctrlTimer == timer {
			s.endZoom()
		}
	})
	s.ctrlTimer = timer
}

func (s *smoother) endZoom() {
	if s.ctrlTimer == nil {
		return
	}
	s.ctrlTimer.Stop()
	s.ctrlTimer = nil
	s.in.key(keyCtrl, false)
	time.Sleep(ctrlSettle)
}

func (s *smoother) run() {
	ticker := time.NewTicker(smoothTick)
	ticker.Stop()
	for range s.wake {
		last := time.Now()
		ticker.Reset(smoothTick)
		for moving := true; moving; {
			now := <-ticker.C
			share := 1 - math.Exp(-float64(now.Sub(last))/float64(smoothing))
			last = now
			s.mu.Lock()
			moving = s.play(max(share, 0))
			s.mu.Unlock()
		}
		ticker.Stop()
	}
}

func (s *smoother) play(share float64) bool {
	var step [4]int32
	left := false
	for i, p := range s.pending {
		n := math.Round(p * share)
		if n == 0 && math.Abs(p) >= 1 {
			n = math.Copysign(1, p)
		}
		step[i] = int32(n)
		s.pending[i] -= n
		left = left || s.pending[i] != 0
	}
	if step[0] != 0 || step[1] != 0 {
		s.in.move(step[0], step[1])
	}
	if step[2] != 0 || step[3] != 0 {
		s.in.scroll(step[2], step[3])
	}
	return left
}
