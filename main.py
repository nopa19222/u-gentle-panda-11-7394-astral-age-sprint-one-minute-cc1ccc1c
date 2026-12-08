#!/usr/bin/env python3
"""Astral Age entrypoint: hand the judge the sheet of the video's stills.

Copies keyframes.jpg (made from video.mp4 by make_video.py) to
/output/entry.png and prints that path. Standard library only.
Never removes or recreates the output directory itself.
"""
import os
import shutil

here = os.path.dirname(os.path.abspath(__file__))
sheet = os.path.join(here, "keyframes.jpg")
if not os.path.isfile(sheet):
    raise SystemExit("keyframes.jpg missing next to main.py")
out_dir = (os.environ.get("OUTPUT_DIR")
           or os.environ.get("MAKEFUN_OUTPUT_DIR")
           or "/output")
os.makedirs(out_dir, exist_ok=True)
out = os.path.join(out_dir, "entry.png")
shutil.copyfile(sheet, out)
print(out)
print(f"sheet bytes: {os.path.getsize(out)}")
