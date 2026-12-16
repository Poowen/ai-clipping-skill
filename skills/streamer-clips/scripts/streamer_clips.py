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
  native caption style (black text on white rounded boxes) just under TikTok's top tabs, and the
  cropped clip right under it, filling most of the screen (no still under it unless "still": true),
  and a soft original background pad mixed quietly under the clip's own audio.
  Nothing is posted anywhere.

job.json fields per clip (edit freely before render):
  "id", "file", "title", "caption", "crop": [w, h, x, y] in source pixels,
  "post_caption": the text to post under the video (saved to out/captions.txt),
  "still_from": id of the clip whose frame becomes the still (default: the next clip),
  "still_at": seconds into that clip (default 5), "skip": true to leave a clip out.
  "start" / "end": seconds to use from the source (default: the whole clip, or see max_seconds),
  "outro": a video file played after the clip (scaled and cropped to 1080x1920), or "streamer".
  "outro_from" / "outro_at": which clip and second the streamer end moment comes from (default:
  another clip of the job, its loudest stretch, which is usually laughing or yelling).
Options in job.json: "max_seconds" (shorten each clip to its most active stretch of this
length; "start"/"end" on a clip override it), "captions": false (no caption box),
"music": false (no background track, the clip's own sound only), "fx": false (no sound
effects; default on: a boom on the clip's loudest moment, a whoosh on the open and into the end
moment. The picture is never zoomed or shaken: the user turned those off for good;
"fx_at" on a clip sets the boom's second, "sfx_volume" its level, default 0.9),
"voiceover": false (no read-out; default on: the caption, without emoji, read aloud from the
first frame in a funny stock voice while the clip ducks under it; per clip "voiceover_file" gives
a ready audio file, otherwise ELEVENLABS_API_KEY is used; "voice_id", "voiceover_volume"),
"brand_card": false (no sign-off; default on: a 1.6 s card after the end moment with the account
handle on a coloured pill, a tagline and a synthesized sound logo), "brand": {"handle",
"tagline" ("{streamer}" is filled in), "kicker", "color", "text_color", "seconds"} (also read
from ~/.streamer-clips-brand.json, so the handle is set once), "streamer" (name on the card), "video_zoom" (punch-in on wide
footage, default 1.3), "caption_top" (px from the top to the caption, default 250; 340 with a still), "video_max_height" (default 700 with a still,
1200 without), "video_bottom" (no still: lowest px the clip may reach, default 1680),
"video_grow_height" (default 860: a tall clip grows up to this before it is trimmed), "max_trim" (default 0.2: the most
of a clip's height that may be cut; past it the clip is narrowed over the blurred background instead, so the action
stays in frame), "video_offset" (extra px above the clip, default 0; 40 with a still), "still": true (a still of the
streamer under a smaller clip; default off: the clip fills the space, BIG_H px tall),
"focus_x" on a clip (0 left .. 1 right, default 0.5) picks which part of punched-in wide footage
stays in frame. "still_width" / "still_height" (the still's box, default 620 x 400, under the clip).
The caption and background track cover only the clip; the outro plays clean, with its own sound, "outro_sound": false (mute the
outros), "streamer_outro": true (end every clip with a short moment of the same streamer from
another of their clips; fetch sets it unless --outros or --no-outro), "outro_seconds" (default 2), "music_volume" (default 0.25), "loudness" (LUFS of the finished file, default -8 with a
-1 dBTP limit; false leaves the mix as it is), "font" (a .ttf/.otf path; default the
TikTok Sans file in ../fonts if present, else the ai-clipping-skill Poppins, else Pillow's).

Needs: ffmpeg, Pillow, numpy, yt-dlp (pip install yt-dlp pillow numpy). YouTube often answers
cloud and server IPs with a "confirm you're not a bot" page: then download the clip yourself and
pass the local file path instead of the link.
"""
import argparse, glob, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920
SAFE_BOTTOM = 1640           # TikTok's caption, buttons and nav bar cover the area below this
CAPTION_TOP = 340            # well below TikTok's top tabs (layout with a still)
CAPTION_TOP_BIG = 250        # no still: just under TikTok's top tabs, so the clip gets the room
VIDEO_MAX_H = 700           # the clip itself stays the main element
VIDEO_GROW_H = 860          # a tall clip may grow up to this height (the still shrinks) before it gets trimmed
MAX_TRIM = 0.20             # never cut more than this share of a clip's height; past it the clip is narrowed
                            # and the sides show the blurred background, so the action stays in frame
BIG_H = 1200               # no still (the default): the clip fills most of the screen, this tall at full width
BIG_BOTTOM = 1680          # no still: the clip may run this far down (TikTok's caption overlays the lower edge a little)
VIDEO_OFFSET = 40           # extra space between the caption and the clip, so the clip sits a bit lower
VIDEO_OFFSET_BIG = 0        # no still: the clip sits right under the caption, like clip pages do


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


def probe_audio_len(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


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



# ---------- raw stream VODs (Kick, Twitch) ----------

def vod_page(u):
    """A channel link becomes its past-broadcasts page; a VOD link stays as it is."""
    import re
    m = re.match(r"https?://(www\.)?kick\.com/([^/?#]+)/?$", u)
    if m:
        return "https://kick.com/%s/videos" % m.group(2)
    m = re.match(r"https?://(www\.)?twitch\.tv/([^/?#]+)/?$", u)
    if m and m.group(2) != "videos":
        return "https://www.twitch.tv/%s/videos?filter=archives" % m.group(2)
    return u


def ytdlp_json(u, flat=False, end=None):
    cmd = ["yt-dlp", "--no-warnings", "-J"] + (["--flat-playlist"] if flat else []) + \
          (["--playlist-end", str(end)] if end else []) + [u]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr.strip().splitlines() or ["unknown error"])[-1])
    return json.loads(r.stdout)


def energy_track(path, step=0.5):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(float)
    n = int(8000 * step)
    k = len(a) // n
    return np.sqrt(np.mean(a[:k * n].reshape(k, n) ** 2, axis=1)) if k else np.zeros(0)


def pick_moments(e, count, length, step=0.5, skip_start=120, skip_end=30, gap=600, avoid=()):
    """Start times of the `count` best `length`-second windows: the stretches that are loudest
    compared with the stream's level around them (yelling, laughing, a crowd going off),
    at least `gap` seconds apart, so the moments are different scenes."""
    import numpy as np
    n = max(1, int(length / step))
    if len(e) <= n:
        return [0.0]
    win = np.convolve(e, np.ones(n) / n, mode="valid")
    ctx = int(90 / step)
    base = np.array([np.median(e[max(0, i - ctx):i + n + ctx]) for i in range(0, len(win))])
    score = win * (win / (base + 1e-6))
    for a0, a1 in avoid:                  # muted stretches: never pick a window that touches one
        score[max(0, int((a0 - length) / step)):max(0, int(a1 / step) + 1)] = -1
    lo, hi = int(skip_start / step), len(win) - int(skip_end / step)
    if hi - lo < n:
        lo, hi = 0, len(win)
    picks = []
    for i in np.argsort(score[lo:hi])[::-1] + lo:
        if score[i] < 0:
            break
        t = i * step
        if all(abs(t - p) >= gap for p in picks):
            picks.append(t)
        if len(picks) >= count:
            break
    return picks                          # best first


def hls_get(u):
    import urllib.request
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def hls_segments(m3u8, with_init=False):
    """[(start, duration, url)] of an HLS media playlist. with_init adds a fourth item: the
    segment's init section (#EXT-X-MAP, used by fMP4 playlists such as Twitch's newer VODs)
    or None."""
    import re
    import urllib.parse
    segs, t, d, init = [], 0.0, None, None
    for ln in hls_get(m3u8).decode("utf-8", "replace").splitlines():
        if ln.startswith("#EXT-X-MAP:"):
            m = re.search(r'URI="([^"]+)"', ln)
            init = urllib.parse.urljoin(m3u8, m.group(1)) if m else None
        elif ln.startswith("#EXTINF:"):
            d = float(ln[8:].split(",")[0])
        elif ln and not ln.startswith("#") and d is not None:
            u = urllib.parse.urljoin(m3u8, ln)
            segs.append((t, d, u, init) if with_init else (t, d, u))
            t += d
            d = None
    return segs


def muted_ranges(m3u8):
    """Stretches Twitch muted for copyrighted audio (their segments are named *-muted.ts)."""
    try:
        return [(t, t + d) for t, d, u in hls_segments(m3u8) if "-muted" in u.rsplit("/", 1)[-1]]
    except Exception:
        return []


def silent_seconds(path):
    """How many whole seconds of a file are digital silence."""
    import numpy as np
    e = energy_track(path, step=1.0)
    return int((e < 1).sum())


def hls_section(m3u8, start, length, dst):
    """Cut [start, start+length] out of an HLS VOD by fetching only the segments it needs."""
    segs = hls_segments(m3u8, with_init=True)
    need = [x for x in segs if x[0] + x[1] > start - 1 and x[0] < start + length + 1]
    if not need:
        raise RuntimeError("no segments at %.0fs" % start)
    tmp = tempfile.mkdtemp()
    ts = os.path.join(tmp, "part.mp4" if need[0][3] else "part.ts")
    with open(ts, "wb") as fh:
        last_init = None
        for _, _, u, init in need:
            if init and init != last_init:     # fMP4: each run of segments needs its init section
                fh.write(hls_get(init))
                last_init = init
            fh.write(hls_get(u))
    sh(["ffmpeg", "-y", "-loglevel", "fatal", "-ss", "%.3f" % (start - need[0][0]), "-i", ts, "-t", "%.3f" % length,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", "30", "-c:a", "aac", "-b:a", "160k", dst])
    shutil.rmtree(tmp, ignore_errors=True)


def vod_moments(vod, out, count, length, max_height):
    """Scan one VOD and cut its `count` best moments. Raises when the VOD can't be used."""
    info = ytdlp_json(vod)
    fmts = [f for f in info.get("formats", []) if f.get("vcodec") != "none" and f.get("height")]
    if not fmts:
        raise RuntimeError("no video formats")
    audio = [f for f in info.get("formats", []) if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    low = min(audio, key=lambda f: f.get("tbr") or 0) if audio else min(fmts, key=lambda f: f["height"])
    good = max([f for f in fmts if f["height"] <= max_height] or fmts, key=lambda f: (f["height"], f.get("tbr") or 0))
    tmp = tempfile.mkdtemp()
    try:
        lowf = os.path.join(tmp, "low." + (low.get("ext") or "mp4"))
        print("scanning %s (%s, %d min) ..." % (info.get("title") or vod, info.get("uploader") or "",
                                                int((info.get("duration") or 0) / 60)))
        sh(["yt-dlp", "-q", "--no-warnings", "-N", "8", "-f", low["format_id"], "-o", lowf, vod])
        e = energy_track(lowf)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if len(e) < 2 * 60 or float(e.max()) < 50:          # under a minute of sound, or silent
        raise RuntimeError("no usable sound to find moments in")
    # Twitch mutes copyrighted music in the video, often not in the audio-only copy that was
    # scanned, so loud music would otherwise win: leave those stretches out
    muted = muted_ranges(good["url"])
    if muted:
        print("  %d min muted for copyright, skipped" % int(sum(b - a for a, b in muted) / 60))
    starts = pick_moments(e, count * 2, length, avoid=muted)
    vid = str(info.get("id"))
    clips = []
    for st in starts:
        if len(clips) >= count:
            break
        cid = "%s-%d" % (vid[:12], int(st))
        dst = os.path.abspath(os.path.join(out, "src", cid + ".mp4"))
        hls_section(good["url"], st, length, dst)
        if silent_seconds(dst) >= 2:          # muted or dead air after all: take the next moment
            os.remove(dst)
            print("  moment at %ds has no sound, skipped" % int(st))
            continue
        hms = "%d:%02d:%02d" % (st // 3600, st % 3600 // 60, st % 60)
        clips.append({"id": cid, "file": dst, "title": "%s @ %s" % (info.get("title") or "", hms),
                      "description": "", "uploader": info.get("uploader") or "",
                      "date": info.get("upload_date") or "", "url": vod, "vod_at": round(st, 1)})
        print("  moment at %s -> %s" % (hms, dst))
    return sorted(clips, key=lambda c: c["vod_at"])


def fetch_vods(urls, out, count, length, max_height=1080, max_hours=8, max_vods=20):
    """Best moments straight from the streamer's own past broadcasts. A channel link walks back
    from the newest broadcast through older ones until one works (skipping "offline" reruns,
    very short streams and 24/7 marathons over max_hours); a VOD link is used as it is. Each
    VOD's audio is scanned in low quality and only the best stretches are fetched in good
    quality."""
    os.makedirs(os.path.join(out, "src"), exist_ok=True)
    clips, failed = [], []
    for u in urls:
        page = vod_page(u)
        if page != u or "/videos?" in page or page.rstrip("/").endswith("/videos"):
            try:
                lst = ytdlp_json(page, flat=True, end=max_vods)
            except Exception as ex:
                failed.append(u)
                print("could not list VODs on %s: %s" % (page, ex), file=sys.stderr)
                continue
            ents = [x for x in (lst.get("entries") or []) if x and x.get("url")]
            ok = [x for x in ents if "offline" not in (x.get("title") or "").lower()
                  and 600 <= (x.get("duration") or 3600) <= max_hours * 3600]
            vods = [x["url"].split("#")[0] for x in ok]
            if not vods:
                failed.append(u)
                print("no usable past broadcasts on %s (of %d listed)" % (page, len(ents)), file=sys.stderr)
                continue
        else:
            vods = [u]
        got = []
        for vod in vods:
            try:
                got = vod_moments(vod, out, count, length, max_height)
                break
            except Exception as ex:
                print("could not use VOD %s: %s; trying an older one" % (vod, ex), file=sys.stderr)
        if got:
            clips += got
        else:
            failed.append(u)
    return clips, failed

# ---------- fetch ----------

def fetch(urls, out, count, opts=None, clips=None):
    if not shutil.which("yt-dlp"):
        die("yt-dlp is missing: pip install yt-dlp")
    os.makedirs(os.path.join(out, "src"), exist_ok=True)
    clips = list(clips or [])
    for u in urls:
        if os.path.exists(u):
            dst = os.path.join(out, "src", os.path.basename(u))
            if os.path.abspath(u) != os.path.abspath(dst):
                shutil.copy(u, dst)
            clips.append({"id": os.path.splitext(os.path.basename(u))[0], "file": os.path.abspath(dst), "title": "", "description": "", "url": u})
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
                clips.append({"id": str(info.get("id")), "file": os.path.abspath(f), "title": info.get("title") or "",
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
        if "vod_at" in c:
            w, h, _ = probe(c["file"])
            c["crop"] = [w, h, 0, 0]       # raw stream: no clipper borders to remove
        else:
            c["crop"] = detect_crop(c["file"])
        c["caption"] = ""
    for i, c in enumerate(clips):
        c["still_from"] = clips[(i + 1) % len(clips)]["id"] if len(clips) > 1 else c["id"]
        c["still_at"] = 5
    opts = opts or {}
    job = {"music_volume": 0.25, "clips": clips}
    if any("vod_at" in c for c in clips):
        job["video_zoom"] = 1.0           # raw stream footage: show the whole frame, no punch-in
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
    elif not opts.get("no_outro"):
        job["streamer_outro"] = True
        job["outro_seconds"] = 2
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


FLUENT_PKG = "https://registry.npmjs.org/@lobehub/fluent-emoji-3d/-/fluent-emoji-3d-1.1.0.tgz"


def fluent_emoji(seq):
    """Microsoft's 3D Fluent emoji (MIT; the user's pick, as close to Apple's look as a free set
    gets; Apple's own emoji art is licensed for Apple devices only). Common caption emoji are
    bundled in assets/emoji; any other one comes from the npm package, downloaded once into
    ~/.cache/streamer-clips."""
    from PIL import Image
    code = "-".join("%x" % ord(c) for c in seq)
    alt = "-".join("%x" % ord(c) for c in seq if c != "\ufe0f")
    bundled = os.path.join(HERE, "..", "assets", "emoji")
    cache = os.path.join(os.path.expanduser("~"), ".cache", "streamer-clips", "fluent-emoji-3d")
    for d, ext in ((bundled, ".png"), (os.path.join(cache, "package", "assets"), ".webp")):
        for k in (alt, code):
            f = os.path.join(d, k + ext)
            if os.path.exists(f):
                return Image.open(f).convert("RGBA")
    if not os.path.isdir(os.path.join(cache, "package")) and not os.environ.get("STREAMER_CLIPS_OFFLINE"):
        try:
            os.makedirs(cache, exist_ok=True)
            tgz = os.path.join(cache, "pkg.tgz")
            sh(["curl", "-sSfL", "-o", tgz, FLUENT_PKG])
            sh(["tar", "xzf", tgz, "-C", cache])
            os.remove(tgz)
            return fluent_emoji(seq)
        except Exception as e:
            print("  could not fetch Fluent emoji (%s); using the system emoji font" % e, file=sys.stderr)
    return None


def draw_emoji(path, ch, size):
    from PIL import Image, ImageDraw, ImageFont
    fe = fluent_emoji(ch)
    if fe is not None:
        bbox = fe.getbbox()
        fe = fe.crop(bbox) if bbox else fe
        return fe.resize((round(fe.width * size / fe.height), size), Image.LANCZOS)
    if not path:
        return None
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


CAPCUT_FONTS = [os.path.join(HERE, "..", "..", "ai-clipping-skill", "fonts", "Poppins-ExtraBold.ttf"),
                os.path.join(HERE, "..", "fonts", "TikTokSans.ttf")]


def caption_card(text, job, out, style=None):
    """The caption as a transparent 1080 px wide image. "capcut" (the default, the user's pick):
    CapCut's trending caption look, big heavy white text with a thick black outline and a soft
    drop shadow, no box. "box": TikTok's native look, each line on its own white rounded box."""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    for a, b in (("\u2192", "->"), ("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"'), ("\u2026", "...")):
        text = text.replace(a, b)     # the bundled font is a Latin subset without these
    style = style or job.get("caption_style", "capcut")
    capcut = style == "capcut"
    font = text_font(job)
    if capcut and not job.get("font"):
        fp = next((f for f in CAPCUT_FONTS if os.path.exists(f)), None)
        if fp:
            font = ImageFont.truetype(fp, int(job.get("caption_size", 64)))
    epath = emoji_font()
    esize = 62 if capcut else 50
    maxw, padx, pady, lh = (900, 0, 0, 84) if capcut else (860, 20, 8, 70)
    stroke = 9 if capcut else 0

    def tokens(s):
        # whole emoji sequences (ZWJ joins, skin tones, variation selectors) stay together
        out, cur, i = [], "", 0
        while i < len(s):
            ch = s[i]
            if is_emoji(ch) and ch not in ("\ufe0f", "\u200d"):
                if cur:
                    out.append(("t", cur))
                    cur = ""
                seq = ch
                i += 1
                while i < len(s) and (s[i] in ("\ufe0f", "\u200d") or 0x1F3FB <= ord(s[i]) <= 0x1F3FF
                                      or seq.endswith("\u200d")):
                    seq += s[i]
                    i += 1
                out.append(("e", seq))
                continue
            if ch not in ("\ufe0f", "\u200d"):
                cur += ch
            i += 1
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
    hgt = len(lines) * lh + 20 + (16 if capcut else 0)
    im = Image.new("RGBA", (W, hgt), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if capcut:
        # soft shadow first, under the outlined text
        sh_ = Image.new("RGBA", (W, hgt), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh_)
        for i, line in enumerate(lines):
            toks = tokens(line)
            x = (W - width(toks)) / 2
            for k, v in toks:
                if k == "t":
                    sd.text((x + 4, 10 + i * lh + lh / 2 + 7), v, font=font, fill=(0, 0, 0, 170), anchor="lm",
                            stroke_width=stroke, stroke_fill=(0, 0, 0, 170))
                    x += font.getlength(v)
                else:
                    x += esize + 4
        im.alpha_composite(sh_.filter(ImageFilter.GaussianBlur(6)))
    for i, line in enumerate(lines):
        toks = tokens(line)
        lw = width(toks)
        x0 = (W - lw) / 2
        y0 = 10 + i * lh
        if not capcut:
            d.rounded_rectangle([x0 - padx, y0, x0 + lw + padx, y0 + lh - 2], radius=16, fill=(255, 255, 255, 255))
        x = x0
        for k, v in toks:
            if k == "t":
                if capcut:
                    d.text((x, y0 + lh / 2), v, font=font, fill=(255, 255, 255), anchor="lm",
                           stroke_width=stroke, stroke_fill=(0, 0, 0))
                else:
                    d.text((x, y0 + lh / 2), v, font=font, fill=(0, 0, 0), anchor="lm")
                x += font.getlength(v)
            else:
                e = draw_emoji(epath, v, esize)
                if e is not None:
                    im.alpha_composite(e, (int(x + 2), int(y0 + (lh - e.height) / 2)))
                x += esize + 4
    im.save(out)
    return hgt


def still_card(src, maxw, maxh, out):
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.open(src).convert("RGB")
    im.thumbnail((maxw, maxh))
    b, r = 0, 28                         # no frame: just the picture with rounded corners and a shadow
    card = Image.new("RGBA", (im.width + 2 * b + 40, im.height + 2 * b + 40), (0, 0, 0, 0))
    shadow = Image.new("RGBA", card.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([20, 28, card.width - 20, card.height - 12], radius=r, fill=(0, 0, 0, 140))
    card.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(12)))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius=r, fill=255)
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


def loudest_window_avoiding(path, length, avoid=None):
    """Like loudest_window, but skips a [start, end] stretch already used in the main clip."""
    import numpy as np
    _, _, dur = probe(path)
    if not has_audio(path) or dur <= length:
        return 0.0
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(float)
    step = 2000                                   # a quarter second
    e = np.array([np.sqrt(np.mean(a[i:i + step] ** 2)) for i in range(0, max(1, len(a) - step), step)])
    n = max(1, int(length * 4))
    if len(e) <= n:
        return 0.0
    sums = np.convolve(e, np.ones(n), mode="valid")
    if avoid:
        for i in range(len(sums)):
            t0, t1 = i / 4.0, i / 4.0 + length
            if t0 < avoid[1] and t1 > avoid[0]:
                sums[i] = -1
    if sums.max() < 0:
        return 0.0
    return float(np.argmax(sums)) / 4


# ---------- edit effects (sound effects are synthesized here, so they carry no rights) ----------

def sfx_boom(out):
    """A deep 'boom' hit for the reaction moment: a falling sine thud with a soft clip."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
        "aevalsrc='0.9*(sin(2*PI*(42*t+9*(1-exp(-8*t))))+0.35*sin(4*PI*(42*t+9*(1-exp(-8*t)))))"
        "*exp(-2.6*t)':s=44100:d=1.4",
        "-af", "asoftclip=type=tanh,lowpass=f=1100,aecho=0.8:0.5:45:0.25,volume=0.9", "-ac", "2", out])


def sfx_whoosh(out):
    """A short rising air whoosh for the open and for the cut to the end moment."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anoisesrc=d=0.5:c=pink:a=0.7",
        "-af", "highpass=f=350,lowpass=f=4500,afade=t=in:d=0.35:curve=exp,afade=t=out:st=0.35:d=0.15,volume=0.55",
        "-ac", "2", "-ar", "44100", out])


def sfx_scratch(out):
    """A record-scratch stop: two fast filtered noise sweeps."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
        "aevalsrc='0.8*sin(2*PI*(300*t+2600*t*t*(1-t/0.5)))*(1-t/0.5)*(0.6+0.4*sin(2*PI*38*t))':s=44100:d=0.5",
        "-af", "highpass=f=200,asoftclip=type=tanh,volume=0.8", "-ac", "2", out])


def sfx_ding(out):
    """A bright 'ding' for a punchline or a reveal."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
        "aevalsrc='(0.6*sin(2*PI*1568*t)+0.3*sin(2*PI*3136*t)+0.15*sin(2*PI*4704*t))*exp(-4*t)':s=44100:d=1.2",
        "-af", "volume=0.7", "-ac", "2", out])


def sfx_riser(out, secs=0.9):
    """A rising tone plus noise that builds into the boom."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
        "aevalsrc='0.35*sin(2*PI*(180*t+500*t*t/%.2f))*(t/%.2f)':s=44100:d=%.2f" % (secs, secs, secs),
        "-af", "afade=t=in:d=%.2f:curve=exp,volume=0.8" % secs, "-ac", "2", out])


def sfx_horn(out):
    """A short brassy party-horn blast (stacked saw-ish tones), for hype moments."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
        "aevalsrc='0.25*(sin(2*PI*466*t)+0.6*sin(2*PI*932*t)+0.4*sin(2*PI*1398*t)+0.3*sin(2*PI*587*t)"
        "+0.2*sin(2*PI*1174*t))*(1-exp(-40*t))*if(lt(t,0.55),1,exp(-12*(t-0.55)))':s=44100:d=0.8",
        "-af", "asoftclip=type=tanh,volume=0.8", "-ac", "2", out])


SFX = {"boom": sfx_boom, "whoosh": sfx_whoosh, "scratch": sfx_scratch, "ding": sfx_ding,
       "riser": sfx_riser, "horn": sfx_horn}


def peak_time(src, start, dur):
    """Seconds into the used stretch where the reaction peaks (the loudest half second), or None."""
    import numpy as np
    if not has_audio(src) or dur < 4:
        return None
    e = energy_track(src, step=0.25)
    a, b = int((start + 1.2) / 0.25), int((start + dur - 1.5) / 0.25)
    if b - a < 2 or b > len(e):
        b = min(b, len(e))
        if b - a < 2:
            return None
    w = np.convolve(e[a:b], np.ones(2) / 2, mode="valid")
    return max(0.0, (a + int(np.argmax(w))) * 0.25 - start - 0.1)


def streamer_outro(src, crop, at, secs, out, whoosh=None, fill=False):
    """A short moment of the same streamer as a full-screen end card: the cropped clip fills the
    width over a blurred copy of itself, with its own sound. Real footage only."""
    cw, ch, cx, cy = crop
    fc = ("[0:v]crop=%d:%d:%d:%d,split[a1][a2];[a1]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
          "boxblur=30:2,eq=brightness=-0.08[bg];[a2]%s,setsar=1[fg];"
          "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p[v]"
          % (cw, ch, cx, cy, W, H, W, H,
             # the whole picture fits (the user wants nothing cut off); fill=True punches wide
             # footage in to a big centre box instead
             "scale=-2:820,crop=min(iw\\,%d):820" % W if (cw > ch and fill) else
             "scale=%d:%d:force_original_aspect_ratio=decrease" % (W, H)))
    ins = ["-ss", "%.3f" % at, "-t", "%.3f" % secs, "-i", src]
    if has_audio(src):
        alab = "0:a"
    else:
        ins += ["-f", "lavfi", "-t", "%.3f" % secs, "-i", "anullsrc=r=44100:cl=stereo"]
        alab = "1:a"
    if whoosh:
        ins += ["-i", whoosh]
        fc += ";[%s]aformat=sample_rates=44100:channel_layouts=stereo[oa0];[%d:a]aformat=sample_rates=44100:channel_layouts=stereo[ow];" \
              "[oa0][ow]amix=inputs=2:duration=first:normalize=0[oa]" % (alab, ins.count("-i") - 1)
        amap = ["-map", "[oa]"]
    else:
        amap = ["-map", alab]
    sh(["ffmpeg", "-y", "-loglevel", "error"] + ins + ["-filter_complex", fc, "-map", "[v]"] + amap +
       ["-c:v", "libx264", "-preset", "medium", "-crf", "21", "-c:a", "aac", "-ar", "44100", "-ac", "2", out])


# ---------- caption voiceover ----------

VO_VOICE = "BRruTxiLM2nszrcCIpz1"      # ElevenLabs library voice "Goofy Cartoon Kid" (a stock voice, not a clone)


def speakable(text):
    """The caption without emoji, for reading aloud."""
    out = "".join(ch for ch in text if not is_emoji(ch) and ch not in "\ufe0f\u200d")
    return " ".join(out.replace(" vs ", " versus ").split())


def make_voiceover(text, path, voice=VO_VOICE, model="eleven_v3"):
    """Read the caption with ElevenLabs' text-to-speech API (needs ELEVENLABS_API_KEY and
    api.elevenlabs.io reachable). Returns the file, or None when that isn't available."""
    import urllib.request
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key or not text:
        return None
    req = urllib.request.Request("https://api.elevenlabs.io/v1/text-to-speech/%s?output_format=mp3_44100_128" % voice,
                                 data=json.dumps({"text": text, "model_id": model}).encode("utf-8"),
                                 headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as fh:
            fh.write(r.read())
        return path
    except Exception as ex:
        print("voiceover skipped (%s)" % ex, file=sys.stderr)
        return None


# ---------- signature end card (the account's own sign-off) ----------

BRAND_DEFAULTS = {"handle": "@tantfa", "tagline": "follow for daily {streamer} clips 😭",
                  "kicker": "THANKS FOR WATCHING", "style": "epic", "color": "#FFE03A",
                  "text_color": "#111111", "seconds": 4.5}


def brand_settings(job):
    """The sign-off settings: job.json "brand" over ~/.streamer-clips-brand.json over defaults,
    so the handle is set once per machine and every run picks it up."""
    b = dict(BRAND_DEFAULTS)
    home = os.path.join(os.path.expanduser("~"), ".streamer-clips-brand.json")
    if os.path.exists(home):
        try:
            with open(home, encoding="utf-8") as fh:
                b.update(json.load(fh))
        except ValueError:
            pass
    if isinstance(job.get("brand"), dict):
        b.update(job["brand"])
    return b


def brand_badge(b, streamer, job, out):
    """The card's graphics on a transparent 1080x1920 sheet: a small kicker, the handle on a
    bold coloured pill, and the tagline in the same caption style as the clip."""
    from PIL import Image, ImageDraw, ImageFont
    sheet = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(sheet)
    base = text_font(job)
    path = getattr(base, "path", None)
    def font(size):
        return ImageFont.truetype(path, size) if path else ImageFont.load_default(size=size)
    def hexrgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    handle = b["handle"]
    f = font(110)
    while d.textlength(handle, font=f) > W - 220 and f.size > 50:
        f = font(f.size - 6)
    tw = d.textlength(handle, font=f)
    pw, ph = int(tw + 120), int(f.size * 1.55)
    px, py = (W - pw) // 2, 820
    d.rounded_rectangle([px + 10, py + 14, px + pw + 10, py + ph + 14], radius=ph // 2, fill=(0, 0, 0, 150))
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=ph // 2, fill=hexrgb(b["color"]))
    d.text((W // 2, py + ph // 2), handle, font=f, fill=hexrgb(b["text_color"]), anchor="mm")
    if b.get("kicker"):
        fk = font(46)
        d.text((W // 2, py - 48), b["kicker"].upper(), font=fk, fill=(255, 255, 255, 235), anchor="mm",
               stroke_width=3, stroke_fill=(0, 0, 0, 200))
    tag = (b.get("tagline") or "").replace("{streamer}", streamer or "").strip()
    if tag:
        tmp = out + ".tag.png"
        caption_card(tag, job, tmp)
        t = Image.open(tmp).convert("RGBA")
        sheet.alpha_composite(t, (0, py + ph + 40))
        os.remove(tmp)
    sheet.save(out)


def sfx_sting(out, secs):
    """The account's sound logo: a quick rising three-note pluck into a bright held note, over a
    soft whoosh. Synthesized, so it is the account's own."""
    notes = [(0.00, 659.25), (0.09, 830.61), (0.18, 987.77), (0.27, 1318.51)]
    expr = "+".join("%s*sin(2*PI*%.2f*(t-%.2f))*exp(-%s*(t-%.2f))*gte(t,%.2f)"
                    % ("0.55" if i < 3 else "0.7", f, t0, "9" if i < 3 else "3.2", t0, t0)
                    for i, (t0, f) in enumerate(notes))
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "aevalsrc='%s':s=44100:d=%.2f" % (expr, secs),
        "-f", "lavfi", "-i", "anoisesrc=d=0.35:c=pink:a=0.5",
        "-filter_complex", "[0:a]aecho=0.8:0.6:70:0.3,volume=0.8[n];[1:a]highpass=f=500,lowpass=f=5000,"
        "afade=t=in:d=0.25:curve=exp,afade=t=out:st=0.25:d=0.1,volume=0.5[w];"
        "[n][w]amix=inputs=2:duration=first:normalize=0,afade=t=out:st=%.2f:d=0.25" % max(0, secs - 0.25),
        "-ac", "2", out])


def brand_card(prev, b, streamer, job, out):
    """The sign-off clip: the last frame before it, blurred and darkened, with the badge
    bouncing in from below and the sound logo."""
    tmp = tempfile.mkdtemp()
    still, badge, sting = (os.path.join(tmp, n) for n in ("last.png", "badge.png", "sting.wav"))
    sh(["ffmpeg", "-y", "-loglevel", "error", "-sseof", "-0.1", "-i", prev, "-frames:v", "1", "-update", "1", still])
    if b.get("style", "epic") == "epic":
        # the 2016-YouTube-style outro: 3D handle slam, rays, flare, sparks, FOLLOW button, drop
        sys.path.insert(0, HERE)
        from epic_outro import render_epic_outro
        tag = (b.get("tagline") or "").replace("{streamer}", streamer or "").strip()
        tagpng = os.path.join(tmp, "tag.png")
        if tag:
            caption_card(tag, job, tagpng)
        fonts = [b.get("font"), os.path.join(HERE, "..", "..", "ai-clipping-skill", "fonts", "Poppins-ExtraBold.ttf"),
                 getattr(text_font(job), "path", None)]
        fp = next((f for f in fonts if f and os.path.exists(f)), None)
        render_epic_outro(still, out, handle=b["handle"], tagline=tag, kicker=b.get("kicker") or "",
                          font_path=fp, tagline_png=tagpng if tag else None, secs=float(b.get("seconds", 4.5)))
        shutil.rmtree(tmp, ignore_errors=True)
        return
    brand_badge(b, streamer, job, badge)
    secs = float(b.get("seconds", 1.6))
    sfx_sting(sting, secs)
    fc = ("[0:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,boxblur=25:2,eq=brightness=-0.25,"
          "setsar=1,fps=30[bg];[1:v]format=rgba,fade=t=in:st=0:d=0.12:alpha=1[bd];"
          "[bg][bd]overlay=0:'320*exp(-7*t)*cos(15*t)':eval=frame,format=yuv420p[v]" % (W, H, W, H))
    sh(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "%.2f" % secs, "-i", still,
        "-loop", "1", "-t", "%.2f" % secs, "-i", badge, "-i", sting, "-filter_complex", fc,
        "-map", "[v]", "-map", "2:a", "-t", "%.2f" % secs, "-c:v", "libx264", "-preset", "medium", "-crf", "21",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", out])
    shutil.rmtree(tmp, ignore_errors=True)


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

def asset(job, key, names):
    """A media file the user keeps outside this public repo (an outro video, a sound effect):
    job.json or ~/.streamer-clips-brand.json can name it under `key`; otherwise the first of
    `names` found in $STREAMER_CLIPS_ASSETS, ~/.streamer-clips-assets or the skill's assets/ is used."""
    b = brand_settings(job) if key else {}
    p = (job.get(key) or b.get(key)) if key else None
    if p:
        p = os.path.expanduser(p)
        if os.path.exists(p):
            return p
        print("  %s %s not found" % (key, p), file=sys.stderr)
    dirs = [os.environ.get("STREAMER_CLIPS_ASSETS"), os.path.join(os.path.expanduser("~"), ".streamer-clips-assets"),
            os.path.join(HERE, "..", "assets")]
    for d in dirs:
        for n in names:
            if d and os.path.exists(os.path.join(d, n)):
                return os.path.join(d, n)
    return None


# meme sounds the user supplied (YouTube sound-effect uploads), kept in assets/; use them by name
# in a clip's "sfx" list. vine_boom / vine_boom2: something strange or random just happened.
# get_out: someone says or does something so wild / cringe the room wants them gone.
MEME_ASSETS = {"vine_boom": ("weird.wav", "vine-boom.wav"), "vine_boom2": ("weird2.wav",),
               "get_out": ("get-out.wav",)}


def prep_weird_sfx(src, out):
    """The "something strange just happened" hit (the user's vine boom): leading silence cut,
    at most 2.5 s, as a wav."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vn", "-af",
        "silenceremove=start_periods=1:start_threshold=-45dB,atrim=0:2.5,afade=t=out:st=2.2:d=0.3",
        "-ar", "44100", "-ac", "2", out])
    return out


def video_outro(src, last_frame_src, out, job):
    """The user's own outro video in place of the generated sign-off: fitted to the 1080 px width
    over a blurred copy of the clip's last frame (a 16:9 template is never cropped), with its own
    sound. "outro_video_zoom" > 1 punches in (cutting the sides) to fill more of the frame, and
    "outro_video_cut" = [x, y, w, h] (in the template's pixels) blanks out a box with the blurred
    background, for a name baked into the template."""
    tmp = tempfile.mkdtemp()
    still = os.path.join(tmp, "last.png")
    sh(["ffmpeg", "-y", "-loglevel", "error", "-sseof", "-0.1", "-i", last_frame_src, "-frames:v", "1", "-update", "1", still])
    b = brand_settings(job)
    zoom = max(1.0, float(job.get("outro_video_zoom", b.get("outro_video_zoom", 1.0))))
    cut = job.get("outro_video_cut", b.get("outro_video_cut"))
    vw, vh, vd = probe(src)
    sw = round(W * zoom / 2) * 2
    shh = round(vh * sw / vw / 2) * 2
    fg = "[1:v]fps=30,"
    if cut:
        x, y, w, h = [int(v) for v in cut]
        fg += "split[s1][s2];[s2]crop=%d:%d:%d:%d,boxblur=20:3[cb];[s1][cb]overlay=%d:%d," % (w, h, x, y, x, y)
    fg += "scale=%d:%d,crop=%d:%d,setsar=1[fg]" % (sw, shh, min(W, sw), min(shh, H))
    # background: the template itself, filled to 9:16, blurred and darkened, so its colour flashes
    # light up the whole screen (the clip's last frame stays underneath where the template is black)
    fc = ("[0:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,boxblur=30:2,eq=brightness=-0.35,"
          "setsar=1,fps=30,format=gbrp[still];[1:v]fps=30,split[tv][tb];[tb]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
          "boxblur=40:3,eq=brightness=-0.05:saturation=1.3,setsar=1,format=gbrp[tbg];[still][tbg]blend=all_mode=screen:shortest=1[bg];"
          "%s;[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,format=yuv420p[v]" % (W, H, W, H, W, H, W, H, fg.replace("[1:v]fps=30,", "[tv]")))
    audio = ["-map", "1:a"] if has_audio(src) else []
    if not audio:
        fc += ";anullsrc=r=44100:cl=stereo,atrim=0:%.2f[sa]" % vd
        audio = ["-map", "[sa]"]
    secs = float(job.get("outro_video_seconds", b.get("outro_video_seconds", vd)))
    sh(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "%.2f" % secs, "-i", still, "-t", "%.2f" % secs, "-i", src,
        "-filter_complex", fc, "-map", "[v]"] + audio + ["-t", "%.2f" % secs, "-c:v", "libx264", "-preset", "medium",
        "-crf", "20", "-c:a", "aac", "-ar", "44100", "-ac", "2", out])
    shutil.rmtree(tmp, ignore_errors=True)


LOUDNESS = -8.0          # integrated LUFS of the finished file: phone-loud (the user asked for a bit louder than -9)
TRUE_PEAK = -1.0         # dBTP ceiling, so the AAC encode and TikTok's re-encode don't clip


def master_audio(path, target=LOUDNESS, peak=TRUE_PEAK):
    """Make the finished file loud and even: a gentle compressor lifts quiet talk, then two-pass
    loudnorm sets the whole file to `target` LUFS with a true-peak limit. Video is copied."""
    import json as _json
    pre = "acompressor=threshold=-22dB:ratio=3:attack=5:release=150:makeup=3"
    ln = "loudnorm=I=%.1f:TP=%.1f:LRA=7" % (target, peak)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
                        pre + "," + ln + ":print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    err = r.stderr
    m = _json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    ln2 = (ln + ":measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true"
           % (m["input_i"], m["input_tp"], m["input_lra"], m["input_thresh"], m["target_offset"]))
    tmp = path + ".loud.mp4"
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-map", "0:v", "-map", "0:a", "-c:v", "copy",
        "-af", pre + "," + ln2 + ",alimiter=limit=%.4f:level=false,aresample=44100" % (10 ** (peak / 20)),
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k", "-movflags", "+faststart", tmp])
    os.replace(tmp, path)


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
        use_still = bool(job.get("still", False))
        fill_frame = bool(c.get("fill_frame", job.get("fill_frame", False)))
        whole = not use_still and not fill_frame
        cap_top = int(job.get("caption_top", CAPTION_TOP if use_still else CAPTION_TOP_BIG))
        if use_caps:
            cap_h = caption_card(c["caption"], job, os.path.join(tmp, "cap.png"))
            vtop = cap_top + cap_h + 20
        else:
            Image.new("RGBA", (2, 2), (0, 0, 0, 0)).save(os.path.join(tmp, "cap.png"))
            cap_h = 2
            vtop = 260
        vtop += int(job.get("video_offset", VIDEO_OFFSET if use_still else VIDEO_OFFSET_BIG))
        # the clip is the main thing on screen: full width, punched in a little on wide footage
        # (the sides are trimmed, never squeezed), up to VIDEO_MAX_H tall
        if use_still:
            zoom = float(job.get("video_zoom", 1.3 if cw > ch * 1.05 else 1.0))
            maxh_default, growh_default = VIDEO_MAX_H, VIDEO_GROW_H
        else:
            # no still. Default ("whole_frame", the user's call): the WHOLE picture stays in, nothing
            # is cropped off; wide footage fits the full width (smaller on screen, blurred copy above
            # and below) and a tall clip is narrowed rather than trimmed. "fill_frame": true on the
            # job or a clip punches wide footage in until it is BIG_H tall instead (sides trimmed).
            maxh_default = min(int(job.get("video_max_height", BIG_H)), int(job.get("video_bottom", BIG_BOTTOM)) - vtop)
            growh_default = maxh_default
            if fill_frame:
                fill = max(1.0, maxh_default * cw / ch / W) if cw > ch * 1.05 else 1.0
                zoom = max(fill, float(job.get("video_zoom", 1.0)))
            else:
                zoom = 1.0
        # full screen width when it fits. A tall clip first grows (up to video_grow_height, the
        # still gets smaller), then loses at most max_trim of its height top and bottom (a bit
        # more from the bottom, where faces rarely are). If that is still not enough, the clip is
        # narrowed instead of cut further, with the blurred copy filling the sides, so what
        # happens in the clip stays visible.
        sw = round(W * max(1.0, zoom) / 2) * 2
        sh_full = round(ch * sw / cw / 2) * 2
        maxh = int(job.get("video_max_height", maxh_default)) if use_still else maxh_default
        growh = max(maxh, int(job.get("video_grow_height", growh_default)))
        max_trim = min(0.9, max(0.0, float(job.get("max_trim", 0.0 if whole else MAX_TRIM))))
        if zoom > 1.0:
            # wide footage punched in: the sides are trimmed by the zoom already
            vh, vw = min(sh_full, maxh), W
        elif sh_full <= maxh:
            vh, vw = sh_full, W
        elif sh_full * (1 - max_trim) <= growh:
            vh, vw = min(sh_full, growh), W
        else:
            vh = growh
            sh_full = round(growh / (1 - max_trim) / 2) * 2
            sw = round(cw * sh_full / ch / 2) * 2
            vw = sw
        if whole and "caption_top" not in job:
            # a smaller, whole-frame clip: centre the caption + clip block a little above the middle
            # (where clip pages put it) instead of leaving it hanging under the top tabs
            block = (vtop - cap_top) + vh
            shift = max(0, int((H - block) / 2 - 90) - cap_top)
            cap_top += shift
            vtop += shift
        stop = vtop + vh + 10
        room = SAFE_BOTTOM - stop
        use_fx = job.get("fx", True) and c.get("fx", True)
        peak = None
        if use_fx:
            weird0 = c.get("weird_at")
            weird0 = weird0[0] if isinstance(weird0, list) and weird0 else weird0
            peak = float(c["fx_at"]) if "fx_at" in c else (float(weird0) if weird0 is not None else peak_time(src, start, dur))
            c["fx_peak"] = None if peak is None else round(peak, 2)
        # the caption pops in (70% -> 110% -> 100% in 0.22 s), like CapCut's "pop" text animation
        pop = ("format=rgba,scale=w='trunc(iw*if(lt(t,0.12),0.7+0.4*t/0.12,if(lt(t,0.22),1.1-(t-0.12),1))/2)*2':"
               "h=-2:eval=frame" if use_caps and job.get("caption_pop", True) else "format=rgba")
        inputs = ["-ss", "%.3f" % start, "-t", "%.3f" % dur, "-i", src,
                  "-loop", "1", "-framerate", "30", "-t", "%.3f" % dur, "-i", os.path.join(tmp, "cap.png")]
        fc = ("[0:v]%s,split[a1][a2];[a1]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
              "boxblur=30:2,eq=brightness=-0.08[bg];[a2]scale=%d:%d,crop=%d:%d:(iw-ow)*%.3f:(ih-oh)*0.35,setsar=1%s[fg];"
              "[bg][fg]overlay=(W-w)/2:%d[b1];[1:v]%s[cp];[b1][cp]overlay=(W-w)/2:%d-(h-%d)/2:eval=frame:shortest=1[b2]"
              % (crop, W, H, W, H, sw, sh_full, vw, vh, min(1.0, max(0.0, float(c.get("focus_x", 0.5)))), "", vtop,
                 pop, cap_top, cap_h))
        last = "b2"
        sid = c.get("still_from") or c["id"]
        if room > 140 and sid in byid and use_still:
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
        snd = c.get("sound_file") or job.get("sound_file")
        if snd:
            snd = snd if os.path.isabs(snd) else os.path.join(base, snd)
            if os.path.exists(snd):
                # a royalty-free or licensed track the user supplied (never a ripped TikTok sound)
                sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(float(c.get("sound_at", 0))), "-i", snd,
                    "-t", "%.3f" % dur, "-af", "afade=t=in:d=0.5,afade=t=out:st=%.3f:d=1" % max(0, dur - 1),
                    "-ar", "44100", "-ac", "2", music])
            else:
                print("  sound_file %s not found, using the generated track" % snd, file=sys.stderr)
        mi = sum(1 for x in inputs if x == "-i")
        inputs += ["-i", music]
        vol = float(job.get("music_volume", 0.25))
        if not job.get("music", True):
            fc += ";[0:a]anull[am]" if has_audio(src) else ";[%d:a]volume=0[am]" % mi
        elif has_audio(src):
            fc += ";[0:a]volume=1.0[va];[%d:a]volume=%.3f[ba];[va][ba]amix=inputs=2:duration=first:normalize=0[am]" % (mi, vol)
        else:
            fc += ";[%d:a]volume=%.3f[am]" % (mi, vol)
        vo = None
        if job.get("voiceover", True) and c.get("voiceover", True) and use_caps:
            vf = c.get("voiceover_file")
            if vf and not os.path.isabs(vf):
                vf = os.path.join(base, vf)
            if vf and os.path.exists(vf):
                vo = vf
            else:
                vo = make_voiceover(speakable(c.get("caption", "")), os.path.join(tmp, "vo.mp3"),
                                    voice=job.get("voice_id", VO_VOICE))
                if vo:
                    keep = os.path.join(base, "src", "%s-vo.mp3" % c["id"])
                    shutil.copy(vo, keep)
                    c["voiceover_file"] = keep
        if vo:
            # the caption read aloud from the first frame; the clip and music duck under it
            vod = min(probe_audio_len(vo), dur - 0.5)
            vi = sum(1 for x in inputs if x == "-i")
            inputs += ["-i", vo]
            fc += (";[am]volume='if(lt(t,%.2f),0.22,1)':eval=frame[amd];[%d:a]loudnorm=I=-11:TP=-1.5,"
                   "aformat=sample_rates=44100:channel_layouts=stereo,volume=%.2f,atrim=0:%.2f[vo];"
                   "[amd][vo]amix=inputs=2:duration=first:normalize=0[am2]"
                   % (vod + 0.15, vi, float(job.get("voiceover_volume", 1.6)), vod))
            amlabel = "am2"
        else:
            amlabel = "am"
        # the user's "something strange just happened" sound (vine boom): on every clip, at
        # "weird_at" (a second or a list of seconds the agent picked for the strangest or most
        # random moment), else on the reaction peak, else 40% in. It replaces the synthesized boom.
        # two vine booms the user picked: clips take turns so a batch doesn't repeat one sound
        ci = [x["id"] for x in job["clips"]].index(c["id"])
        variant = c.get("weird_sound") or ("vine_boom2" if ci % 2 else "vine_boom")
        weird_src = asset(job, "weird_sfx", ()) or asset({}, "", MEME_ASSETS.get(variant, MEME_ASSETS["vine_boom"])) \
            or asset({}, "", MEME_ASSETS["vine_boom"])
        weird_times = []
        if weird_src and job.get("weird", True) and c.get("weird", True):
            wa = c.get("weird_at")
            weird_times = [float(x) for x in (wa if isinstance(wa, list) else [wa])] if wa is not None else \
                [peak if peak is not None else dur * 0.4]
            weird_times = [x for x in weird_times if 0 <= x < dur - 0.2] or [dur * 0.4]
            c["weird_used"] = [round(x, 2) for x in weird_times]
        if use_fx:
            # whoosh on the open, boom on the reaction peak
            wh, bo = os.path.join(tmp, "whoosh.wav"), os.path.join(tmp, "boom.wav")
            sfx_whoosh(wh)
            sfx_boom(bo)
            if weird_times:
                prep_weird_sfx(weird_src, bo)
                peak = weird_times[0]
            wi = sum(1 for x in inputs if x == "-i")
            inputs += ["-i", wh, "-i", bo]
            parts = ["[%d:a]volume=0.8[sw]" % wi]
            mix = "[%s][sw]" % amlabel
            n = 2
            if peak is not None:
                ms = int(peak * 1000)
                parts.append("[%d:a]adelay=%d|%d,volume=%.2f[sb]" % (wi + 1, ms, ms, float(job.get("sfx_volume", 0.9))))
                mix += "[sb]"
                n = 3
            extra = [list(x) for x in c.get("sfx", [])] + [["weird", x] for x in weird_times[1:]]
            if peak is not None and peak > 1.2 and job.get("riser", True):
                extra.append(["riser", peak - 0.9])
            for k, (name, at) in enumerate(extra):
                if name == "weird":
                    f = prep_weird_sfx(weird_src, os.path.join(tmp, "weird%d.wav" % k))
                elif name in MEME_ASSETS and asset({}, "", MEME_ASSETS[name]) and 0 <= float(at) < dur:
                    # the user's own meme sounds (vine booms, "GET OUT") from assets/
                    f = prep_weird_sfx(asset({}, "", MEME_ASSETS[name]), os.path.join(tmp, "meme%d.wav" % k))
                elif name not in SFX or not 0 <= float(at) < dur:
                    print("  unknown sound or time %r on %s, skipped" % ([name, at], c["id"]), file=sys.stderr)
                    continue
                else:
                    f = os.path.join(tmp, "sfx%d.wav" % k)
                    SFX[name](f)
                xi = sum(1 for x in inputs if x == "-i")
                inputs += ["-i", f]
                ms = int(float(at) * 1000)
                parts.append("[%d:a]adelay=%d|%d,volume=%.2f[sx%d]" % (xi, ms, ms, float(job.get("sfx_volume", 0.9)), k))
                mix += "[sx%d]" % k
                n += 1
            fc += ";" + ";".join(parts) + ";%samix=inputs=%d:duration=first:normalize=0[a]" % (mix, n)
        elif weird_times:
            parts, mix = [], "[%s]" % amlabel
            for k, at in enumerate(weird_times):
                f = prep_weird_sfx(weird_src, os.path.join(tmp, "weird%d.wav" % k))
                xi = sum(1 for x in inputs if x == "-i")
                inputs += ["-i", f]
                ms = int(at * 1000)
                parts.append("[%d:a]adelay=%d|%d,volume=%.2f[wx%d]" % (xi, ms, ms, float(job.get("sfx_volume", 0.9)), k))
                mix += "[wx%d]" % k
            fc += ";" + ";".join(parts) + ";%samix=inputs=%d:duration=first:normalize=0[a]" % (mix, len(weird_times) + 1)
        else:
            fc += ";[%s]anull[a]" % amlabel
        out = os.path.join(outdir, "%s.mp4" % c["id"])
        outro = c.get("outro")
        if outro == "streamer" or (not outro and job.get("streamer_outro")):
            # a funny ~2 s moment of the same streamer from another of their clips: the loudest
            # stretch (laughing, yelling) unless "outro_from" / "outro_at" say otherwise
            real = [x for x in job["clips"] if x["id"] != c["id"] and not x.get("skip")]
            pick = byid.get(c.get("outro_from")) if c.get("outro_from") else None
            if pick is None:
                k = [x["id"] for x in job["clips"] if not x.get("skip")].index(c["id"])
                pick = real[(k + 1) % len(real)] if real else c
            osrc = pick["file"] if os.path.isabs(pick["file"]) else os.path.join(base, pick["file"])
            secs = float(job.get("outro_seconds", 2))
            avoid = c["used"] if pick is c else None
            oat = float(c["outro_at"]) if "outro_at" in c else loudest_window_avoiding(osrc, secs, avoid)
            c["outro_used"] = [pick["id"], round(oat, 2)]
            outro = os.path.join(tmp, "outro.mp4")
            wh2 = None
            if use_fx:
                wh2 = os.path.join(tmp, "whoosh2.wav")
                sfx_whoosh(wh2)
            streamer_outro(osrc, pick["crop"], oat, secs, outro, whoosh=wh2, fill=bool(job.get("fill_frame", False)))
        main = os.path.join(tmp, "main.mp4") if (outro or c.get("montage") or (job.get("brand_card", True) and c.get("brand_card", True))) else out
        sh(["ffmpeg", "-y", "-loglevel", "error"] + inputs + ["-filter_complex", fc, "-map", "[%s]" % last,
            "-map", "[a]", "-r", "30", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "160k", "-movflags", "+faststart", "-shortest", main])
        use_brand = job.get("brand_card", True) and c.get("brand_card", True)
        for k, m in enumerate(c.get("montage", [])):
            # [clip id, second, length]: hard cuts of other moments, like edit pages build a payoff
            mid, mat, msecs = m[0], float(m[1]), float(m[2]) if len(m) > 2 else 1.5
            if mid not in byid:
                print("  montage clip %s not in job, skipped" % mid, file=sys.stderr)
                continue
            mc = byid[mid]
            msrc = mc["file"] if os.path.isabs(mc["file"]) else os.path.join(base, mc["file"])
            piece, nxt = os.path.join(tmp, "m%d.mp4" % k), os.path.join(tmp, "mm%d.mp4" % k)
            streamer_outro(msrc, mc["crop"], mat, msecs, piece, fill=bool(job.get("fill_frame", False)))
            append_outro(main, piece, nxt, keep_sound=True)
            main = nxt
        if outro:
            joined = os.path.join(tmp, "joined.mp4") if use_brand else out
            append_outro(main, outro if os.path.isabs(outro) else os.path.join(base, outro), joined,
                         keep_sound=job.get("outro_sound", True))
        else:
            joined = main
        if use_brand:
            # the account's sign-off after everything else
            card = os.path.join(tmp, "brand.mp4")
            streamer = job.get("streamer") or c.get("uploader") or ""
            ov = asset(job, "outro_video", ("outro.mp4", "outro.mov"))
            if ov:
                # the user's own outro video (default when one is set up), else the generated card
                video_outro(ov, joined, card, job)
            else:
                brand_card(joined, brand_settings(job), streamer, job, card)
            if joined == out:
                os.replace(out, os.path.join(tmp, "nobrand.mp4"))
                joined = os.path.join(tmp, "nobrand.mp4")
            append_outro(joined, card, out, keep_sound=True)
        elif joined != out:
            shutil.move(joined, out)
        if job.get("loudness", LOUDNESS) is not False:
            master_audio(out, float(job.get("loudness", LOUDNESS)))
        shutil.rmtree(tmp, ignore_errors=True)
        done.append(out)
        print("ok  " + out)
    posts = [(c["id"], c.get("post_caption") or c.get("caption") or "", c.get("suggested_sound"))
             for c in job["clips"] if not c.get("skip") and os.path.join(outdir, "%s.mp4" % c["id"]) in done]
    if posts:
        with open(os.path.join(outdir, "captions.txt"), "w", encoding="utf-8") as fh:
            for cid, text, snd in posts:
                fh.write("%s.mp4\n%s\n" % (cid, text))
                if snd:
                    fh.write("Sound to add in TikTok when posting: %s\n" % snd)
                fh.write("\n")
    print("%d clip(s) rendered in %s. Nothing was posted." % (len(done), outdir))
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "run", "vod"):
        p = sub.add_parser(name)
        p.add_argument("urls", nargs="+")
        p.add_argument("--out", required=True)
        p.add_argument("--count", type=int, default=5)
        p.add_argument("--max-seconds", type=float, help="shorten each clip to its most active stretch of this length")
        p.add_argument("--outros", help="folder of end videos; clip 1 gets the first, clip 2 the second, ...")
        p.add_argument("--mute-outros", action="store_true", help="drop the outros' own sound")
        p.add_argument("--no-outro", action="store_true", help="no end clip (default: a 2 s moment of the same streamer)")
        p.add_argument("--no-captions", action="store_true", help="no caption box on the clips")
        p.add_argument("--no-music", action="store_true", help="no background track, the clip's own sound only")
        if name == "vod":
            p.add_argument("--fallback", nargs="*", default=[],
                           help="clip links (e.g. the streamer's TikTok) used when no VOD works")
    p = sub.add_parser("brand", help="save the account's sign-off settings once for every run")
    p.add_argument("--handle")
    p.add_argument("--tagline")
    p.add_argument("--kicker")
    p.add_argument("--color")
    p.add_argument("--text-color")
    p = sub.add_parser("render")
    p.add_argument("job")
    a = ap.parse_args()
    opts = {}
    if a.cmd not in ("render", "brand"):
        opts = {"max_seconds": a.max_seconds, "outros": a.outros, "mute_outros": a.mute_outros,
                "no_captions": a.no_captions, "no_music": a.no_music, "no_outro": a.no_outro}
    if a.cmd == "brand":
        home = os.path.join(os.path.expanduser("~"), ".streamer-clips-brand.json")
        cur = {}
        if os.path.exists(home):
            with open(home, encoding="utf-8") as fh:
                cur = json.load(fh)
        for k in ("handle", "tagline", "kicker", "color", "text_color"):
            v = getattr(a, k)
            if v is not None:
                cur[k] = v
        with open(home, "w", encoding="utf-8") as fh:
            json.dump(cur, fh, indent=2, ensure_ascii=False)
        print("saved %s: %s" % (home, json.dumps(cur, ensure_ascii=False)))
        return
    if a.cmd == "vod":
        if not shutil.which("yt-dlp"):
            die("yt-dlp is missing: pip install yt-dlp")
        length = a.max_seconds or 15.0
        clips, failed = fetch_vods(a.urls, a.out, a.count, length)
        if not clips and a.fallback:
            print("no VOD worked; falling back to " + " ".join(a.fallback))
            fetch(a.fallback, a.out, a.count, opts)
        elif not clips:
            die("no VOD worked; pass --fallback with the streamer's clip links")
        else:
            opts["max_seconds"] = None        # the moments are already cut to length
            fetch([], a.out, a.count, opts, clips=clips)
    elif a.cmd == "fetch":
        fetch(a.urls, a.out, a.count, opts)
    elif a.cmd == "render":
        render(a.job)
    else:
        render(fetch(a.urls, a.out, a.count, opts))


if __name__ == "__main__":
    main()
