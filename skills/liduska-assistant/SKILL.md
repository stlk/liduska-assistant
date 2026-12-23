---
name: liduska-assistant
description: Show a mood, a short message, progress, or a custom picture or animation on Liduška's assistant, the little 128x64 OLED face on the user's desk (ESP32 on wifi, HTTP API). Use when the user asks to show or send something to the assistant, the display or "asistentka", or to reflect what Claude is doing (thinking, done, failed, needs attention) on it.
---

# Liduška's assistant

Liduška is the person who owns this display (usually the user); the display itself is her assistant, so call it "the assistant" or "the display", not Liduška. It is an ESP32-C3 with a 128x64 monochrome OLED. By default it draws an animated face (blinking, glancing eyes); it can also show a text screen or an uploaded picture or animation. It sits on the local wifi at `liduska-assistant.local` and is controlled with:

```bash
liduska <command>
```

`liduska` is on the Bash tool's PATH while this plugin is enabled; if it is not found, run `bash "${CLAUDE_PLUGIN_ROOT}/skills/liduska-assistant/scripts/liduska" <command>`. It is a bash script (Git Bash on Windows, also WSL, macOS, Linux) and finds the display by itself, also from WSL, caching the address; `LIDUSKA_HOST=<ip>` overrides it.

## Commands

| Command | Effect |
|---|---|
| `mood <name>` | Face: `neutral`, `happy`, `sad`, `angry`, `surprised`, `sleepy`, `thinking` |
| `talk on` / `talk off` | Mouth animates as if speaking |
| `say [-t TITLE] [-s SECONDS] TEXT` | Text screen; back to the face after SECONDS (default 15, `0` = as long as allowed: 10 minutes) |
| `progress <0-100>` / `progress off` | Thin bar along the bottom of the face and text screens |
| `image FILE... [options]` | Still picture or animation, see below |
| `dismiss` | Hides the message, keeps the rest |
| `usage [SECONDS]` | Claude's usage limits: 5-hour and weekly window, percent used and reset time (default 10 s) |
| `clear` | Back to the plain face: removes message, image and progress, stops talking |
| `status` | Current mood/message/progress and away state as JSON |
| `info` | Screen size, memory, and how many animation frames fit right now |
| `host` | The display's resolved address (for debugging) |
| `look [FILE]` | Photo of the display from a camera, if `LIDUSKA_CAM` is set; prints the JPEG path |

When both a message and an image are up, the newer one is shown; when it expires, the other comes back.

Anything that stands still (a message, a still picture, the last frame of a `--once` animation) goes back to the face after 10 minutes at most, whatever SECONDS says: the OLED burns in. Looping animations are not limited. For something that must stay longer, loop a short animation or send it again.

**Away mode.** After 30 minutes without any command the panel switches off (`status` shows `Away` as `ON`); the next command wakes it, reading `status` or `info` does not. A `thinking` face keeps it on. A dark display is therefore normal, not a fault.

## Text that fits

- Body: about 21 characters per line, 4 lines with a title (5 without, one fewer with progress). Longer text is cut off.
- Title: about 18 characters, one line.
- `$'line1\nline2'` forces a line break.
- Latin text with Czech diacritics renders; emoji and other symbols do not.
- Lead with what matters: `liduska say -t "Tests" "142 passed, 3 failed"`.

## Pictures and animations

```bash
liduska image cat.png                       # still, until cleared (10 minutes at most)
liduska image spinner.gif --seconds 10      # animated GIF/WebP keeps its timing
liduska image frames/ --fps 12 --once       # folder of frames, sorted by name; hold the last one
liduska image photo.jpg --fit cover --dither
liduska image art.png --preview /tmp/p.png  # contact sheet only, nothing sent
```

Ready-made animations: `${CLAUDE_PLUGIN_ROOT}/examples/` has `heart.gif`, `loading.gif`, `cat.gif` (cat with hearts) and `chase.gif` (cat chasing a ball). Pictures need `uv`; if it is missing, tell the user how to install it (`winget install astral-sh.uv` on Windows, `curl -LsSf https://astral.sh/uv/install.sh | sh` on macOS/Linux/WSL).

