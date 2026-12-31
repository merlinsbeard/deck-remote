package deck

type Deck struct {
	smooth *smoother
	media  *media
}

func Open(dryRun bool) (*Deck, error) {
	in, err := newInput(dryRun)
	if err != nil {
		return nil, err
	}
	return &Deck{smooth: newSmoother(in), media: &media{in: in}}, nil
}

func IsButton(name string) bool { return buttons[name] != 0 }

func (d *Deck) Move(dx, dy int32)              { d.smooth.move(dx, dy) }
func (d *Deck) Scroll(dx, dy int32)            { d.smooth.scroll(dx, dy) }
func (d *Deck) Zoom(steps int32)               { d.smooth.zoom(steps) }
func (d *Deck) Button(which string, down bool) { d.smooth.button(which, down) }
func (d *Deck) Shortcut(name string)           { d.smooth.shortcut(name) }
func (d *Deck) Type(text string)               { d.smooth.typeText(text) }
func (d *Deck) Media(action string)            { d.media.press(action) }
func (d *Deck) Volume(action string)           { d.media.volume(action) }
func (d *Deck) VolumeState() string            { return volumeState() }

func (d *Deck) ReleaseAll() {
	for name := range buttons {
		d.smooth.button(name, false)
	}
}

func (d *Deck) Close() { d.smooth.close() }
