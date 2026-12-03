# clip-maker

Cuts post-ready vertical (9:16) and horizontal (16:9) clips from long gameplay recordings, with a one-by-one review page.

Needs Python 3.10+ with `av`, `numpy` and `pillow` (`py -m pip install av numpy pillow`). No ffmpeg install: PyAV bundles it.

`libs/` holds a copy of `av` (gitignored) so the tool works even when the Python in use has no `av`. Settings and the last run's log are in `.state/` (gitignored).

## Use

Double-click `Clip Maker.bat`: pick the recording, pick the game's `game.json` (remembered next time), set how many clips, press Make clips. The review page opens in your browser when the clips are rendered. Closing the window stops the review page.

**Pick shots...** opens a page where you choose the moments yourself, before anything is rendered. The recording plays (a small preview copy is made first if the browser can't play the file, e.g. ProRes; about 9x realtime). Long recordings are split into parts (default 1 minute; pick 30 s, 1, 2, 5 min or the whole video): the big timeline shows one part, **Previous/Next part** (or `[` and `]`) jump between them, and the thin bar underneath shows the whole recording with your shots; click it to jump anywhere. Playing across a part boundary moves to the next part. Press **M** to add a shot at the playhead, **I**/**O** to set its start and end, use Pan, Up/Down and Zoom to frame the 9:16 version (the yellow frame is what it shows; **Show whole frame** fits the entire picture, hotbar included, and fills the empty space above and below with a blurred, dimmed copy of the video; **Reset framing** goes back to the centered crop; 16:9 versions always show the full frame), type the hook text (previewed on the video), **P** to loop the shot, Space to play, arrows to seek. Existing F10 bookmarks are loaded as shots. **Render N selected** renders only the ticked shots, then **Open final review** shows the finished files to approve.

The same thing from a terminal:

```
py -m clipmaker make "<session.mp4>" --game "<game>/ClipMaker/game.json" --count 5
```

1. Finds the bookmarks file the game wrote for that recording (or pass `--bookmarks file.json`).
2. Fills up to `--count` clips: bookmarks first, then the loudest unmarked moments.
3. Renders each clip in 9:16 and 16:9 into the batch folder.
4. Opens the review page at http://127.0.0.1:8765/. Approve (A), reject (R), or change start, end, pan and hook text and re-cut. Approved clips are copied to `<batch>/ready/`.

`py -m clipmaker pick "<session>" --game "<game.json>"` opens the shot picker directly. `CLIPMAKER_PORT` changes the page port (default 8765).

`--plan-only` stops after step 2, so hook text can be written into `batch.json` before `py -m clipmaker render "<batch>" --game ...` renders the clips. `py -m clipmaker review "<batch folder>" --game ...` reopens a batch.

## game.json

Lives in the game's own repo. Paths are relative to the file. Keys (all optional except `name`): `bookmarksFolder`, `outputFolder`, `secondsBeforeBookmark`, `secondsAfterBookmark`, `minClipSeconds`, `maxClipSeconds`, `hookSeconds`, `gameAudioStream`, `defaultPan`, `maxFps`, `fontPath`.

## Bookmarks file

```json
{ "game": "Name", "startedUtc": "2026-11-30T12:00:00Z",
  "bookmarks": [ { "time": 123.4, "label": "", "source": "hotkey" } ] }
```

`time` is seconds from the start of the recording. Any engine can write this file; the Unity side is Record Mode's F10 hotkey and event hooks.

## Not built yet

Posting and scheduling, speech captions, music, end cards, a shot-recipe builder, other-engine adapters.
