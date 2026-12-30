package deck

import "testing"

func TestEveryPrintableCharacterHasAKey(t *testing.T) {
	seen := map[keystroke]byte{}
	for c := byte(' '); c <= '~'; c++ {
		k, ok := keystrokes[c]
		if !ok {
			t.Errorf("no key for %q", c)
		}
		if other, taken := seen[k]; taken {
			t.Errorf("%q and %q share a key", c, other)
		}
		seen[k] = c
	}
	for c, want := range map[byte]keystroke{'0': {11, false}, 'p': {25, false}, 'L': {38, true},
		'~': {41, true}, '\\': {43, false}, 'z': {44, false}, '?': {53, true}} {
		if keystrokes[c] != want {
			t.Errorf("%q is %v, want %v", c, keystrokes[c], want)
		}
	}
}
