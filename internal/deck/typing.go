package deck

import "time"

const (
	keyShift = 42
	keyTime  = 4 * time.Millisecond
)

type keystroke struct {
	code  uint16
	shift bool
}

var keystrokes = func() map[byte]keystroke {
	m := map[byte]keystroke{'\b': {14, false}, '\t': {15, false}, '\n': {28, false}, ' ': {57, false}}
	for _, row := range []struct {
		first          uint16
		plain, shifted string
	}{
		{2, "1234567890-=", "!@#$%^&*()_+"},
		{16, "qwertyuiop[]", "QWERTYUIOP{}"},
		{30, "asdfghjkl;'`", "ASDFGHJKL:\"~"},
		{43, "\\zxcvbnm,./", "|ZXCVBNM<>?"},
	} {
		for i := range row.plain {
			m[row.plain[i]] = keystroke{row.first + uint16(i), false}
			m[row.shifted[i]] = keystroke{row.first + uint16(i), true}
		}
	}
	return m
}()

func (s *smoother) typeText(text string) {
	for i := 0; i < len(text); i++ {
		k, known := keystrokes[text[i]]
		if !known {
			continue
		}
		s.mu.Lock()
		s.endZoom()
		if k.shift {
			s.in.key(keyShift, true)
		}
		s.in.key(k.code, true)
		time.Sleep(keyTime)
		s.in.key(k.code, false)
		if k.shift {
			s.in.key(keyShift, false)
		}
		s.mu.Unlock()
		time.Sleep(keyTime)
	}
}
