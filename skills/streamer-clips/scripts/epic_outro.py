"""An epic, 2016-YouTube-style sign-off for the clipping account, made entirely here: the picture
is drawn frame by frame with Pillow and the drop is synthesized with numpy, so nothing in it is
a template or a song someone else owns.

    render_epic_outro(bg_png, out_mp4, handle="@tantfa", tagline="...", font_path=..., ...)

Timeline (3 s at 30 fps): a riser while light rays spin up, the 3D handle slams in on the drop
with a white flash, a screen shake, a lens-flare sweep and a burst of sparks, then a red FOLLOW
button pops in and clicks to FOLLOWING while a wobble-bass beat plays out.
"""
import math, os, subprocess, wave

W, H, FPS = 1080, 1920, 30
SR = 44100
T_HIT = 0.45          # the drop


# ---------- sound ----------

def _drop_audio(secs, path):
    import numpy as np
    n = int(secs * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    rng = np.random.default_rng(7)
    # riser: noise and a sweep climbing into the drop
    r = t < T_HIT
    ramp = np.clip(t / T_HIT, 0, 1) ** 2
    sweep = np.sin(2 * np.pi * (200 * t + 1100 * t * t / (2 * T_HIT)))
    out += r * ramp * (0.25 * rng.standard_normal(n) + 0.35 * sweep)
    # impact: sub boom with a pitch drop and a noise crash
    th = np.clip(t - T_HIT, 0, None)
    on = t >= T_HIT
    out += on * 0.95 * np.sin(2 * np.pi * (40 * th + 10 * (1 - np.exp(-9 * th)))) * np.exp(-3.0 * th)
    out += on * 0.45 * rng.standard_normal(n) * np.exp(-11 * th)
    # beat at 140 bpm from the drop: kick on every beat, snare on 2 and 4
    beat = 60 / 140
    k = 0
    while T_HIT + k * beat < secs:
        t0 = T_HIT + k * beat
        tk = np.clip(t - t0, 0, None)
        m = t >= t0
        if k > 0:
            out += m * 0.8 * np.sin(2 * np.pi * (50 * tk + 12 * (1 - np.exp(-30 * tk)))) * np.exp(-9 * tk)
        if k % 2 == 1:
            out += m * (0.35 * rng.standard_normal(n) * np.exp(-18 * tk) + 0.25 * np.sin(2 * np.pi * 190 * tk) * np.exp(-20 * tk))
        k += 1
    # wobble bass: a saw whose brightness swings with an LFO (the 2016 dubstep sound)
    f0 = 55.0
    lfo = 0.5 - 0.5 * np.cos(2 * np.pi * (140 / 60 * 1.5) * th)
    cutoff = 90 + 1400 * lfo
    bass = np.zeros(n)
    for h in range(1, 28):
        g = np.clip(1.4 - (h * f0) / cutoff, 0, 1)
        bass += g * np.sin(2 * np.pi * h * f0 * th) / h
    out += on * 0.32 * np.tanh(1.6 * bass) * np.clip(th / 0.05, 0, 1)
    # the button click
    tc = 2.0
    out += (t >= tc) * 0.4 * rng.standard_normal(n) * np.exp(-80 * np.clip(t - tc, 0, None))
    # fade out and level
    out *= np.clip((secs - t) / 0.35, 0, 1)
    out = np.tanh(1.2 * out)
    out = out / max(1e-6, np.abs(out).max()) * 0.85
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
    depth = max(8, font.size // 12)
    pad = depth + 60
    l, tp, r, b = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=font, stroke_width=6)
    w, h = r - l + 2 * pad, b - tp + 2 * pad
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((pad - l, pad - tp), text, font=font, fill=255, stroke_width=6, stroke_fill=255)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    g = Image.new("RGBA", (w, h), glow + (0,))
    g.putalpha(mask.filter(ImageFilter.GaussianBlur(22)).point(lambda v: min(255, v * 2)))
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
    ImageDraw.Draw(sm).rectangle([0, 0, w, int(h * 0.47)], fill=70)
    shine.putalpha(ImageChops.multiply(sm, inner))
    img.alpha_composite(shine)
    return img


def _rays(size, n=18, color=(80, 200, 255)):
    from PIL import Image, ImageDraw, ImageFilter
    s = size
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = s / 2
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = a0 + math.pi / n * 0.55
        d.polygon([(c, c), (c + s * math.cos(a0), c + s * math.sin(a0)), (c + s * math.cos(a1), c + s * math.sin(a1))],
                  fill=color + (60,))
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
    # icon: a plus, or a check once followed
    cx, cy, r = 70, h // 2, font.size * 0.42
    if following:
        d.line([(cx - r, cy), (cx - r * 0.25, cy + r * 0.7), (cx + r, cy - r * 0.7)], fill="white", width=10)
    else:
        d.line([(cx - r, cy), (cx + r, cy)], fill="white", width=11)
        d.line([(cx, cy - r), (cx, cy + r)], fill="white", width=11)
    d.text((120 + tw / 2, h / 2), label, font=font, fill="white", anchor="mm")
    return im


def _ease_back(x):
    x = min(max(x, 0.0), 1.0)
    c = 2.2
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def render_epic_outro(bg_png, out_mp4, handle="@yourhandle", tagline="", kicker="THANKS FOR WATCHING",
                      font_path=None, tagline_png=None, secs=3.0):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageEnhance
    tmp_wav = out_mp4 + ".wav"
    _drop_audio(secs, tmp_wav)
    hw, hh = W // 2, H // 2               # effects are drawn at half size, then scaled up
    bg = Image.open(bg_png).convert("RGB")
    bg = bg.resize((hw, int(bg.height * hw / bg.width))) if bg.width != hw else bg
    bg = bg.crop((0, max(0, (bg.height - hh) // 2), hw, max(0, (bg.height - hh) // 2) + hh)).resize((hw, hh))
    bg = ImageEnhance.Brightness(bg.filter(ImageFilter.GaussianBlur(14))).enhance(0.35)
    vign = Image.new("L", (hw, hh), 0)
    ImageDraw.Draw(vign).ellipse([-hw * 0.3, -hh * 0.1, hw * 1.3, hh * 1.1], fill=255)
    vign = vign.filter(ImageFilter.GaussianBlur(80))
    base = Image.composite(bg, Image.new("RGB", (hw, hh), (4, 6, 20)), vign).convert("RGBA")
    rays = _rays(int(hh * 1.5))
    big = _font(font_path, 170)
    while ImageDraw.Draw(Image.new("L", (1, 1))).textlength(handle.upper(), font=big) > W - 160 and big.size > 70:
        big = _font(font_path, big.size - 8)
    title = _text_3d(handle.upper(), big, (255, 255, 255), (120, 220, 255), (20, 60, 160), (0, 170, 255))
    kick_img = _text_3d(kicker.upper(), _font(font_path, 58), (255, 240, 170), (255, 190, 40), (120, 60, 0), (255, 170, 0)) if kicker else None
    bfont = _font(font_path, 64)
    btn = [_button(bfont, False), _button(bfont, True)]
    tag = Image.open(tagline_png).convert("RGBA") if tagline_png and os.path.exists(tagline_png) else None
    rng = np.random.default_rng(3)
    N = 140
    ang = rng.uniform(0, 2 * math.pi, N)
    spd = rng.uniform(250, 900, N) / 2
    life = rng.uniform(0.7, 1.6, N)
    hue = rng.integers(0, 3, N)
    cols = [(255, 230, 120), (120, 220, 255), (255, 255, 255)]
    cx, cy = hw / 2, hh * 0.44
    ty = int(H * 0.44)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-", "-i", tmp_wav, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium",
           "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", out_mp4]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frames = int(secs * FPS)
    for f in range(frames):
        t = f / FPS
        th = t - T_HIT
        fr = base.copy()
        # spinning rays, brighter after the drop
        rot = rays.rotate(-t * 40, resample=Image.BICUBIC)
        a = 0.35 + 0.65 * (1 if th >= 0 else max(0.0, t / T_HIT))
        if th >= 0:
            a *= 1 + 0.6 * math.exp(-4 * th)
        r2 = rot.copy()
        r2.putalpha(r2.getchannel("A").point(lambda v: int(min(255, v * a))))
        fr.alpha_composite(r2, (int(cx - rot.width / 2), int(cy - rot.height / 2)))
        # sparks
        if th >= 0:
            sp = Image.new("RGBA", (hw, hh), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sp)
            for i in range(N):
                if th > life[i]:
                    continue
                k = th / life[i]
                x = cx + math.cos(ang[i]) * spd[i] * th * (1 - 0.35 * k)
                y = cy + math.sin(ang[i]) * spd[i] * th * (1 - 0.35 * k) + 120 * th * th
                rr = 5.0 * (1 - k) + 1.2
                sd.ellipse([x - rr, y - rr, x + rr, y + rr], fill=cols[hue[i]] + (int(255 * (1 - k)),))
            glow = sp.filter(ImageFilter.GaussianBlur(4))
            fr.alpha_composite(glow)
            fr.alpha_composite(sp)
        frame = fr.resize((W, H), Image.BILINEAR)
        # the handle slams in on the drop
        if th >= -0.08:
            s = 2.6 - 1.6 * _ease_back((th + 0.08) / 0.22)
            tw, tht = int(title.width * s), int(title.height * s)
            ti = title.resize((max(1, tw), max(1, tht)), Image.BILINEAR)
            if th < 0:
                ti.putalpha(ti.getchannel("A").point(lambda v: int(v * max(0.0, (th + 0.08) / 0.08))))
            frame.alpha_composite(ti, ((W - tw) // 2, ty - tht // 2))
            if kick_img is not None and th > 0.25:
                kk = _ease_back((th - 0.25) / 0.25)
                kw, kh = int(kick_img.width * kk), int(kick_img.height * kk)
                if kw > 4 and kh > 4:
                    frame.alpha_composite(kick_img.resize((kw, kh)), ((W - kw) // 2, ty - title.height // 2 - kh // 2 - 30))
        # lens flare sweeping across the title
        if 0 <= th <= 0.8:
            fx = int(-300 + (W + 600) * (th / 0.8))
            fl = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
            fd = ImageDraw.Draw(fl)
            fd.ellipse([fx - 520, 140, fx + 520, 160], fill=(190, 230, 255, 200))
            fd.ellipse([fx - 70, 80, fx + 70, 220], fill=(255, 255, 255, 170))
            fd.ellipse([W - fx - 30, 125, W - fx + 30, 185], fill=(120, 200, 255, 90))
            frame.alpha_composite(fl.filter(ImageFilter.GaussianBlur(14)), (0, ty - 150))
        # FOLLOW button, then the click to FOLLOWING
        if t >= 1.15:
            b = btn[1] if t >= 2.0 else btn[0]
            k = _ease_back((t - 1.15) / 0.25)
            if t >= 2.0:
                k *= 1 - 0.08 * math.exp(-12 * (t - 2.0)) * math.cos(30 * (t - 2.0))
            bw, bh = int(b.width * k), int(b.height * k)
            if bw > 4 and bh > 4:
                frame.alpha_composite(b.resize((bw, bh)), ((W - bw) // 2, ty + title.height // 2 + 40 + (b.height - bh) // 2))
        if tag is not None and t >= 1.45:
            al = min(1.0, (t - 1.45) / 0.2)
            tg = tag.copy()
            tg.putalpha(tg.getchannel("A").point(lambda v: int(v * al)))
            frame.alpha_composite(tg, (0, ty + title.height // 2 + 70 + btn[0].height + int(20 * (1 - al))))
        # white flash and screen shake on the drop
        if 0 <= th < 0.25:
            fl = Image.new("RGBA", (W, H), (255, 255, 255, int(210 * (1 - th / 0.25) ** 2)))
            frame.alpha_composite(fl)
        if 0 <= th < 0.3:
            amp = 26 * (1 - th / 0.3)
            dx, dy = int(amp * math.sin(th * 95)), int(amp * math.cos(th * 77))
            shifted = Image.new("RGBA", (W, H), (4, 6, 20, 255))
            shifted.alpha_composite(frame, (dx, dy))
            frame = shifted
        if t > secs - 0.25:
            frame = Image.blend(frame, Image.new("RGBA", (W, H), (0, 0, 0, 255)), (t - (secs - 0.25)) / 0.25)
        p.stdin.write(frame.convert("RGB").tobytes())
    p.stdin.close()
    p.wait()
    os.remove(tmp_wav)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed on the outro")
