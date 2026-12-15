"""An epic, 2016-YouTube-style sign-off for the clipping account, made entirely here: the picture
is drawn frame by frame with Pillow and numpy and the sound is synthesized with numpy, so nothing
in it is a template or a song someone else owns.

    render_epic_outro(bg_png, out_mp4, handle="@tantfa", tagline="...", font_path=..., ...)

Timeline (default 4.5 s at 30 fps), the way intro/outro templates looked in 2016:
  0.00  warp-speed star streaks rush out of the last frame while a riser builds and the picture
        pushes in
  0.70  THE DROP: white flash, double shockwave ring, screen shake, an air-horn blast, the 3D
        handle slams in with an anamorphic light streak, a lens-flare sweep and a burst of sparks;
        light rays spin behind it and a wobble-bass beat starts
  1.05  "THANKS FOR WATCHING" slides in over the handle, with RGB-split glitch hits on the beat
  1.60  a red FOLLOW button pops in, then the tagline
  1.85  a mouse cursor glides in and clicks FOLLOW (-> FOLLOWING), moves over and hits the bell,
        which rings with a ding
  end   the whole frame glitches out (RGB split, sliced rows, static) into black
"""
import math, os, subprocess, wave

W, H, FPS = 1080, 1920, 30
SR = 44100
T_HIT = 0.70          # the drop
T_KICK = 1.05         # THANKS FOR WATCHING
T_BTN = 1.60          # FOLLOW button pops
T_CUR = 1.85          # cursor starts moving
T_CLICK = 2.35        # cursor clicks FOLLOW
T_BELL_IN = 2.45      # bell pops next to the button
T_BELL = 2.85         # cursor hits the bell
GLITCH_OUT = 0.45     # seconds of glitch-out at the end


def _glitch_times(secs):
    """Short RGB-split hits on the beat after the drop (frames where the picture tears)."""
    beat = 60 / 140
    hits = [T_HIT + 2 * beat, T_HIT + 4 * beat + beat / 2, T_HIT + 7 * beat]
    return [h for h in hits if h < secs - GLITCH_OUT - 0.1]


# ---------- sound ----------

