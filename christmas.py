#!/usr/bin/env python3
# Christmas effects for a single ws281x strip.
# Cycles through several effects, fading between them.
# All settings live in leds.ini next to this script.
# Run as root, using 'sudo -i' to switch to root first.
#   ./christmas.py                 # rotate effects as set in leds.ini
#   ./christmas.py --effect twinkle
#   ./christmas.py --list

import argparse
import configparser
import math
import os
import random
import sys
import time

from rpi_ws281x import PixelStrip, Color

INI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'leds.ini')

# If any of these files change while running, the script fades out and exits
# so systemd restarts it with the new code/settings.
WATCHED = [os.path.abspath(__file__), INI]

# [general] settings. These are defaults; leds.ini overrides them in main().
MINUTES = 3.0
FPS = 30
FADE_SECONDS = 1.0
CHECK_SECONDS = 2.0

BLACK = (0, 0, 0)

# Built-in colours. [colours] in leds.ini can change these or add new ones.
PALETTE = {
    'red': (255, 0, 0),
    'green': (0, 255, 0),
    'warm': (255, 160, 60),
    'gold': (255, 140, 0),
    'white': (255, 255, 255),
    'softwhite': (200, 200, 200),
    'blue': (0, 40, 255),
    'ice': (120, 200, 255),
    'purple': (160, 0, 255),
    'pink': (255, 60, 140),
    'orange': (255, 70, 0),
    'teal': (0, 220, 120),
    'night': (0, 0, 14),
}

ALL_COLOURS = 'red, green, gold, white, warm, blue, ice, purple, pink, orange, teal'


def scale(c, f):
    return (int(c[0] * f), int(c[1] * f), int(c[2] * f))


def mix(a, b, f):
    return (int(a[0] + (b[0] - a[0]) * f),
            int(a[1] + (b[1] - a[1]) * f),
            int(a[2] + (b[2] - a[2]) * f))


def spawn_count(rate):
    """How many things to start this frame, for `rate` per second on average."""
    expected = rate / FPS
    k = int(expected)
    if random.random() < expected - k:
        k += 1
    return k


# ---------------------------------------------------------------------------
# Settings
#
# Each effect has a `defaults` dict. Its section in leds.ini (e.g. [bulbs]) can
# override any of them. The type of the default decides how the ini value is
# read: number, a single colour name ('colour'), or a list of colour names
# ('colours').
# ---------------------------------------------------------------------------

class ColourName(str):
    """Default that is one colour name from the palette."""


class ColourList(str):
    """Default that is a comma-separated list of colour names."""


def parse_colour_def(text):
    parts = [p.strip() for p in text.split(',')]
    if len(parts) != 3:
        raise ValueError('needs three numbers: red, green, blue')
    return tuple(max(0, min(255, int(p))) for p in parts)


def resolve_colour(name, where):
    key = name.strip().lower()
    if key not in PALETTE:
        print(f"leds.ini {where}: unknown colour '{name.strip()}'")
        return None
    return PALETTE[key]


def resolve_colours(text, where):
    cols = [resolve_colour(n, where) for n in text.split(',') if n.strip()]
    return [c for c in cols if c is not None]


def load_palette(config):
    if config.has_section('colours'):
        for name, value in config['colours'].items():
            try:
                PALETTE[name] = parse_colour_def(value)
            except ValueError as e:
                print(f"leds.ini [colours]: {name}={value} ignored ({e})")


def load_general(config):
    global MINUTES, FPS, FADE_SECONDS, CHECK_SECONDS
    if not config.has_section('general'):
        return
    sec = config['general']
    for key, cast, lo in (('minutes', float, 0.01), ('fps', int, 1),
                          ('fade_seconds', float, 0.0), ('check_seconds', float, 0.5)):
        if key in sec:
            try:
                v = cast(float(sec[key]))
                if v < lo:
                    raise ValueError
            except ValueError:
                print(f"leds.ini [general]: {key}={sec[key]} ignored")
                continue
            globals()[key.upper()] = v
    for key in sec:
        if key not in ('minutes', 'fps', 'fade_seconds', 'check_seconds'):
            print(f"leds.ini [general]: unknown setting '{key}' ignored")


