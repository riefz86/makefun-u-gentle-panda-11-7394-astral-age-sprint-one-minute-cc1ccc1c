#!/usr/bin/env python3
"""ASTRAL AGE — entrypoint for make.fun.

Copies the pre-rendered 8-still sheet (keyframes.jpg) to the output
directory as entry.png and prints its path.
"""

import os
import shutil


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(os.path.join(here, "keyframes.jpg"), out)
    print(out)


if __name__ == "__main__":
    main()
