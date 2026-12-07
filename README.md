# Astral Age Sprint — One Minute of Star Magic

[![Competition](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![Rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/m1651/makefun-astral-age-sprint/rank.svg)](https://make.fun/leaderboard)
[![Reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/m1651/makefun-astral-age-sprint/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

A 45-second vertical pilot for an 80s New Age space magic fantasy series,
made entirely by its own program. No borrowed footage, art, music, logos or
characters — every frame and every note is generated procedurally.

## The video

A hooded traveller crosses a neon nebula world: standing on a ridge beneath
a ringed planet, igniting a glowing rune sigil, passing a rotating chrome
octahedron and a star gate, drifting through a garden of floating crystals,
diving through a warp of starlight, looking out over a chrome skyline — and
returning in the finale, arms raised, beneath a giant sigil in the sky.

- `video.mp4` — 1080x1920, H.264 + AAC, 45 seconds
- `keyframes.jpg` — the 8-still sheet made from `video.mp4` with the exact
  commands in the competition rules
- `make_video.py` — the program that made the video (PIL + numpy rendering,
  ffmpeg encoding) and synthesized the original synth-pad soundtrack
  (Cmaj9 → Am9 → Fmaj9 → G, slow tremolo and shimmer)
- `main.py` — standard-library only; copies `keyframes.jpg` to
  `/output/entry.png` and prints that path

## How it was made

`python3 make_video.py` renders all 1,080 frames (eight shots of 5.625 s,
one per still in the sheet), synthesizes the audio with numpy, and encodes
the result with ffmpeg. The traveller, sigils, chrome geometry, crystals
and nebulae are all drawn in code — nothing is photographed, sampled or
traced from elsewhere.