def configure_effect(name, cls, config):
    """Turn cls.defaults (plus any leds.ini overrides) into class attributes."""
    where = f'[{name}]'
    values = dict(cls.defaults)
    if config.has_section(name):
        for key, value in config[name].items():
            if key not in cls.defaults:
                print(f"leds.ini {where}: unknown setting '{key}' ignored")
                continue
            values[key] = value
    for key, default in cls.defaults.items():
        value = values[key]
        if isinstance(default, ColourList):
            cols = resolve_colours(value, where)
            if not cols:
                print(f"leds.ini {where}: {key} has no usable colours, using default")
                cols = resolve_colours(default, where)
            setattr(cls, key, cols)
        elif isinstance(default, ColourName):
            col = resolve_colour(value, where) or resolve_colour(default, where)
            setattr(cls, key, col)
        else:
            try:
                v = float(value)
            except ValueError:
                print(f"leds.ini {where}: {key}={value} is not a number, using {default}")
                v = float(default)
            if v < 0:
                print(f"leds.ini {where}: {key}={value} is negative, using {default}")
                v = float(default)
            setattr(cls, key, int(v) if isinstance(default, int) else v)


# ---------------------------------------------------------------------------
# Effects
# ---------------------------------------------------------------------------

class Effect:
    def __init__(self, n):
        self.n = n


class Twinkle(Effect):
    """Dim warm-white base, random pixels swell up in festive colours."""
    defaults = {
        'colours': ColourList(ALL_COLOURS),
        'background': ColourName('warm'),
        'background_level': 0.08,   # 0-1, how bright the background is
        'rate': 200.0,              # new twinkles per second
        'min_secs': 0.8,            # shortest twinkle
        'max_secs': 2.5,            # longest twinkle
    }

    def __init__(self, n):
        super().__init__(n)
        self.base = scale(self.background, self.background_level)
        self.active = {}  # pixel -> (colour, start, duration)

    def step(self, buf, t):
        for _ in range(spawn_count(self.rate)):
            p = random.randrange(self.n)
            if p not in self.active:
                self.active[p] = (random.choice(self.colours), t,
                                  random.uniform(self.min_secs, max(self.min_secs, self.max_secs)))
        for i in range(self.n):
            buf[i] = self.base
        done = []
        for p, (c, start, dur) in self.active.items():
            phase = (t - start) / dur if dur > 0 else 1
            if phase >= 1:
                done.append(p)
                continue
            buf[p] = mix(self.base, c, math.sin(phase * math.pi))
        for p in done:
            del self.active[p]


class CandyCane(Effect):
    """Scrolling red and white stripes."""
    defaults = {
        'colour1': ColourName('white'),
        'colour2': ColourName('red'),
        'width': 10,       # pixels per stripe
        'speed': 8.0,      # pixels per second
    }

    def step(self, buf, t):
        width = max(1, self.width)
        off = t * self.speed
        w2 = width * 2
        c1, c2 = self.colour1, self.colour2
        for i in range(self.n):
            pos = (i + off) % w2
            if pos < width:
                # soft edge on the first/last pixel of each stripe
                edge = min(pos, width - pos)
                buf[i] = mix(c2, c1, edge) if edge < 1 else c1
            else:
                buf[i] = c2


class Glitter(Effect):
    """Solid warm white with bright white sparkles."""
    defaults = {
        'background': ColourName('warm'),
        'background_level': 0.45,   # 0-1
        'sparkle': ColourName('white'),
        'rate': 240.0,              # new sparkles per second
        'min_secs': 0.07,           # shortest sparkle
        'max_secs': 0.17,           # longest sparkle
    }

    def __init__(self, n):
        super().__init__(n)
        self.base = scale(self.background, self.background_level)
        self.sparks = {}  # pixel -> end time

    def step(self, buf, t):
        for _ in range(spawn_count(self.rate)):
            self.sparks[random.randrange(self.n)] = t + random.uniform(
                self.min_secs, max(self.min_secs, self.max_secs))
        for i in range(self.n):
            buf[i] = self.base
        for p in list(self.sparks):
            if t >= self.sparks[p]:
                del self.sparks[p]
            else:
                buf[p] = self.sparkle