def _drop_audio(secs, path):
    import numpy as np
    n = int(secs * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    rng = np.random.default_rng(7)
    # riser: noise and a sweep climbing into the drop, with a reversed-cymbal swell
    r = t < T_HIT
    ramp = np.clip(t / T_HIT, 0, 1) ** 2
    sweep = np.sin(2 * np.pi * (180 * t + 1400 * t * t / (2 * T_HIT)))
    out += r * ramp * (0.30 * rng.standard_normal(n) + 0.35 * sweep)
    # impact: sub boom with a pitch drop and a noise crash
    th = np.clip(t - T_HIT, 0, None)
    on = t >= T_HIT
    out += on * 1.0 * np.sin(2 * np.pi * (38 * th + 12 * (1 - np.exp(-9 * th)))) * np.exp(-2.6 * th)
    out += on * 0.5 * rng.standard_normal(n) * np.exp(-9 * th)
    # air-horn blast on the drop: a detuned saw chord with a fast tremolo (the 2016 meme sound)
    hl = 0.42
    hm = on * (th < hl)
    horn = np.zeros(n)
    for f in (466.0, 470.0, 587.0, 698.0):
        for k in range(1, 9):
            horn += np.sin(2 * np.pi * f * k * th) / k
    env = np.clip(th / 0.015, 0, 1) * np.clip((hl - th) / 0.06, 0, 1)
    out += hm * 0.12 * np.tanh(1.5 * horn) * env * (0.8 + 0.2 * np.sin(2 * np.pi * 28 * th))
    # beat at 140 bpm from the drop: kick on every beat, snare on 2 and 4, hats on the off-beats
    beat = 60 / 140
    end_beat = secs - GLITCH_OUT
    k = 0
    while T_HIT + k * beat < end_beat:
        t0 = T_HIT + k * beat
        tk = np.clip(t - t0, 0, None)
        m = t >= t0
        if k > 0:
            out += m * 0.85 * np.sin(2 * np.pi * (50 * tk + 12 * (1 - np.exp(-30 * tk)))) * np.exp(-9 * tk)
        if k % 2 == 1:
            out += m * (0.38 * rng.standard_normal(n) * np.exp(-18 * tk) + 0.25 * np.sin(2 * np.pi * 190 * tk) * np.exp(-20 * tk))
        to = t0 + beat / 2
        tt = np.clip(t - to, 0, None)
        out += (t >= to) * (t < end_beat) * 0.12 * np.diff(np.concatenate([[0], rng.standard_normal(n)])) * np.exp(-60 * tt)
        k += 1
    # wobble bass: a saw whose brightness swings with an LFO (the 2016 dubstep sound)
    f0 = 55.0
    lfo = 0.5 - 0.5 * np.cos(2 * np.pi * (140 / 60 * 1.5) * th)
    cutoff = 90 + 1500 * lfo
    bass = np.zeros(n)
    for h in range(1, 28):
        g = np.clip(1.4 - (h * f0) / cutoff, 0, 1)
        bass += g * np.sin(2 * np.pi * h * f0 * th) / h
    out += on * (t < end_beat) * 0.32 * np.tanh(1.6 * bass) * np.clip(th / 0.05, 0, 1)
    # whoosh as THANKS FOR WATCHING slides in
    tw = t - (T_KICK - 0.12)
    wm = (tw >= 0) * (tw < 0.3)
    out += wm * 0.25 * np.convolve(rng.standard_normal(n), np.ones(8) / 8, "same") * np.sin(np.pi * np.clip(tw / 0.3, 0, 1))
    # mouse clicks on FOLLOW and on the bell
    for tc in (T_CLICK, T_BELL):
        out += (t >= tc) * 0.5 * rng.standard_normal(n) * np.exp(-90 * np.clip(t - tc, 0, None))
    # bell ding: two bright partials with a little shimmer
    tb = np.clip(t - T_BELL, 0, None)
    bm = t >= T_BELL
    out += bm * 0.35 * (np.sin(2 * np.pi * 1568 * tb) + 0.6 * np.sin(2 * np.pi * 2349 * tb + 0.4 * np.sin(2 * np.pi * 6 * tb))
                        + 0.3 * np.sin(2 * np.pi * 3136 * tb)) * np.exp(-4.5 * tb)
    # glitch-out: stuttered, bit-crushed chunks of the beat, then static
    gs = secs - GLITCH_OUT
    gm = t >= gs
    if gm.any():
        seg = int(0.045 * SR)
        src = out[int((gs - 0.18) * SR):int((gs - 0.18) * SR) + seg].copy()
        crushed = np.round(src * 6) / 6
        tail = np.tile(crushed, int(math.ceil((n - int(gs * SR)) / max(1, seg))) + 1)[: n - int(gs * SR)]
        gate = (np.floor((t[gm] - gs) / 0.045) % 2 == 0)
        out[gm] = 0.9 * tail * gate + 0.18 * rng.standard_normal(gm.sum()) * np.clip((t[gm] - gs) / GLITCH_OUT, 0, 1)
    # fade out and level
    out *= np.clip((secs - t) / 0.12, 0, 1)
    out = np.tanh(1.25 * out)
    out = out / max(1e-6, np.abs(out).max()) * 0.88
    pcm = (np.stack([out, out], axis=1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ---------- picture ----------

def _font(path, size):
    from PIL import ImageFont
    return ImageFont.truetype(path, size) if path and os.path.exists(path) else ImageFont.load_default(size=size)


def _text_3d(text, font, face_top, face_bottom, side, glow):
    """Bold extruded text: a dark side extrusion, a gradient front face, an outline and a glow."""
    from PIL import Image, ImageDraw, ImageFilter, ImageChops
    depth = max(8, font.size // 10)
    pad = depth + 60
    l, tp, r, b = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=font, stroke_width=6)
    w, h = r - l + 2 * pad, b - tp + 2 * pad
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((pad - l, pad - tp), text, font=font, fill=255, stroke_width=6, stroke_fill=255)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    g = Image.new("RGBA", (w, h), glow + (0,))
    g.putalpha(mask.filter(ImageFilter.GaussianBlur(26)).point(lambda v: min(255, v * 2)))
    img.alpha_composite(g)
    for i in range(depth, 0, -1):
        shade = tuple(int(c * (0.55 + 0.45 * (1 - i / depth))) for c in side)
        layer = Image.new("RGBA", (w, h), shade + (255,))
        layer.putalpha(ImageChops.offset(mask, i, i))
        img.alpha_composite(layer)
    outline = Image.new("RGBA", (w, h), (10, 10, 25, 255))
    outline.putalpha(mask)
    img.alpha_composite(outline)
    inner = Image.new("L", (w, h), 0)
    ImageDraw.Draw(inner).text((pad - l, pad - tp), text, font=font, fill=255)
    grad = Image.new("RGBA", (w, h))
    gd = ImageDraw.Draw(grad)
    for y in range(h):
        a = y / max(1, h - 1)
        gd.line([(0, y), (w, y)], fill=tuple(int(face_top[i] * (1 - a) + face_bottom[i] * a) for i in range(3)) + (255,))
    grad.putalpha(inner)
    img.alpha_composite(grad)
    shine = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    sm = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sm).rectangle([0, 0, w, int(h * 0.47)], fill=80)
    shine.putalpha(ImageChops.multiply(sm, inner))
    img.alpha_composite(shine)
    return img


def _rays(size, n=18, color=(80, 200, 255), alpha=60):
    from PIL import Image, ImageDraw, ImageFilter
    s = size
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = s / 2
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = a0 + math.pi / n * 0.55
        d.polygon([(c, c), (c + s * math.cos(a0), c + s * math.sin(a0)), (c + s * math.cos(a1), c + s * math.sin(a1))],
                  fill=color + (alpha,))
    return im.filter(ImageFilter.GaussianBlur(6))


def _button(font, following):
    from PIL import Image, ImageDraw
    label = "FOLLOWING" if following else "FOLLOW"
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    tw = d0.textlength(label, font=font)
    w, h = int(tw + 200), int(font.size * 2.1)
    im = Image.new("RGBA", (w + 20, h + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([8, 12, w + 8, h + 12], radius=18, fill=(0, 0, 0, 140))
    d.rounded_rectangle([0, 0, w, h], radius=18, fill=(110, 110, 110, 255) if following else (230, 33, 23, 255))
    cx, cy, r = 70, h // 2, font.size * 0.42
    if following:
        d.line([(cx - r, cy), (cx - r * 0.25, cy + r * 0.7), (cx + r, cy - r * 0.7)], fill="white", width=10)
    else:
        d.line([(cx - r, cy), (cx + r, cy)], fill="white", width=11)
        d.line([(cx, cy - r), (cx, cy + r)], fill="white", width=11)
    d.text((120 + tw / 2, h / 2), label, font=font, fill="white", anchor="mm")
    return im


def _bell(size, lit):
    """The notification bell on a round badge, drawn big and scaled down for smooth edges."""
    from PIL import Image, ImageDraw
    s = size * 4
    im = Image.new("RGBA", (s + 40, s + 48), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([16, 28, s + 16, s + 28], fill=(0, 0, 0, 140))
    d.ellipse([0, 0, s, s], fill=(255, 200, 30, 255) if lit else (70, 70, 80, 255))
    c, u = s / 2, s / 100
    ink = (40, 30, 10, 255) if lit else (255, 255, 255, 255)
    d.ellipse([c - 6 * u, 16 * u, c + 6 * u, 28 * u], fill=ink)                      # top knob
    d.pieslice([c - 24 * u, 22 * u, c + 24 * u, 70 * u], 180, 360, fill=ink)       # dome
    d.polygon([(c - 24 * u, 46 * u), (c + 24 * u, 46 * u), (c + 32 * u, 70 * u), (c - 32 * u, 70 * u)], fill=ink)
    d.rounded_rectangle([c - 36 * u, 66 * u, c + 36 * u, 74 * u], radius=4 * u, fill=ink)
    d.ellipse([c - 9 * u, 72 * u, c + 9 * u, 86 * u], fill=ink)                      # clapper
    return im.resize((im.width // 4, im.height // 4), Image.LANCZOS)


def _cursor(scale=3.2):
    """The classic white arrow pointer with a black outline."""
    from PIL import Image, ImageDraw
    pts = [(0, 0), (0, 34), (8, 27), (14, 41), (21, 38), (15, 25), (26, 25)]
    k = scale * 4
    im = Image.new("RGBA", (int(30 * k), int(46 * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = [(x * k + 2 * k, y * k + 2 * k) for x, y in pts]
    d.polygon(p, fill=(0, 0, 0, 255))
    inner = [(x * k + 2 * k, y * k + 2 * k) for x, y in [(1.6, 3.8), (1.6, 30.2), (8.6, 24.2), (14.6, 38.2),
                                                         (19.0, 36.4), (13.0, 23.4), (22.4, 23.4)]]
    d.polygon(inner, fill=(255, 255, 255, 255))
    return im.resize((im.width // 4, im.height // 4), Image.LANCZOS)


def _ease_back(x):
    x = min(max(x, 0.0), 1.0)
    c = 2.2
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def _ease_out(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def _rgb_split(arr, amt, rng, slices=0, slice_amp=0):
    """Chromatic-aberration glitch: red and blue pulled apart, optional torn horizontal slices."""
    import numpy as np
    out = arr.copy()
    if amt:
        out[:, :, 0] = np.roll(arr[:, :, 0], amt, axis=1)
        out[:, :, 2] = np.roll(arr[:, :, 2], -amt, axis=1)
    for _ in range(slices):
        y0 = int(rng.integers(0, H - 40))
        hgt = int(rng.integers(12, 120))
        out[y0:y0 + hgt] = np.roll(out[y0:y0 + hgt], int(rng.integers(-slice_amp, slice_amp + 1)), axis=1)
    return out


def render_epic_outro(bg_png, out_mp4, handle="@yourhandle", tagline="", kicker="THANKS FOR WATCHING",
                      font_path=None, tagline_png=None, secs=4.5):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageEnhance
    secs = max(3.6, float(secs))
    tmp_wav = out_mp4 + ".wav"
    _drop_audio(secs, tmp_wav)
    hw, hh = W // 2, H // 2               # background effects are drawn at half size, then scaled up
    bg = Image.open(bg_png).convert("RGB")
    bg = bg.resize((hw, int(bg.height * hw / bg.width))) if bg.width != hw else bg
    bg = bg.crop((0, max(0, (bg.height - hh) // 2), hw, max(0, (bg.height - hh) // 2) + hh)).resize((hw, hh))
    sharp_bg = ImageEnhance.Brightness(bg).enhance(0.7)
    bg = ImageEnhance.Brightness(bg.filter(ImageFilter.GaussianBlur(14))).enhance(0.32)
    vign = Image.new("L", (hw, hh), 0)
    ImageDraw.Draw(vign).ellipse([-hw * 0.3, -hh * 0.1, hw * 1.3, hh * 1.1], fill=255)
    vign = vign.filter(ImageFilter.GaussianBlur(80))
    base = Image.composite(bg, Image.new("RGB", (hw, hh), (4, 6, 20)), vign).convert("RGBA")
    rays_a = _rays(int(hh * 1.5), 18, (80, 200, 255), 60)
    rays_b = _rays(int(hh * 1.5), 12, (180, 90, 255), 40)
    big = _font(font_path, 180)
    while ImageDraw.Draw(Image.new("L", (1, 1))).textlength(handle.upper(), font=big) > W - 150 and big.size > 70:
        big = _font(font_path, big.size - 8)
    title = _text_3d(handle.upper(), big, (255, 255, 255), (120, 220, 255), (20, 60, 160), (0, 170, 255))
    kick_img = _text_3d(kicker.upper(), _font(font_path, 60), (255, 240, 170), (255, 190, 40), (120, 60, 0), (255, 170, 0)) if kicker else None
    bfont = _font(font_path, 64)
    btn = [_button(bfont, False), _button(bfont, True)]
    bell = [_bell(int(btn[0].height * 0.95), False), _bell(int(btn[0].height * 0.95), True)]
    cursor = _cursor()
    tag = Image.open(tagline_png).convert("RGBA") if tagline_png and os.path.exists(tagline_png) else None
    rng = np.random.default_rng(3)
    # sparks
    N = 180
    ang = rng.uniform(0, 2 * math.pi, N)
    spd = rng.uniform(250, 1000, N) / 2
    life = rng.uniform(0.7, 1.8, N)
    hue = rng.integers(0, 3, N)
    cols = [(255, 230, 120), (120, 220, 255), (255, 255, 255)]
    # warp-speed stars
    S = 260
    s_ang = rng.uniform(0, 2 * math.pi, S)
    s_r0 = rng.uniform(4, 60, S)
    s_spd = rng.uniform(1.6, 3.4, S)
    cx, cy = hw / 2, hh * 0.42
    ty = int(H * 0.42)
    # button row: FOLLOW button and bell side by side, centred
    row_y = ty + title.height // 2 + 10
    gap = 34
    row_w = btn[1].width + gap + bell[0].width
    bx = (W - row_w) // 2
    bell_x = bx + btn[1].width + gap
    btn_c = (bx + btn[0].width * 0.62, row_y + btn[0].height * 0.55)
    bell_c = (bell_x + bell[0].width * 0.45, row_y + bell[0].height * 0.5)
    glitches = _glitch_times(secs)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-", "-i", tmp_wav, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium",
           "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", out_mp4]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frames = int(secs * FPS)
    grng = np.random.default_rng(11)
    for f in range(frames):
        t = f / FPS
        th = t - T_HIT
        # background: the last frame pushes in and blurs into the dark backdrop before the drop
        if th < 0:
            k = t / T_HIT
            z = 1 + 0.25 * k * k
            zw, zh = int(hw * z), int(hh * z)
            mix = Image.blend(sharp_bg.resize((zw, zh)).crop(((zw - hw) // 2, (zh - hh) // 2, (zw - hw) // 2 + hw, (zh - hh) // 2 + hh)),
                              bg.resize((zw, zh)).crop(((zw - hw) // 2, (zh - hh) // 2, (zw - hw) // 2 + hw, (zh - hh) // 2 + hh)),
                              min(1.0, k * 1.3))
            fr = Image.composite(mix, Image.new("RGB", (hw, hh), (4, 6, 20)), vign).convert("RGBA")
        else:
            z = 1 + 0.06 * min(1.0, th / (secs - T_HIT))
            zw, zh = int(hw * z), int(hh * z)
            fr = base.resize((zw, zh)).crop(((zw - hw) // 2, (zh - hh) // 2, (zw - hw) // 2 + hw, (zh - hh) // 2 + hh))
        # two layers of light rays spinning opposite ways, brighter after the drop
        a = 0.25 + 0.75 * (1 if th >= 0 else max(0.0, t / T_HIT) ** 2)
        if th >= 0:
            a *= 1 + 0.8 * math.exp(-4 * th)
        for rays, spin in ((rays_a, -40), (rays_b, 28)):
            rot = rays.rotate(t * spin, resample=Image.BICUBIC)
            rot.putalpha(rot.getchannel("A").point(lambda v: int(min(255, v * a))))
            fr.alpha_composite(rot, (int(cx - rot.width / 2), int(cy - rot.height / 2)))
        # warp-speed star streaks, rushing out before the drop, drifting after it
        st = Image.new("RGBA", (hw, hh), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        tt = t if th < 0 else T_HIT + 0.25 * th
        for i in range(S):
            rr = (s_r0[i] * math.exp(s_spd[i] * tt * 1.6)) % (hh * 0.9)
            ln = rr * (0.35 if th < 0 else 0.08)
            x0, y0 = cx + math.cos(s_ang[i]) * rr, cy + math.sin(s_ang[i]) * rr
            x1, y1 = cx + math.cos(s_ang[i]) * (rr + ln), cy + math.sin(s_ang[i]) * (rr + ln)
            al = int(min(255, 60 + rr * 0.6)) if th < 0 else 110
            sd.line([(x0, y0), (x1, y1)], fill=(200, 230, 255, al), width=2)
        fr.alpha_composite(st)
        # shockwave rings on the drop
        if 0 <= th < 0.7:
            ring = Image.new("RGBA", (hw, hh), (0, 0, 0, 0))
            rd = ImageDraw.Draw(ring)
            for delay, col in ((0.0, (255, 255, 255)), (0.12, (120, 210, 255))):
                q = th - delay
                if q <= 0:
                    continue
                rad = 40 + 900 * _ease_out(q / 0.6)
                al = int(230 * max(0.0, 1 - q / 0.6))
                rd.ellipse([cx - rad, cy - rad * 0.9, cx + rad, cy + rad * 0.9], outline=col + (al,), width=10)
            fr.alpha_composite(ring.filter(ImageFilter.GaussianBlur(3)))
        # sparks
        if th >= 0:
            sp = Image.new("RGBA", (hw, hh), (0, 0, 0, 0))
            spd_ = ImageDraw.Draw(sp)
            for i in range(N):
                if th > life[i]:
                    continue
                k = th / life[i]
                x = cx + math.cos(ang[i]) * spd[i] * th * (1 - 0.35 * k)
                y = cy + math.sin(ang[i]) * spd[i] * th * (1 - 0.35 * k) + 120 * th * th
                rr = 5.0 * (1 - k) + 1.2
                spd_.ellipse([x - rr, y - rr, x + rr, y + rr], fill=cols[hue[i]] + (int(255 * (1 - k)),))
            fr.alpha_composite(sp.filter(ImageFilter.GaussianBlur(4)))
            fr.alpha_composite(sp)
        frame = fr.resize((W, H), Image.BILINEAR)
        # the handle slams in on the drop, then breathes with the beat
        if th >= -0.08:
            s = 2.8 - 1.8 * _ease_back((th + 0.08) / 0.22)
            if th > 0.4:
                ph = ((th) % (60 / 140)) / (60 / 140)
                s *= 1 + 0.035 * math.exp(-8 * ph)
            tw, tht = int(title.width * s), int(title.height * s)
            ti = title.resize((max(1, tw), max(1, tht)), Image.BILINEAR)
            if th < 0:
                ti.putalpha(ti.getchannel("A").point(lambda v: int(v * max(0.0, (th + 0.08) / 0.08))))
            frame.alpha_composite(ti, ((W - tw) // 2, ty - tht // 2))
        # THANKS FOR WATCHING slides in from the left with a bounce
        if kick_img is not None and t >= T_KICK - 0.12:
            kx = _ease_back((t - (T_KICK - 0.12)) / 0.3)
            x = int(-kick_img.width + (W - kick_img.width) / 2 * kx + kick_img.width * kx)
            frame.alpha_composite(kick_img, (x, ty - title.height // 2 - kick_img.height // 2 + 20))
        # anamorphic light streak and a lens flare sweeping across the title
        if 0 <= th <= 0.9:
            fl = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
            fd = ImageDraw.Draw(fl)
            st_a = int(255 * math.exp(-3.5 * th))
            fd.rectangle([0, 146, W, 154], fill=(170, 225, 255, st_a))
            fd.ellipse([W / 2 - 160, 110, W / 2 + 160, 190], fill=(255, 255, 255, int(st_a * 0.8)))
            fx = int(-300 + (W + 600) * (th / 0.9))
            fd.ellipse([fx - 520, 140, fx + 520, 160], fill=(190, 230, 255, 160))
            fd.ellipse([fx - 70, 80, fx + 70, 220], fill=(255, 255, 255, 150))
            fd.ellipse([W - fx - 30, 125, W - fx + 30, 185], fill=(120, 200, 255, 90))
            fd.ellipse([W - fx * 0.6 - 18, 135, W - fx * 0.6 + 18, 171], fill=(255, 160, 220, 80))
            frame.alpha_composite(fl.filter(ImageFilter.GaussianBlur(10)), (0, ty - 150))
        # FOLLOW button (-> FOLLOWING on the click) and the bell
        if t >= T_BTN:
            b = btn[1] if t >= T_CLICK else btn[0]
            k = _ease_back((t - T_BTN) / 0.25)
            if t >= T_CLICK:
                k *= 1 - 0.1 * math.exp(-12 * (t - T_CLICK)) * math.cos(30 * (t - T_CLICK))
            bw, bh = int(b.width * k), int(b.height * k)
            if bw > 4 and bh > 4:
                frame.alpha_composite(b.resize((bw, bh)), (bx + (b.width - bw) // 2, row_y + (b.height - bh) // 2))
            if t >= T_CLICK and t < T_CLICK + 0.4:
                q = (t - T_CLICK) / 0.4
                rp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                rr = 20 + 120 * q
                ImageDraw.Draw(rp).ellipse([btn_c[0] - rr, btn_c[1] - rr, btn_c[0] + rr, btn_c[1] + rr],
                                           outline=(255, 255, 255, int(200 * (1 - q))), width=6)
                frame.alpha_composite(rp)
        if t >= T_BELL_IN:
            bimg = bell[1] if t >= T_BELL else bell[0]
            k = _ease_back((t - T_BELL_IN) / 0.25)
            ang_ = 0.0
            if t >= T_BELL:
                q = t - T_BELL
                ang_ = 28 * math.exp(-3.2 * q) * math.sin(22 * q)
            bi = bimg.rotate(ang_, resample=Image.BICUBIC, center=(bimg.width / 2, bimg.height * 0.2))
            bw, bh = int(bi.width * k), int(bi.height * k)
            if bw > 4 and bh > 4:
                frame.alpha_composite(bi.resize((bw, bh)), (bell_x + (bi.width - bw) // 2, row_y + (bi.height - bh) // 2))
            if t >= T_BELL and t < T_BELL + 0.5:
                q = (t - T_BELL) / 0.5
                rp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                rd = ImageDraw.Draw(rp)
                for j in range(3):
                    rr = 50 + 60 * q + j * 24
                    rd.arc([bell_c[0] - rr, bell_c[1] - rr, bell_c[0] + rr, bell_c[1] + rr], 200, 340,
                           fill=(255, 220, 60, int(230 * (1 - q))), width=6)
                frame.alpha_composite(rp)
        if tag is not None and t >= T_BTN + 0.3:
            al = min(1.0, (t - T_BTN - 0.3) / 0.2)
            tg = tag.copy()
            tg.putalpha(tg.getchannel("A").point(lambda v: int(v * al)))
            frame.alpha_composite(tg, (0, row_y + btn[0].height + 50 + int(20 * (1 - al))))
        # the cursor: glides in from the bottom right, clicks FOLLOW, then hits the bell
        if T_CUR <= t < secs - GLITCH_OUT:
            start = (W + 40, H * 0.78)
            if t < T_CLICK:
                q = _ease_out((t - T_CUR) / (T_CLICK - T_CUR - 0.05))
                px, py = start[0] + (btn_c[0] - start[0]) * q, start[1] + (btn_c[1] - start[1]) * q
            elif t < T_BELL:
                q = _ease_out((t - T_CLICK - 0.12) / (T_BELL - T_CLICK - 0.17))
                px, py = btn_c[0] + (bell_c[0] - btn_c[0]) * q, btn_c[1] + (bell_c[1] - btn_c[1]) * q
            else:
                q = _ease_out((t - T_BELL - 0.25) / 0.5)
                px, py = bell_c[0] + 90 * q, bell_c[1] + 140 * q
            press = any(0 <= t - tc < 0.1 for tc in (T_CLICK, T_BELL))
            cimg = cursor.resize((int(cursor.width * 0.85), int(cursor.height * 0.85))) if press else cursor
            frame.alpha_composite(cimg, (int(px), int(py)))
        # white flash and screen shake on the drop
        if 0 <= th < 0.28:
            frame.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, int(235 * (1 - th / 0.28) ** 2))))
        arr = np.asarray(frame.convert("RGB"))
        if 0 <= th < 0.35:
            amp = 30 * (1 - th / 0.35)
            dx, dy = int(amp * math.sin(th * 95)), int(amp * math.cos(th * 77))
            arr = np.roll(np.roll(arr, dy, axis=0), dx, axis=1)
            arr = _rgb_split(arr, int(14 * (1 - th / 0.35)), grng)
        # glitch hits on the beat
        for g in glitches:
            if 0 <= t - g < 2 / FPS:
                arr = _rgb_split(arr, 18, grng, slices=6, slice_amp=60)
        # glitch-out into black
        ge = t - (secs - GLITCH_OUT)
        if ge >= 0:
            q = ge / GLITCH_OUT
            arr = _rgb_split(arr, int(10 + 40 * q), grng, slices=int(6 + 14 * q), slice_amp=int(60 + 200 * q))
            noise = grng.integers(0, 255, (H // 8, W // 8, 1), dtype=np.uint8).repeat(8, 0).repeat(8, 1)
            arr = (arr * (1 - q) * (0.6 if (f % 2) else 1.0) + noise * 0.35 * q).clip(0, 255).astype(np.uint8)
            if q > 0.8:
                arr = (arr * (1 - (q - 0.8) / 0.2)).astype(np.uint8)
        p.stdin.write(np.ascontiguousarray(arr, dtype=np.uint8).tobytes())
    p.stdin.close()
    p.wait()
    os.remove(tmp_wav)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed on the outro")
