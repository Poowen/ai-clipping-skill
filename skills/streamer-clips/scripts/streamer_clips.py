#!/usr/bin/env python3
"""One command from a streamer's clip links to finished 9:16 edits.

    python3 streamer_clips.py fetch URL [URL ...] --out DIR [--count N] [--max-seconds S]
                              [--outros DIR] [--mute-outros] [--no-captions] [--no-music]
    python3 streamer_clips.py render DIR/job.json
    python3 streamer_clips.py run URL [URL ...] --out DIR [--count N]    # fetch, then render
                                                                         # with the captions in job.json

fetch: downloads each link (a video, or a channel/profile page, of which the newest --count
  videos are taken) with yt-dlp, finds where the real video sits inside the frame (clip accounts
  often put it on a blurred copy of itself with their own caption above), and writes job.json:
  one entry per clip with its title, description, the crop it found and an empty "caption".
  It also writes contact-sheet.jpg (each clip's frame with the crop drawn on it) so the agent can
  check the crops and read what each clip is about before writing captions.
render: for every clip in job.json that has a caption, writes DIR/out/<id>.mp4 at 1080x1920:
  a blurred, darkened copy of the clip behind everything, the caption at the top in TikTok's
  native caption style (black text on white rounded boxes), the cropped clip under it, a still
  of the same creator below it (a real frame from another clip in the same job, never generated),
  and a soft original background pad mixed quietly under the clip's own audio.
  Nothing is posted anywhere.

job.json fields per clip (edit freely before render):
  "id", "file", "title", "caption", "crop": [w, h, x, y] in source pixels,
  "still_from": id of the clip whose frame becomes the still (default: the next clip),
  "still_at": seconds into that clip (default 5), "skip": true to leave a clip out.
  "start" / "end": seconds to use from the source (default: the whole clip, or see max_seconds),
  "outro": a video file played after the clip (scaled and cropped to 1080x1920).
Options in job.json: "max_seconds" (shorten each clip to its most active stretch of this
length; "start"/"end" on a clip override it), "captions": false (no caption box),
"music": false (no background track, the clip's own sound only), "video_zoom" (punch-in on wide
footage, default 1.3), "caption_top" (px from the top to the caption, default 340), "video_max_height" (default 700;
the clip always fills the width), "video_offset" (extra px above the clip, default 40), "still": false (no still),
"still_width" / "still_height" (the still's box, default 620 x 400, under the clip).
The caption and background track cover only the clip; the outro plays clean, with its own sound, "outro_sound": false (mute the
outros), "music_volume" (default 0.25), "font" (a .ttf/.otf path; default the
TikTok Sans file in ../fonts if present, else the ai-clipping-skill Poppins, else Pillow's).

Needs: ffmpeg, Pillow, numpy, yt-dlp (pip install yt-dlp pillow numpy). YouTube often answers
cloud and server IPs with a "confirm you're not a bot" page: then download the clip yourself and
pass the local file path instead of the link.
"""
import argparse, glob, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920
SAFE_BOTTOM = 1640           # TikTok's caption, buttons and nav bar cover the area below this
CAPTION_TOP = 340            # well below TikTok's top tabs
VIDEO_MAX_H = 700           # the clip itself stays the main element
VIDEO_OFFSET = 40           # extra space between the caption and the clip, so the clip sits a bit lower


def die(msg):
    print("error: " + msg, file=sys.stderr)
    sys.exit(1)


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    s = j["streams"][0]
    return int(s["width"]), int(s["height"]), float(j["format"]["duration"])


def has_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                          "stream=index", "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return bool(out.strip())


def frame(path, t, out):
    sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-i", path, "-frames:v", "1", out])


# ---------- finding the real video inside the frame ----------