Options: `--fps N` (max 30), `--seconds N` (0 = until cleared; stills 10 minutes at most), `--once`, `--fit contain|cover|stretch`, `--invert`, `--dither` (for photos), `--threshold 0-255`.

**Board limits.** Frames are 128x64, 1 bit per pixel, 1 KiB each, held in RAM only (gone after a reboot or power cut). The firmware caps an animation at 48 frames and also refuses uploads that would leave under 40 kB of heap for wifi; `liduska info` reports `allowed_frames` for right now. The script reads that limit and thins longer animations evenly, slowing the fps so the length stays the same. Playback is at most 30 fps. Design for it: few frames, bold shapes, no fine grey detail.

**Drawing your own.** To make a custom screen, draw it with Pillow at exactly 128x64 (white = lit pixel, black = off), save PNGs or a GIF to a temp folder, preview with `--preview` and look at the result, then send it:

```bash
uv run --with pillow python make_frames.py /tmp/liduska-frames && liduska image /tmp/liduska-frames --fps 10
```

Use large fonts (at least 12 px) and lines at least 2 px wide; 1 px detail flickers when scaled or dithered.

## Checking what is on screen

If `LIDUSKA_CAM` points at a camera snapshot URL (e.g. an ESP32-CAM aimed at the display), `liduska look` saves a photo and prints its path; read that image to verify a new screen or animation really shows as intended. `LIDUSKA_CAM_ROTATE` (degrees clockwise) turns it upright. Without a camera, `liduska status` and `GET /text_sensor/Display` (`ok`/`failed`) are the only checks; `POST /button/Restart/press` reboots the display.

## Moods for Claude's own state

This plugin's hooks already set the basics automatically: `thinking` on each prompt, `surprised` with the question while a permission prompt waits, `happy` when you finish after 30+ s of work (`neutral` after quick answers), `sad` on an API failure, `sleepy` at session end. While thinking, the face shows, in place of its mouth, the tool in use and the time worked ("Bash · 2:14"); a permission question is titled with the project that asks. With several Claude sessions open, the hooks show the most urgent one: waiting for an answer, then thinking, then failed, done, idle; `sleepy` only when no session is left. Do not repeat those. Use the commands for what hooks cannot know: progress, results, a real failure of the task (tests failing, build broken), or anything the user asks to see.

When asked to reflect your work on the display:

- Starting a longer task: `mood thinking`
- Long work with known steps: `progress N`
- Need the user's input or approval: `mood surprised` and `say -s 0 "<short question>"`
- Done: `progress off`, `mood happy`, optionally `say -t "Done" "<one-line result>"`
- Failed: `mood sad` and `say -t "Failed" "<short reason>"`
- Idle at the end: `mood neutral` or `sleepy`

## Usage limits

`liduska usage` shows them on request. The display also puts them up by itself for a few seconds whenever a window passes 75, 90 or 100 %, sweats above 90 %, and at 100 % says when Claude is back ("zase v 14:30").

The numbers come from Claude Code's status line, the only place that has them, and a plugin cannot set it. If `liduska usage` shows `?`, offer to add this to the user's `~/.claude/settings.json` (subscription accounts only; numbers appear after Claude's first answer in a session):

```json
"statusLine": { "type": "command", "command": "bash ~/.claude/liduska-statusline" }
```

If there is a `statusLine` already, keep it by passing its command as the one argument: `"bash ~/.claude/liduska-statusline 'the old command'"`. Ask before changing it.

## Notes

- Every command times out after 8 s (20 s for an upload). If the display is offline, say so once and carry on; never let the display block the work.
- Do not send secrets, credentials or private data: anyone on the LAN can open `http://liduska-assistant.local/`.
- Source, firmware and the setup letter: `github.com/stlk/liduska-assistant`.
