# clip-maker

Cuts post-ready vertical (9:16) and horizontal (16:9) clips from a long gameplay recording, with TikTok-style animated captions.

Needs Python 3.10+ with `av`, `numpy` and `pillow` (`py -m pip install av numpy pillow`). No ffmpeg install: PyAV bundles it. Speech captions also need `faster-whisper` (installed; see Captions).

`libs/` holds a copy of `av` (gitignored) so the tool works even when the Python in use has no `av`. Settings, transcripts and the last run's log are in `.state/` (gitignored).

## Use

Double-click `Clip Maker.bat`: pick the recording, pick the game's `game.json` (remembered next time) and press **Pick shots...**. The picker opens in your browser. Closing the window stops it.

Opening a recording again resumes its shots (times, framing, hook, sound and caption settings) from `shots.json` in its output folder. **Start fresh** discards them and reloads the F10 bookmarks.

In the picker the recording plays (a small preview copy is made first if the browser can't play the file, e.g. ProRes). Long recordings are split into parts (30 s, 1, 2, 5 min or the whole video); **Previous/Next part** (or `[` and `]`) jump between them. Press **M** to add a shot at the playhead, **I**/**O** to set its start and end, use Pan, Up/Down and Zoom to frame the 9:16 version (sliders, exact number boxes, or **Edit framing** (E): drag the yellow frame on the video, scroll to zoom, hold Shift for slow, precise moves) (**Show whole frame** fits the entire picture and fills the empty space with a blurred copy; 16:9 always shows the full frame), **P** to loop the shot, Space to play, arrows to seek. Existing F10 bookmarks are loaded as shots. **Render N selected** renders the ticked shots into `<outputFolder>/<recording>/` as `<recording>_<shot>_9x16.mp4` and `..._16x9.mp4` (plus `..._9x16_music.mp4` when the shot has music, see Music); **Play render** previews a finished shot and **Open output folder** shows the files.

The same thing from a terminal: `py -m clipmaker pick "<session.mp4>" --game "<game>/ClipMaker/game.json"`. `CLIPMAKER_PORT` changes the page port (default 8765).

## Sound

The shot's **Sound** row lists the recording's audio tracks. Untick a track to leave it out of the clip; the rest are mixed. With one mixed track, unticking it makes the clip silent. Captions are timed from the **Speech from** track chosen in the header, whether or not that track is ticked in a shot.

### Music (YouTube Shorts)

TikTok and Instagram sounds are added when posting, but YouTube Shorts can't add sounds, so a shot can also get its own music baked into one extra file, `<recording>_<shot>_9x16_music.mp4`. The normal `_9x16.mp4` and `_16x9.mp4` never contain music.

Clip Maker doesn't download music: save tracks you are allowed to use (for example from Uppbeat's free plan or the YouTube Audio Library) into the `music/` folder (`.mp3 .wav .m4a .ogg .flac`; audio files there are not committed to git). The **Music...** button in the header lists that folder with a search box, a preview button per track and **Refresh** (the list is also rescanned every time you open the panel or come back to the page). **Find music** shows links that open Uppbeat and the YouTube Audio Library in new browser tabs.

In a shot's **Music** section pick a track (the select, or **Browse...** and **Use**) and set:

- **Volume** (default 25%), **Start at** (seconds into the track), **Fade in** (0.5 s) and **Fade out** (1 s).
- **Lower under speech**: the music dips while words from the speech transcript are spoken (so it needs the recording's speech to be transcribed; a shot without speech isn't ducked).
- **Loop if the track is shorter**: a shorter track repeats, a longer one is cut at the end of the shot. With looping off, a short track just ends.

The music file is made from the rendered 9:16 file: its video is copied as it is and a new audio track mixes the shot's own sound (the ticked tracks) with the music. Changing any music setting marks the shot as needing a render; clearing the track deletes the old `_music` file on the next render. **Play render** has a **9:16 + music** button.

Some licences ask for a credit. Put the text in a `.txt` next to the track with the same name (`My Track.mp3` -> `My Track.txt`); a shot that uses that track shows the text with a **Copy** button, ready to paste into the YouTube description.

## Captions

Tick **Captions** on a shot. Words appear a few at a time with the spoken word highlighted.

- **Speech**: the recording is transcribed once (English, `faster-whisper`, on the GPU when available) and cached in `.state/transcripts/`. **Edit words** fixes mistakes (clear a word to drop it); a word you click jumps the playhead there. `captionVocabulary` in `game.json` lists game names and terms to help spelling.
- **Typed text**: the text you type is spread evenly across the shot.
- Drag the caption on the video to move it (the cyan dashed box is the TikTok-safe area); **Reset position** goes back to the preset's.
- Captions go on 16:9 too unless **Also on 16:9** is unticked. The hook text is separate and stays at the top.

Presets are one JSON file each in `presets/` (Sono Box, Outline Pop, Solid Box, Glow). **Presets...** opens an editor with a live preview: pick a preset, change it and press **Save changes** to update it, or **Save as new preset** under a new name (it includes the space between words, the size of the spoken word and the colors); `captionPreset` in `game.json` picks the default. Fonts come from the `fonts/` folder (`.ttf`/`.otf`); drop more files there and they appear in the font dropdown. The shipped presets use TikTok Sans (SIL Open Font License, licence file in `fonts/`); a preset with no font falls back to Segoe UI Bold.

Install the speech package with `py -m pip install faster-whisper`. The first transcription downloads the speech model (`distil-large-v3`, about 1.5 GB). For GPU use, also `py -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`; otherwise it runs on the CPU.

## game.json

Lives in the game's own repo. Paths are relative to the file. Keys (all optional except `name`): `bookmarksFolder`, `outputFolder`, `secondsBeforeBookmark`, `secondsAfterBookmark`, `minClipSeconds`, `maxClipSeconds`, `hookSeconds`, `defaultPan`, `maxFps`, `fontPath` (hook text), `captionPreset`, `captionVocabulary`.

## Bookmarks file

```json
{ "game": "Name", "startedUtc": "2026-11-30T12:00:00Z",
  "bookmarks": [ { "time": 123.4, "label": "", "source": "hotkey" } ] }
```

`time` is seconds from the start of the recording. Any engine can write this file; the Unity side is Record Mode's F10 hotkey and event hooks.

## Not built yet

Posting and scheduling, end cards, other-engine adapters.