def detect_crop(path):
    """Rows whose left and right edges carry detail belong to the real video; a blurred
    background (and a caption floating on it) has smooth edges. Returns [w, h, x, y]."""
    import numpy as np
    from PIL import Image
    w, h, dur = probe(path)
    tmp = tempfile.mkdtemp()
    acc = None
    times = [dur * f for f in (0.15, 0.35, 0.55, 0.75)]
    for i, t in enumerate(times):
        p = os.path.join(tmp, "f%d.png" % i)
        frame(path, t, p)
        a = np.asarray(Image.open(p).convert("L"), dtype=float)
        m = max(8, w // 12)
        edges = np.concatenate([a[:, :m], a[:, -m:]], axis=1)
        e = np.abs(np.diff(edges, axis=1)).mean(axis=1) + np.abs(np.diff(edges, axis=0, prepend=edges[:1])).mean(axis=1)
        acc = e if acc is None else acc + e
    shutil.rmtree(tmp, ignore_errors=True)
    acc /= len(times)
    k = 9
    acc = np.convolve(acc, np.ones(k) / k, mode="same")
    thr = max(0.6, float(np.percentile(acc, 90)) * 0.15)
    best, start = (0, 0), None
    for y, v in enumerate(list(acc) + [0]):
        if v > thr and start is None:
            start = y
        elif v <= thr and start is not None:
            if y - start > best[1] - best[0]:
                best = (start, y)
            start = None
    y0, y1 = best
    if y1 - y0 < h * 0.2 or y1 - y0 > h * 0.97:
        return [w, h, 0, 0]          # no clear band: the clip fills the frame
    pad = 4
    y0, y1 = y0 + pad, y1 - pad
    hh = (y1 - y0) // 2 * 2
    return [w, hh, 0, y0]


# ---------- fetch ----------

def fetch(urls, out, count, opts=None):
    if not shutil.which("yt-dlp"):
        die("yt-dlp is missing: pip install yt-dlp")
    os.makedirs(os.path.join(out, "src"), exist_ok=True)
    clips = []
    for u in urls:
        if os.path.exists(u):
            dst = os.path.join(out, "src", os.path.basename(u))
            if os.path.abspath(u) != os.path.abspath(dst):
                shutil.copy(u, dst)
            clips.append({"id": os.path.splitext(os.path.basename(u))[0], "file": dst, "title": "", "description": "", "url": u})
            continue
        cmd = ["yt-dlp", "--no-warnings", "-f", "mp4/best", "--playlist-end", str(count),
               "-o", os.path.join(out, "src", "%(id)s.%(ext)s"), "--print-json", "--no-simulate", u]
        r = subprocess.run(cmd, capture_output=True, text=True)
        for line in r.stdout.splitlines():
            try:
                info = json.loads(line)
            except ValueError:
                continue
            f = info.get("_filename") or info.get("filename")
            if f and os.path.exists(f):
                clips.append({"id": str(info.get("id")), "file": f, "title": info.get("title") or "",
                              "description": (info.get("description") or "")[:400],
                              "uploader": info.get("uploader") or info.get("channel") or "",
                              "date": info.get("upload_date") or "", "url": info.get("webpage_url") or u})
        if r.returncode != 0:
            err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
            print("could not download %s: %s" % (u, err), file=sys.stderr)
            if "not a bot" in r.stderr:
                print("  YouTube refused this machine. Download the clip yourself and pass the file path.", file=sys.stderr)
    if not clips:
        die("nothing downloaded")
    for c in clips:
        c["crop"] = detect_crop(c["file"])
        c["caption"] = ""
    for i, c in enumerate(clips):
        c["still_from"] = clips[(i + 1) % len(clips)]["id"] if len(clips) > 1 else c["id"]
        c["still_at"] = 5
    opts = opts or {}
    job = {"music_volume": 0.25, "clips": clips}
    if opts.get("max_seconds"):
        job["max_seconds"] = opts["max_seconds"]
    if opts.get("no_captions"):
        job["captions"] = False
    if opts.get("no_music"):
        job["music"] = False
    if opts.get("outros"):
        exts = (".mp4", ".mov", ".m4v", ".webm")
        files = sorted(os.path.join(opts["outros"], f) for f in os.listdir(opts["outros"]) if f.lower().endswith(exts))
        if not files:
            die("no videos in " + opts["outros"])
        for i, c in enumerate(clips):
            c["outro"] = os.path.abspath(files[i % len(files)])
        if opts.get("mute_outros"):
            job["outro_sound"] = False
    path = os.path.join(out, "job.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(job, fh, indent=2, ensure_ascii=False)
    contact_sheet(clips, os.path.join(out, "contact-sheet.jpg"))
    print("%d clip(s) -> %s, %s" % (len(clips), path, os.path.join(out, "contact-sheet.jpg")))
    for c in clips:
        print("  %s  crop=%s  %s" % (c["id"], c["crop"], c["title"][:80]))
    if job.get("captions", True):
        print("Next: write a caption for each clip in job.json, then: streamer_clips.py render " + path)
    else:
        print("Next: check the crops in contact-sheet.jpg, then: streamer_clips.py render " + path)
    return path


def contact_sheet(clips, out):
    from PIL import Image, ImageDraw
    tmp = tempfile.mkdtemp()
    tiles = []
    for c in clips:
        p = os.path.join(tmp, "t.png")
        frame(c["file"], min(5, probe(c["file"])[2] / 2), p)
        im = Image.open(p).convert("RGB")
        w, h, x, y = c["crop"]
        ImageDraw.Draw(im).rectangle([x, y, x + w - 1, y + h - 1], outline=(255, 40, 40), width=8)
        im.thumbnail((270, 480))
        tiles.append(im)
    shutil.rmtree(tmp, ignore_errors=True)
    sheet = Image.new("RGB", (270 * len(tiles), 480), (0, 0, 0))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * 270, 0))
    sheet.save(out, quality=85)


