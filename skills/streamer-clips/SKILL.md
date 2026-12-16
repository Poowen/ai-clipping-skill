---
name: streamer-clips
description: >-
  One command from a streamer's name to finished vertical edits: pulls the biggest moments from
  the streamer's own Kick or Twitch past broadcasts (or their own TikTok and YouTube clips),
  keeps the action in frame, adds a clip-page style headline caption ("Name Was In Shock After
  ..." with 😭 or 💀) in TikTok's native caption style, makes the clip itself the big main
  thing on screen, adds free meme sound effects, mixes in a soft background track, ends on a 2 second moment of the same streamer
  and exports 1080x1920. Use when someone says "clip <streamer>", "make clips of <streamer>",
  "do the clip thing for <streamer>" or "run streamer clips". Saves files only; never posts.
metadata:
  version: 1.1.0
license: MIT
---

# Streamer clips

The user says one thing, for example "clip Marlon" or "clip Kai Cenat, 6 clips", and gets
finished edits back. `<skill>` is the folder this file is in. Work in a folder of the user's
(for example `streamer-clips/<streamer>/`), never inside `<skill>`.

## Ask once, only if you don't know

Before the first download for a streamer, the user must have that streamer's OK to clip and
repost their content, or be clipping for the streamer's own clipping program. If the user has
already said so in this conversation or your notes, don't ask again. Otherwise ask that one
question and wait. Never clip a private person.

If the clips are for a paid clipping campaign (Whop, Content Rewards or a creator's paid
program), stop and use the `ai-clipping-skill` skill instead: paid clips need the disclosure and
the brief's checks that skill adds.

## The run

1. **Raw footage first.** If the streamer streams on Kick or Twitch, take the moments straight
   from their newest past broadcast:
   ```bash
   python3 <skill>/scripts/streamer_clips.py vod https://kick.com/<name> --out streamer-clips/<name> \
       --count 4 --max-seconds 15 --fallback <their TikTok or clip links>
   ```
   It scans the broadcast's sound for the moments that are loudest against their surroundings
   (yelling, laughing, a room going off), cuts only those stretches in good quality and writes
   the same `job.json`. A VOD link works too. If the newest broadcast can't be used (an
   "offline" rerun, a 24/7 marathon over 8 hours, no sound, a failed download), it goes back
   through older broadcasts until one works. Only when the streamer has no usable broadcast at
   all does it use the `--fallback` links (find those as in the next paragraph). Then go on at
   step 3. Look at a few frames of every moment: if one is the streamer watching someone
   else's video (a react segment), a loading screen or dead air, set `"skip": true` and get
   another by running `vod` again with a higher `--count` or on an older broadcast. In the
   captions, only name the streamer for what he visibly does; when someone else does the
   thing, say so ("Marlon's Boy Went ...").

   **Otherwise, find the clips.** Search the web for the streamer's own accounts first (their TikTok, their
   YouTube channel, an official clips account they run or link to), then well-known clip
   channels. Prefer the streamer's own accounts. Pick short, single-moment videos (under about
   90 seconds) where the streamer is talking or reacting. Default 5 clips unless the user names
   a number.
2. **Download and find the crops:**
   ```bash
   python3 <skill>/scripts/streamer_clips.py fetch URL [URL ...] --out streamer-clips/<name> [options]
   ```
   A profile or channel URL takes its newest `--count` videos. Local files work too.
   Options the user may ask for, in their words:
   - "make them shorter", "15 seconds": `--max-seconds 15` keeps each clip's most active
     stretch of that length (by speech energy). Without a number, use 15.
   - By default every clip ends with a ~2 second moment of the same streamer, taken from another
     of their clips in the job (its loudest stretch, usually laughing or yelling), with its own
     sound. "no end clip": `--no-outro`.
   - "add one of these videos at the end": put the end videos in a folder and pass
     `--outros <folder>` instead. Clip 1 gets the first file, clip 2 the second, and so on.
     `--mute-outros` drops the end videos' own sound. The caption and background track stay on the clip
     part only; the end video plays clean.
   - "no caption": `--no-captions` (then skip step 4).
   - "no background sound" or "no music": `--no-music` keeps only the clip's own sound.
   When a request like "remove caption and background sound" could mean the clips or the end
   videos, apply it to the clips, and say which you chose.
