# Christmas LEDs

Christmas effects for a single strip of ws281x (NeoPixel) LEDs on a Raspberry Pi 4.
The data line is on GPIO 18 and the strip has 830 working LEDs.

`christmas.py` picks effects at random, runs each one for a few minutes, and fades
between them. Everything you can adjust is in `leds.ini`.

**Run all the commands in this README as root, using `sudo -i` to switch to root.**
The script and the Makefile stop with an error if they aren't run as root, because
driving the LEDs needs access to the Pi's PWM/DMA hardware.

## Files

| File | What it is |
|---|---|
| `christmas.py` | The effects and the code that runs the strip |
| `leds.ini` | All settings: strip hardware, which effects run, how long, colours, and each effect's options |
| `christmas-leds.service` | The systemd service that starts the lights on boot. `make install` copies it into `/etc/systemd/system/` |
| `Makefile` | Installer and shortcuts: `make install`, `make check`, and so on |

## Installing

As root (`sudo -i`), in this folder:

```
make install
```

This command:
1. checks that `rpi_ws281x` is installed, and that `christmas.py` and `leds.ini` load without warnings
2. copies the service into `/etc/systemd/system/`, pointing it at wherever this folder lives
3. enables the service, so it starts on boot
4. starts it, or restarts it if it was already running

Run `make install` again after changing `christmas-leds.service`. Changes to
`christmas.py` and `leds.ini` don't need it, because they're picked up automatically
(see below).

Other targets:

```
make check        # check christmas.py and leds.ini without touching the LEDs
make deps         # check that rpi_ws281x is installed
make start        # lights on
make stop         # lights off
make restart
make status
make logs         # follow the log
make uninstall    # stop the lights and remove the service (leaves this folder alone)
```

## Effects

| Name | What it does |
|---|---|
| `twinkle` | Dim warm-white background; random pixels swell up in festive colours and fade back |
| `candycane` | Red and white stripes scrolling along the strip |
| `glitter` | Warm white with quick bright-white sparkles |
| `blobs` | Dark blue night with coloured blobs drifting along the strip |
| `bulbs` | An old-fashioned string of big multicoloured bulbs that glow and twinkle |
| `embers` | Flickering glow in patches of red, green and white |
| `bursts` | Firework bursts that spread outwards in festive colours and fade |

## Running it

The lights run as a systemd service, which starts on boot:

```
systemctl stop christmas-leds       # lights off
systemctl start christmas-leds      # lights on
systemctl restart christmas-leds    # restart
systemctl disable christmas-leds    # don't start on boot (e.g. after Christmas)
systemctl enable christmas-leds     # start on boot again
journalctl -u christmas-leds -f     # watch which effect is playing, and any warnings
```

If the script crashes, systemd restarts it after 5 seconds.

To run it by hand, stop the service first so that only one program is driving the strip.
As root:

```
./christmas.py                      # rotate effects as set in leds.ini
./christmas.py --effect bursts      # run one effect until Ctrl-C
./christmas.py --minutes 1          # override [general] minutes
./christmas.py --brightness 32      # override [leds] brightness (0-255)
./christmas.py --list               # list the effects
```

Pressing Ctrl-C, or stopping the service, turns the strip off.

## Changing settings

Edit `leds.ini` and save it. Within a few seconds the running script notices that
`leds.ini` or `christmas.py` has changed: it fades out and exits, and systemd starts
it again with the new settings. You don't need to restart anything yourself.

If you save `christmas.py` with an error in it, the lights stay off and systemd
keeps retrying every 5 seconds. They come back as soon as a working version is
saved. `journalctl -u christmas-leds` shows the error.

### Sections in `leds.ini`

- **`[leds]`**: the strip hardware: LED count, GPIO pin, signal frequency, DMA
  channel and overall brightness (0-255).
- **`[general]`**: normal minutes per effect, frames per second, the fade length
  between effects, and how often to check for changes.
- **`[effects]`**: how often each effect is chosen, as relative weights. 10 is
  normal, 20 is twice as often, 5 is half as often, and 0 turns an effect off.
  The same effect never plays twice in a row.
- **`[time]`**: how long each effect runs, as a percentage of the normal length.
  With `minutes=3`, 50 is 1.5 minutes and 200 is 6 minutes.
- **`[colours]`**: named colours as `red, green, blue` values (0-255). You can change
  these or add new ones, then use the names in the effect sections.
- **`[twinkle]`, `[candycane]`, `[glitter]`, `[blobs]`, `[bulbs]`, `[embers]` and
  `[bursts]`**: each effect's colours, speeds, sizes and rates. Each setting has a
  comment in the file explaining it.

Any setting you delete goes back to its built-in default. A mistake, such as an
unknown name or a value that isn't a number, is skipped and logged, and the lights
keep running.

## Adding an effect

1. In `christmas.py`, add a class that inherits from `Effect`. Give it:
   - a docstring, which `--list` shows
   - a `defaults` dict of its settings, using `ColourName(...)` for a single colour
     and `ColourList(...)` for a list of colours
   - a `step(self, buf, t)` method that fills `buf` (one `(r, g, b)` tuple per LED)
     for time `t` in seconds
2. Add the class to the `EFFECTS` dict.
3. Optionally, add a section for it in `leds.ini`, and give it a line in `[effects]`
   and `[time]`. Effects without those lines get weight 10 and 100% of the normal length.

Each frame must finish well within 33 ms. Sending the data to 830 LEDs already takes
about 25 ms of the time between frames at 30 fps.

## Requirements

- Python 3 with the `rpi_ws281x` package
- Root (use `sudo -i`), for the PWM/DMA hardware
- `make`, for the installer