# ---------- caption and still cards ----------

def is_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o in (0xFE0F, 0x200D)


def emoji_font():
    for p in ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", "/System/Library/Fonts/Apple Color Emoji.ttc",
              "C:/Windows/Fonts/seguiemj.ttf"] + glob.glob("/usr/share/fonts/**/*Emoji*.ttf", recursive=True):
        if os.path.exists(p):
            return p
    return None


def text_font(job):
    from PIL import ImageFont
    cands = [job.get("font"), os.path.join(HERE, "..", "fonts", "TikTokSans.ttf"),
             os.path.join(HERE, "..", "..", "ai-clipping-skill", "fonts", "Poppins-Bold.ttf")]
    for p in cands:
        if p and os.path.exists(p):
            return ImageFont.truetype(p, 52)
    return ImageFont.load_default(size=52)


def draw_emoji(path, ch, size):
    from PIL import Image, ImageDraw, ImageFont
    try:
        f = ImageFont.truetype(path, 109)       # color emoji fonts only come at their bitmap size
        im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((0, 0), ch, font=f, embedded_color=True)
        bbox = im.getbbox()
        if not bbox:
            return None
        im = im.crop(bbox)
        return im.resize((round(im.width * size / im.height), size), Image.LANCZOS)
    except Exception:
        return None


