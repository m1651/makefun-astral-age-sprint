"""Entry point for the Astral Age Sprint: hand the keyframe over as entry.png."""

import os
from pathlib import Path

# The keyframe lives next to this script, wherever the repo is checked out.
here = Path(__file__).resolve().parent
keyframe = here / "keyframes.jpg"

# The runner may redirect output; fall back to the standard /output folder.
output_root = Path(os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output")
output_root.mkdir(parents=True, exist_ok=True)

entry_image = output_root / "entry.png"
entry_image.write_bytes(keyframe.read_bytes())

print(entry_image)