3. **Check the crops.** Open `contact-sheet.jpg`. The red box must hold only the real video: no
   blurred border and none of the old clipper caption. If a box includes caption text, or a
   caption is burned into the video, move `"crop": [w, h, x, y]` in `job.json` to exclude it.
   Don't crop into the action to dodge an old caption that only shows for the first second or
   two: keep the full crop and set `"start"` past the caption instead.
   If a clip can't be cropped clean (for example a split-screen with the caption across the
   middle), set `"skip": true` and say so in your reply.
4. **Write the captions** (unless `--no-captions`). Look at a frame or two of each clip and read its title and
   description in `job.json` (or the moment's time in the stream). Write each caption the way
   trending streamer clip pages do: a gossip-style headline, not a joke. **Who + how they
   reacted + the specific thing that caused it**, in Title Case, 6 to 12 words (1 to 2 lines
   on screen), ending with 😭, 😭💀, 💀💀💀 or 😭💔. No 🔥, no emoji mid-sentence. Real examples:
   "Kai Was In Shock After Keke Palmer Asked Druski If She Was His Ball😭",
   "IShowSpeed Crashes Out On His Coach For His 1V1 Against Jynxzi In Clash Royale😭",
   "N3on was SAD after seeing Jay Guapo LAUGHING at his Childhood Trauma".
   Templates (rotate them so a batch of 4 doesn't look the same):
   - `{Name} {Reaction} After {Specific Event} 😭` (the default)
   - `{Name} Crashes Out On {Person/Thing} 😭💀`
   - `{Name} Couldn't Believe {What Happened} 😭`
   - `{Name} Got Confused When {Person} Said This 😭💔` (someone else's line causes it)
   - `{Name} Tried To {Action} And {Outcome} 💀`
   - `{Name} Went {Funny Label} After {Event} 💀💀💀`
   - `{Name} Said "{Short Real Quote}" 😭` or `"{SHORT REAL QUOTE}" 😭` (only for a clear quote)
   - `{Name} vs {Opponent} Was NOT Close 😭`
   Reaction verbs that recur: crashes out, was in shock, couldn't believe, got confused, got
   exposed, lost it, went emo, got humbled, couldn't stop laughing, was speechless, fumbled,
   got caught, tried to, refused to. CAPS on one or two key words is fine.
   Rules: the streamer's name is the first word. Say what happened and let the clip deliver
   the funny; leave a curiosity gap ("when his coach said this") instead of giving away the
   punchline. Only claim what the clip shows or says; if you can't hear the audio, describe
   the visible reaction, and use what the user tells you was said. Never slurs, sexual
   remarks, attacks on anyone's looks, race or body, or claims that someone did something
   wrong. Also write `"post_caption"`: the same headline plus 3 or 4 hashtags (`#<name>
   #streamer #fyp #viral`); render saves them to `out/captions.txt` for posting.
5. **Render:**
   ```bash
   python3 <skill>/scripts/streamer_clips.py render streamer-clips/<name>/job.json
   ```
   Default layout (the user's call: everything in the picture beats a bigger clip): a blurred,
   darkened copy of the clip fills the background, the caption sits in TikTok's white-box style
   right above the clip, and the clip shows the WHOLE frame, nothing cropped off. Wide stream
   footage fits the full width (about 600 px tall for 16:9), and the caption + clip block sits a
   little above the middle of the screen. A tall clip is narrowed instead of trimmed. End
   moments and montage cuts show the whole frame too. There is no still picture under the clip.
   `"fill_frame": true` (on the job or one clip) brings back the punched-in look instead: the
   clip up to 1200 px tall (`"video_max_height"`), down to 1680 px (`"video_bottom"`), sides
   trimmed evenly; with it, if the action is off-centre, set `"focus_x"` on that clip (0 keeps the left
   side, 1 the right, default 0.5) after looking at a frame. `"still": true` brings back the
   older layout with a smaller clip and a still of the streamer under it (`"still_width"`,
   `"still_height"`, `"still_from"`, `"still_at"`).
   **Edit-page style** (what big clip/edit pages do, for example a Kai Cenat Avengers edit with
   2M views): a setup moment, then a fast payoff montage of hard cuts, very loud, on a trending
   song. Build the payoff with `"montage": [["<clip id>", <second>, <length>], ...]` on a clip:
   1 to 2 second cuts of other moments in the job, played right after the clip and before
   the end moment. Use it when the batch has a natural setup and payoff (he predicted it, then
   it happened; the reveal, then everyone's reaction).
   Sound effects are on by default: a deep boom on the clip's loudest moment, plus a whoosh on
   the open and into the end moment. **No zoom and no shake:** the user removed them for good,
   so the picture is never punched in, zoomed or shaken; don't add them back. The sounds are
   synthesized by the script, so they carry no rights; don't swap in ripped meme sounds. If
   the boom lands on the wrong beat, set `"fx_at"` (seconds into the clip) on that clip;
   `"fx": false` turns the effects off. A riser builds into the boom (`"riser": false` drops it).
   More meme sounds, also synthesized here: `"sfx": [["ding", 2.0], ["scratch", 5.5],
   ["horn", 9]]` on a clip puts each at that second. Names: `boom`, `whoosh`, `scratch`
   (record-scratch stop, for "wait what"), `ding` (punchline or reveal), `riser` (build-up),
   `horn` (hype). Use one to three per clip, on real beats of the clip.
   **Trending TikTok sounds.** Most trending sounds are copyrighted songs. Burned into the
   exported file, they get clips muted or flagged; picked in TikTok's own editor when posting,
   they are licensed and also count toward the sound's trend. So never download or rip a TikTok
   sound into the video. Instead, search the web for sounds trending on TikTok this week that
   fit each clip's mood, and set `"suggested_sound": "<song> - <artist>"` on the clip; render
   writes it into `out/captions.txt` next to the caption so the user adds it when posting (then
   lower the clip's original sound in TikTok's editor if needed). If the user has a
   royalty-free or licensed audio file, `"sound_file"` (on the job or a clip, with
   `"sound_at"` for its start second) uses it in place of the generated background track.
   Every clip ends with the account's sign-off: by default the 3D "THANKS FOR WATCHING ...
   SUBSCRIBE" outro template in `assets/outro.mp4` (the user picked it; cut to 7.4 s at the
   user's request: the THANKS FOR WATCHING reveal, then the SUBSCRIBE slam; letterbox bars cut, H.264), fitted to the full width in the middle of the screen over a
   blurred, colour-matched copy of itself, with its own sound and no handle or name on it.
   `"outro_video"` (job.json or `~/.streamer-clips-brand.json`) points at another outro video;
   `"outro_video_seconds"` shortens it, `"outro_video_zoom"` punches in, and
   `"outro_video_cut": [x, y, w, h]` blurs out a box (for a template with a name baked in).
   Files in `$STREAMER_CLIPS_ASSETS` or `~/.streamer-clips-assets` (`outro.mp4`, `weird.wav`)
   win over the bundled ones. With no outro video at all, the generated
   2016-YouTube-style card from `scripts/epic_outro.py` is used instead (handle slam, shockwave,
   cursor clicking FOLLOW and the bell; `"brand": {"seconds": 3.6}` is its shortest). Set its
   handle with
   `python3 <skill>/scripts/streamer_clips.py brand --handle @name` (also `--tagline`,
   `--kicker`); `"brand": {"style": "clean"}` gives the simpler pill card, and
   `"brand_card": false` leaves it off. Set `"streamer"` to the name the tagline should use.
   **Captions:** CapCut's trending look by default (`"caption_style": "capcut"`): big heavy
   white text (Poppins ExtraBold, `"caption_size"` 64) with a thick black outline and a soft
   shadow, no box, popping in over the first 0.2 s (`"caption_pop": false` keeps it still).
   `"caption_style": "box"` brings back TikTok's white-box look. Emoji are Microsoft's 3D Fluent
   emoji (MIT; the user's pick as the closest free look to Apple's, whose emoji art is licensed
   for Apple devices only, so never use Apple's). Common ones are in `assets/emoji`; others are
   fetched once from npm into `~/.cache/streamer-clips`.
   **The vine boom on every clip:** a vine boom plays at least once in every clip, on the
   strangest or most random moment (someone does something weird, an awkward silence, a random
   cut-in). Watch the clip and set `"weird_at"` on it (seconds into the clip, or a list for more
   than one hit); the first one also replaces the peak boom. Without it the boom goes on the
   reaction peak, else 40% in. It replaces the synthesized boom; `"weird": false` on a clip or
   the job leaves it off, and `"weird_sfx"` points at another sound. There are two vine booms
   the user picked (`assets/weird.wav`, low boom only: the user had its high-pitched part filtered out; `assets/weird2.wav`); clips take turns, and
   `"weird_sound": "vine_boom"` or `"vine_boom2"` on a clip picks one.
   **"GET OUT":** `assets/get-out.wav` (the meme shout) goes on a moment where someone says or
   does something so wild, cringe or out of pocket that the room wants them gone: add
   `["get_out", <second>]` to that clip's `"sfx"` list. Use it when such a moment exists, not
   on every clip. `"vine_boom"` / `"vine_boom2"` work in `"sfx"` too for extra hits.
   The caption is also read aloud from the first frame in a funny stock voice (ElevenLabs
   "Goofy Cartoon Kid", voice id `BRruTxiLM2nszrcCIpz1`; never a clone of a real person),
   without the emoji, while the clip ducks under it. With `ELEVENLABS_API_KEY` set, render
   makes it itself. Otherwise, if you have the ElevenLabs connector, generate each caption
   (emoji removed, "vs" read as "versus") with that voice, save the audio to
   `src/<id>-vo.mp3` and set `"voiceover_file"` on the clip before rendering (about 50
   credits a take). `"voiceover": false` turns it off.
   The finished file is mastered loud, like top clip pages: a gentle compressor lifts quiet
   talk, then two-pass loudness normalization sets it to -8 LUFS (the user asked for a bit louder than -9) with a -1 dBTP peak limit.
   "make them louder/quieter": set `"loudness"` (for example -8 or -12); `false` turns it off.
   Each clip's still comes from a different clip of the same streamer in the job
   (`"still_from"`, `"still_at"` change which frame).
6. **Check one result** (grab a frame at about 6 seconds, and one from the last 2 seconds to see
   the end moment; if it isn't funny, set `"outro_from"` / `"outro_at"` and render again) and hand the user the files in
   `out/`, with each caption. Say which links failed and why.

## Rules

- Real footage and real frames only. Never generate, swap or alter the streamer's face or
  voice, and never feed their photos to an image or video model.
- Files are saved, never posted or uploaded anywhere. Posting is the user's call.
- The background track is generated by the script itself, so it carries no music rights. Don't
  swap in a commercial song.
- YouTube often answers cloud and server machines with a "confirm you're not a bot" page. When
  that happens, tell the user which links failed and ask them to download those clips and give
  you the files; pass the file paths to `fetch` instead of the links. TikTok links usually work.
- On a network with an allowlist, Kick VODs need `kick.com`, `web.kick.com` and Kick's VOD
  CDN (`d26yk4zpyhjeeq.cloudfront.net`); Twitch needs `www.twitch.tv`, `gql.twitch.tv` and
  `usher.ttvnw.net` plus its video hosts. Clip downloads need `www.tiktok.com` and TikTok's video hosts
  (for example `v16-webapp-prime.tiktok.com`, `v19-webapp-prime.us.tiktok.com`), plus
  `www.youtube.com` and `*.googlevideo.com` for YouTube.

## Requirements

Python 3.9+, ffmpeg, and `pip install yt-dlp pillow numpy` (plus `curl_cffi` for Kick). Captions use the bundled TikTok Sans
(`fonts/TikTokSans.ttf`, SIL Open Font License) and the system's color emoji font (Noto Color
Emoji, Apple Color Emoji or Segoe UI Emoji); `"font"` in `job.json` picks another font.