def caption_card(text, job, out):
    """TikTok's native caption look: each line on its own white rounded box, black text."""
    from PIL import Image, ImageDraw
    for a, b in (("\u2192", "->"), ("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"'), ("\u2026", "...")):
        text = text.replace(a, b)     # the bundled font is a Latin subset without these
    font = text_font(job)
    epath = emoji_font()
    esize = 50
    maxw, padx, pady, lh = 860, 20, 8, 70

    def tokens(s):
        out, cur = [], ""
        for ch in s:
            if is_emoji(ch):
                if cur:
                    out.append(("t", cur))
                    cur = ""
                if ch not in ("\ufe0f", "\u200d"):
                    out.append(("e", ch))
            else:
                cur += ch
        if cur:
            out.append(("t", cur))
        return out

    def width(toks):
        return sum(font.getlength(v) if k == "t" else esize + 4 for k, v in toks)

    words = text.split()
    lines, cur = [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if cur and width(tokens(trial)) > maxw:
            lines.append(cur)
            cur = wd
        else:
            cur = trial
    if cur:
        lines.append(cur)
    hgt = len(lines) * lh + 20
    im = Image.new("RGBA", (W, hgt), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        toks = tokens(line)
        lw = width(toks)
        x0 = (W - lw) / 2
        y0 = 10 + i * lh
        d.rounded_rectangle([x0 - padx, y0, x0 + lw + padx, y0 + lh - 2], radius=16, fill=(255, 255, 255, 255))
        x = x0
        for k, v in toks:
            if k == "t":
                d.text((x, y0 + lh / 2), v, font=font, fill=(0, 0, 0), anchor="lm")
                x += font.getlength(v)
            else:
                e = draw_emoji(epath, v, esize) if epath else None
                if e is not None:
                    im.alpha_composite(e, (int(x + 2), int(y0 + (lh - e.height) / 2)))
                x += esize + 4
    im.save(out)
    return hgt


def still_card(src, maxw, maxh, out):
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.open(src).convert("RGB")
    im.thumbnail((maxw, maxh))
    b, r = 6, 28
    card = Image.new("RGBA", (im.width + 2 * b + 40, im.height + 2 * b + 40), (0, 0, 0, 0))
    shadow = Image.new("RGBA", card.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([20, 28, card.width - 20, card.height - 12], radius=r, fill=(0, 0, 0, 140))
    card.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(12)))
    ImageDraw.Draw(card).rounded_rectangle([20, 20, card.width - 20, card.height - 20], radius=r, fill=(255, 255, 255, 255))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius=r - b, fill=255)
    card.paste(im, (20 + b, 20 + b), mask)
    card.save(out)
    return card.size


# ---------- trimming and outros ----------

def loudest_window(path, dur, length):
    """Start time of the `length`-second stretch with the most speech energy: a simple pick of
    the clip's most active moment when the clip has to get shorter."""
    import numpy as np
    if not has_audio(path):
        return 0.0
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(float)
    step = 4000                                   # half a second
    e = np.array([np.sqrt(np.mean(a[i:i + step] ** 2)) for i in range(0, max(1, len(a) - step), step)])
    n = int(length * 2)
    if len(e) <= n:
        return 0.0
    sums = np.convolve(e, np.ones(n), mode="valid")
    return float(np.argmax(sums)) / 2


def append_outro(main, outro, out, keep_sound=True):
    """Scale the outro to 1080x1920 (cropping, never stretching) and play it after the clip."""
    _, _, od = probe(outro)
    if keep_sound and has_audio(outro):
        oa = "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,apad,atrim=0:%.3f[oa]" % od
        ins = ["-i", main, "-i", outro]
    else:
        oa = "[2:a]atrim=0:%.3f,aformat=sample_rates=44100:channel_layouts=stereo[oa]" % od
        ins = ["-i", main, "-i", outro, "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    fc = ("[1:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,setsar=1,fps=30,format=yuv420p[ov];"
          "%s;[0:v]format=yuv420p,setsar=1[mv];[0:a]aformat=sample_rates=44100:channel_layouts=stereo[ma];"
          "[mv][ma][ov][oa]concat=n=2:v=1:a=1[v][a]" % (W, H, W, H, oa))
    sh(["ffmpeg", "-y", "-loglevel", "error"] + ins + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", out])


# ---------- render ----------

def render(job_path):
    from PIL import Image
    with open(job_path, encoding="utf-8") as fh:
        job = json.load(fh)
    base = os.path.dirname(os.path.abspath(job_path))
    outdir = os.path.join(base, "out")
    os.makedirs(outdir, exist_ok=True)
    byid = {c["id"]: c for c in job["clips"]}
    done = []
    for c in job["clips"]:
        if c.get("skip"):
            continue
        use_caps = job.get("captions", True)
        if use_caps and not c.get("caption"):
            print("skipped %s: no caption in job.json" % c["id"])
            continue
        tmp = tempfile.mkdtemp()
        src = c["file"] if os.path.isabs(c["file"]) else os.path.join(base, c["file"])
        cw, ch, cx, cy = c["crop"]
        crop = "crop=%d:%d:%d:%d" % (cw, ch, cx, cy)
        _, _, full = probe(src)
        start = float(c.get("start", 0))
        maxs = job.get("max_seconds")
        if "end" in c:
            dur = float(c["end"]) - start
        elif maxs and full - start > float(maxs):
            start = loudest_window(src, full, float(maxs))
            dur = float(maxs)
        else:
            dur = full - start
        c["used"] = [round(start, 2), round(start + dur, 2)]
        cap_top = int(job.get("caption_top", CAPTION_TOP))
        if use_caps:
            cap_h = caption_card(c["caption"], job, os.path.join(tmp, "cap.png"))
            vtop = cap_top + cap_h + 20
        else:
            Image.new("RGBA", (2, 2), (0, 0, 0, 0)).save(os.path.join(tmp, "cap.png"))
            vtop = 260
        vtop += int(job.get("video_offset", VIDEO_OFFSET))
        # the clip is the main thing on screen: full width, punched in a little on wide footage
        # (the sides are trimmed, never squeezed), up to VIDEO_MAX_H tall
        zoom = float(job.get("video_zoom", 1.3 if cw > ch * 1.05 else 1.0))
        # always the full screen width; a tall clip is trimmed top and bottom (a bit more from the
        # bottom, where faces rarely are), never narrowed
        sw = round(W * max(1.0, zoom) / 2) * 2
        sh_full = round(ch * sw / cw / 2) * 2
        maxh = int(job.get("video_max_height", VIDEO_MAX_H))
        vh = min(sh_full, maxh)
        vw = W
        stop = vtop + vh + 10
        room = SAFE_BOTTOM - stop
        inputs = ["-ss", "%.3f" % start, "-t", "%.3f" % dur, "-i", src, "-i", os.path.join(tmp, "cap.png")]
        fc = ("[0:v]%s,split[a1][a2];[a1]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
              "boxblur=30:2,eq=brightness=-0.08[bg];[a2]scale=%d:%d,crop=%d:%d:(iw-ow)/2:(ih-oh)*0.35,setsar=1[fg];"
              "[bg][fg]overlay=(W-w)/2:%d[b1];[b1][1:v]overlay=0:%d[b2]" % (crop, W, H, W, H, sw, sh_full, vw, vh, vtop, cap_top))
        last = "b2"
        sid = c.get("still_from") or c["id"]
        if room > 140 and sid in byid and job.get("still", True):
            s = byid[sid]
            ssrc = s["file"] if os.path.isabs(s["file"]) else os.path.join(base, s["file"])
            sw, shh, sx, sy = s["crop"]
            raw = os.path.join(tmp, "still_raw.png")
            t = min(float(c.get("still_at", 5)), probe(ssrc)[2] - 0.5)
            sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(max(0, t)), "-i", ssrc, "-frames:v", "1",
                "-vf", "crop=%d:%d:%d:%d" % (sw, shh, sx, sy), raw])
            cwid, chei = still_card(raw, int(job.get("still_width", 620)), min(int(job.get("still_height", 400)), room - 50), os.path.join(tmp, "still.png"))
            inputs += ["-i", os.path.join(tmp, "still.png")]
            fc += ";[b2][2:v]overlay=%d:%d[b3]" % ((W - cwid) // 2, stop + max(0, (room - chei) // 2))
            last = "b3"
        music = os.path.join(tmp, "bg.wav")
        sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
            "aevalsrc='0.15*sin(2*PI*220*t)+0.12*sin(2*PI*277.18*t)+0.10*sin(2*PI*329.63*t)"
            "+0.08*sin(2*PI*164.81*t)*(0.6+0.4*sin(2*PI*0.25*t))':s=44100:d=%.3f" % dur,
            "-af", "lowpass=f=1200,aecho=0.8:0.7:60:0.4,afade=t=in:d=1.5,afade=t=out:st=%.3f:d=1.5,volume=0.35" % max(0, dur - 1.5),
            "-ac", "2", music])
        mi = sum(1 for x in inputs if x == "-i")
        inputs += ["-i", music]
        vol = float(job.get("music_volume", 0.25))
        if not job.get("music", True):
            fc += ";[0:a]anull[a]" if has_audio(src) else ";[%d:a]volume=0[a]" % mi
        elif has_audio(src):
            fc += ";[0:a]volume=1.0[va];[%d:a]volume=%.3f[ba];[va][ba]amix=inputs=2:duration=first:normalize=0[a]" % (mi, vol)
        else:
            fc += ";[%d:a]volume=%.3f[a]" % (mi, vol)
        out = os.path.join(outdir, "%s.mp4" % c["id"])
        outro = c.get("outro")
        main = os.path.join(tmp, "main.mp4") if outro else out
        sh(["ffmpeg", "-y", "-loglevel", "error"] + inputs + ["-filter_complex", fc, "-map", "[%s]" % last,
            "-map", "[a]", "-r", "30", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "160k", "-movflags", "+faststart", "-shortest", main])
        if outro:
            append_outro(main, outro if os.path.isabs(outro) else os.path.join(base, outro), out,
                         keep_sound=job.get("outro_sound", True))
        shutil.rmtree(tmp, ignore_errors=True)
        done.append(out)
        print("ok  " + out)
    print("%d clip(s) rendered in %s. Nothing was posted." % (len(done), outdir))
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "run"):
        p = sub.add_parser(name)
        p.add_argument("urls", nargs="+")
        p.add_argument("--out", required=True)
        p.add_argument("--count", type=int, default=5)
        p.add_argument("--max-seconds", type=float, help="shorten each clip to its most active stretch of this length")
        p.add_argument("--outros", help="folder of end videos; clip 1 gets the first, clip 2 the second, ...")
        p.add_argument("--mute-outros", action="store_true", help="drop the outros' own sound")
        p.add_argument("--no-captions", action="store_true", help="no caption box on the clips")
        p.add_argument("--no-music", action="store_true", help="no background track, the clip's own sound only")
    p = sub.add_parser("render")
    p.add_argument("job")
    a = ap.parse_args()
    opts = {}
    if a.cmd != "render":
        opts = {"max_seconds": a.max_seconds, "outros": a.outros, "mute_outros": a.mute_outros,
                "no_captions": a.no_captions, "no_music": a.no_music}
    if a.cmd == "fetch":
        fetch(a.urls, a.out, a.count, opts)
    elif a.cmd == "render":
        render(a.job)
    else:
        render(fetch(a.urls, a.out, a.count, opts))


if __name__ == "__main__":
    main()