class Blobs(Effect):
    """Dark blue night with coloured blobs drifting along the strip."""
    defaults = {
        'colours': ColourList(ALL_COLOURS),
        'background': ColourName('night'),
        'spacing': 30,          # pixels per blob, i.e. how many blobs fit on the strip
        'tail': 8,              # blob length in pixels
        'min_speed': 10.0,      # pixels per second
        'max_speed': 30.0,
        'rate': 9.0,            # new blobs per second (when there is room)
    }

    def __init__(self, n):
        super().__init__(n)
        self.flakes = []  # [pos, speed, colour]
        self.max_flakes = max(1, n // max(1, self.spacing))
        self.last = None
        # Start with blobs already spread along the whole strip, evenly spaced
        # with a little jitter, rather than an empty strip filling up.
        gap = n / self.max_flakes
        for k in range(self.max_flakes):
            self.flakes.append([k * gap + random.uniform(0, gap), self.new_speed(),
                                random.choice(self.colours)])

    def new_speed(self):
        return random.uniform(self.min_speed, max(self.min_speed, self.max_speed))

    def step(self, buf, t):
        dt = 0 if self.last is None else t - self.last
        self.last = t
        tail = max(1, self.tail)
        for _ in range(spawn_count(self.rate)):
            if len(self.flakes) < self.max_flakes:
                self.flakes.append([random.uniform(-tail, self.n * 0.1), self.new_speed(),
                                    random.choice(self.colours)])
        bg = self.background
        for i in range(self.n):
            buf[i] = bg
        alive = []
        for f in self.flakes:
            f[0] += f[1] * dt
            head = int(f[0])
            if head - tail >= self.n:
                continue
            alive.append(f)
            for k in range(tail):
                p = head - k
                if 0 <= p < self.n:
                    buf[p] = mix(bg, f[2], (1 - k / tail) ** 2)
        self.flakes = alive


class Bulbs(Effect):
    """Old-fashioned string of big multicoloured bulbs, glowing and twinkling."""
    defaults = {
        'colours': ColourList('red, green, blue, gold, pink'),  # repeat in this order
        'spacing': 6,            # pixels from one bulb to the next
        'size': 2,               # pixels lit per bulb
        'glow_low': 0.2,         # 0-1, dimmest point of the slow glow
        'glow_high': 0.7,        # 0-1, brightest point of the slow glow
        'glow_min_speed': 0.6,   # how fast the glow pulses (bigger is faster)
        'glow_max_speed': 1.4,
        'twinkle_rate': 8.0,     # bulbs starting a twinkle per second
        'twinkle_secs': 0.6,     # how long one twinkle lasts
        'twinkle_white': 0.5,    # 0-1, how far a twinkle goes towards white at its peak
    }

    def __init__(self, n):
        super().__init__(n)
        self.bulbs = []  # (start pixel, colour, phase, speed)
        for k, start in enumerate(range(0, n, max(1, self.spacing))):
            self.bulbs.append((start, self.colours[k % len(self.colours)],
                               random.uniform(0, 2 * math.pi),
                               random.uniform(self.glow_min_speed,
                                              max(self.glow_min_speed, self.glow_max_speed))))
        self.twinkling = {}  # bulb index -> start time
        self.mid = (self.glow_low + self.glow_high) / 2
        self.amp = (self.glow_high - self.glow_low) / 2
        self.white = PALETTE['white']

    def step(self, buf, t):
        for _ in range(spawn_count(self.twinkle_rate)):
            self.twinkling.setdefault(random.randrange(len(self.bulbs)), t)
        for i in range(self.n):
            buf[i] = BLACK
        for k, (start, c, phase, speed) in enumerate(self.bulbs):
            col = scale(c, self.mid + self.amp * math.sin(t * speed + phase))
            if k in self.twinkling:
                f = (t - self.twinkling[k]) / self.twinkle_secs if self.twinkle_secs > 0 else 1
                if f >= 1:
                    del self.twinkling[k]
                else:
                    peak = math.sin(f * math.pi)
                    col = mix(col, mix(c, self.white, self.twinkle_white), peak)
            for p in range(start, min(start + self.size, self.n)):
                buf[p] = col


class Embers(Effect):
    """Flickering glow in patches of red, green and white."""
    defaults = {
        'colours': ColourList('red, green, softwhite'),
        'patch': 4,              # pixels per colour patch
        'flicker': 1.5,          # brightness changes per pixel per second
        'min_level': 0.15,       # 0-1, dimmest a pixel flickers to
        'max_level': 1.0,        # 0-1, brightest a pixel flickers to
        'smoothing': 0.15,       # 0-1 per frame, how quickly pixels follow; lower is gentler
    }

    def __init__(self, n):
        super().__init__(n)
        self.heat = [random.uniform(0.2, 0.6) for _ in range(n)]
        self.target = list(self.heat)
        # Give each patch a colour, never the same as the patch before it
        patch = max(1, self.patch)
        self.pixel_colour = []
        prev = None
        for _ in range(0, n, patch):
            choices = [c for c in self.colours if c != prev] or self.colours
            c = random.choice(choices)
            self.pixel_colour.extend([c] * patch)
            prev = c

    def step(self, buf, t):
        heat, target, cols = self.heat, self.target, self.pixel_colour
        lo, hi = self.min_level, max(self.min_level, self.max_level)
        smooth = min(1.0, self.smoothing)
        for _ in range(spawn_count(self.flicker * self.n)):
            target[random.randrange(self.n)] = random.uniform(lo, hi)
        for i in range(self.n):
            heat[i] += (target[i] - heat[i]) * smooth
            buf[i] = scale(cols[i], min(1.0, heat[i] * heat[i]))


class Bursts(Effect):
    """Firework bursts that spread outwards in festive colours and fade."""
    defaults = {
        'colours': ColourList(ALL_COLOURS),
        'rate': 6.0,         # new bursts per second
        'life': 2.0,         # seconds a burst lasts
        'speed': 25.0,       # pixels per second the ring expands
        'width': 4.0,        # ring thickness in pixels
        'afterglow': 0.25,   # 0-1, glow left inside the ring
    }

    def __init__(self, n):
        super().__init__(n)
        self.bursts = []  # (centre, start time, colour)

    def step(self, buf, t):
        for _ in range(spawn_count(self.rate)):
            self.bursts.append((random.randrange(self.n), t, random.choice(self.colours)))
        width = max(0.5, self.width)
        acc = [[0, 0, 0] for _ in range(self.n)]
        alive = []
        for centre, start, c in self.bursts:
            age = t - start
            if age >= self.life:
                continue
            alive.append((centre, start, c))
            r = age * self.speed
            fade = (1 - age / self.life) ** 2
            lo = max(0, int(centre - r - width))
            hi = min(self.n, int(centre + r + width) + 1)
            for p in range(lo, hi):
                d = abs(p - centre)
                b = max(0.0, 1 - abs(d - r) / width)
                b = max(b, self.afterglow * (1 - d / (r + 1)))
                b *= fade
                if b > 0:
                    a = acc[p]
                    a[0] += c[0] * b
                    a[1] += c[1] * b
                    a[2] += c[2] * b
        self.bursts = alive
        for i, a in enumerate(acc):
            buf[i] = (min(255, int(a[0])), min(255, int(a[1])), min(255, int(a[2])))


EFFECTS = {
    'twinkle': Twinkle,
    'candycane': CandyCane,
    'glitter': Glitter,
    'blobs': Blobs,
    'bulbs': Bulbs,
    'embers': Embers,
    'bursts': Bursts,
}


# ---------------------------------------------------------------------------
# Choosing effects
# ---------------------------------------------------------------------------

DEFAULT_WEIGHT = 10


def load_weights(config):
    """Read the [effects] section of leds.ini: name = relative weight.

    Weights are relative, not percentages: an effect at 20 comes up twice as
    often as one at 10. 0 turns an effect off. Effects not listed get 10.
    """
    weights = {name: DEFAULT_WEIGHT for name in EFFECTS}
    if config.has_section('effects'):
        for name, value in config['effects'].items():
            if name not in EFFECTS:
                print(f"leds.ini [effects]: unknown effect '{name}' ignored")
                continue
            try:
                w = float(value)
            except ValueError:
                print(f"leds.ini [effects]: {name}={value} is not a number, using {DEFAULT_WEIGHT}")
                continue
            if w < 0:
                print(f"leds.ini [effects]: {name}={value} is negative, using 0")
                w = 0
            weights[name] = w
    if not any(w > 0 for w in weights.values()):
        print("leds.ini [effects]: every effect has weight 0, using all effects equally")
        weights = {name: DEFAULT_WEIGHT for name in EFFECTS}
    return weights


def load_durations(config, minutes):
    """Read the [time] section of leds.ini: name = percentage of the normal length.

    100 is the normal length, 50 is half as long, 200 is twice as long.
    Effects not listed run for 100%. Returns seconds per effect.
    """
    percents = {name: 100.0 for name in EFFECTS}
    if config.has_section('time'):
        for name, value in config['time'].items():
            if name not in EFFECTS:
                print(f"leds.ini [time]: unknown effect '{name}' ignored")
                continue
            try:
                pct = float(value)
            except ValueError:
                print(f"leds.ini [time]: {name}={value} is not a number, using 100")
                continue
            if pct <= 0:
                print(f"leds.ini [time]: {name}={value} must be above 0, using 100")
                continue
            percents[name] = pct
    return {name: minutes * 60 * pct / 100 for name, pct in percents.items()}


def pick_effect(weights, previous):
    """Weighted random choice that avoids playing the same effect twice in a row."""
    names = [n for n, w in weights.items() if w > 0 and n != previous]
    if not names:  # only one effect enabled
        return previous
    return random.choices(names, [weights[n] for n in names])[0]


# ---------------------------------------------------------------------------
# Restart on change
# ---------------------------------------------------------------------------

class FilesChanged(Exception):
    pass


def file_stamps():
    stamps = {}
    for path in WATCHED:
        try:
            st = os.stat(path)
            stamps[path] = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamps[path] = None
    return stamps


class ChangeWatcher:
    def __init__(self):
        self.stamps = file_stamps()
        self.next_check = time.monotonic() + CHECK_SECONDS

    def check(self):
        now = time.monotonic()
        if now < self.next_check:
            return
        self.next_check = now + CHECK_SECONDS
        current = file_stamps()
        if current != self.stamps:
            changed = [os.path.basename(p) for p in WATCHED if current[p] != self.stamps[p]]
            raise FilesChanged(', '.join(changed))


# ---------------------------------------------------------------------------
# Driving the strip
# ---------------------------------------------------------------------------

def render(strip, buf, f=1.0):
    for i, c in enumerate(buf):
        if f < 1.0:
            c = scale(c, f)
        strip.setPixelColor(i, Color(c[0], c[1], c[2]))
    strip.show()


def fade_out(strip):
    """Fade whatever is on the strip now down to black."""
    snap = []
    for i in range(strip.numPixels()):
        v = strip.getPixelColor(i)
        snap.append(((v >> 16) & 0xff, (v >> 8) & 0xff, v & 0xff))
    frames = max(1, int(FADE_SECONDS * FPS))
    for k in range(frames, -1, -1):
        render(strip, snap, k / frames)
        time.sleep(1.0 / FPS)


def blank(strip):
    for i in range(strip.numPixels()):
        strip.setPixelColor(i, 0)
    strip.show()


def run_effect(strip, eff, seconds, watcher):
    buf = [BLACK] * strip.numPixels()
    start = time.monotonic()
    frame_time = 1.0 / FPS
    while True:
        t0 = time.monotonic()
        t = t0 - start
        if seconds and t >= seconds:
            return
        watcher.check()
        eff.step(buf, t)
        render(strip, buf, min(1.0, t / FADE_SECONDS) if FADE_SECONDS > 0 else 1.0)
        delay = frame_time - (time.monotonic() - t0)
        if delay > 0:
            time.sleep(delay)


def load_config():
    config = configparser.ConfigParser(inline_comment_prefixes=('#', ';'))
    config.read(INI)
    load_general(config)
    load_palette(config)
    for name, cls in EFFECTS.items():
        configure_effect(name, cls, config)
    return config


def main():
    ap = argparse.ArgumentParser(description='Christmas effects for a ws281x strip')
    ap.add_argument('--brightness', type=int, help='0-255, overrides [leds] brightness in leds.ini')
    ap.add_argument('--minutes', type=float, help='normal minutes per effect, overrides [general] minutes')
    ap.add_argument('--effect', choices=sorted(EFFECTS), help='run only this effect')
    ap.add_argument('--list', action='store_true', help='list effects and exit')
    args = ap.parse_args()

    if os.geteuid() != 0:
        sys.exit("This must be run as root. Run all these commands as root, "
                 "using 'sudo -i' to switch to root.")

    if args.list:
        for name in EFFECTS:
            print(f"{name:10s} {EFFECTS[name].__doc__}")
        return

    config = load_config()
    minutes = args.minutes if args.minutes is not None else MINUTES
    leds = config['leds']
    brightness = args.brightness if args.brightness is not None else int(leds['brightness'])
    strip = PixelStrip(int(leds['count']), int(leds['pin']), int(leds['freq']),
                       int(leds['dma']), False, brightness, 0)
    strip.begin()
    n = strip.numPixels()

    print('Press Ctrl-C to quit.')
    watcher = ChangeWatcher()
    try:
        if args.effect:
            print(f"Effect: {args.effect}")
            run_effect(strip, EFFECTS[args.effect](n), 0, watcher)
        weights = load_weights(config)
        total = sum(weights.values())
        print('Effect chances: ' + ', '.join(
            f"{name} {100 * w / total:.0f}%" for name, w in weights.items()))
        durations = load_durations(config, minutes)
        print('Effect lengths: ' + ', '.join(
            f"{name} {durations[name] / 60:g}m" for name in EFFECTS))
        name = None
        while True:
            name = pick_effect(weights, name)
            print(f"Effect: {name}")
            run_effect(strip, EFFECTS[name](n), durations[name], watcher)
            fade_out(strip)
    except FilesChanged as e:
        print(f"Changed: {e} - exiting so it can be restarted", flush=True)
        fade_out(strip)
        blank(strip)
    except KeyboardInterrupt:
        blank(strip)
        time.sleep(0.1)


if __name__ == '__main__':
    main()
