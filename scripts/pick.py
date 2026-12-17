#!/usr/bin/env python3
"""Mark the chosen take of a shot with a hard link, without copying or deleting anything.

  pick.py storyboard <id> <seed>     shots/storyboard/<id>.png  ->  <id>__<seed>.png
  pick.py clip <id> <seed>           shots/clips/<id>.mp4       ->  <id>__<seed>.mp4
  pick.py vertical <id> <seed>       shots/vertical/<id>.mp4    ->  <id>__<seed>.mp4

The previous pick is not lost: it was another link to its own take, which stays in the folder (if it was a loose
file, it is kept as <id>.previous-N). The viewer and the edit read the picked file; after changing a clip, run
final_jobs.py again (the 2K version comes from the picked clip).
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

FOLDERS = {"storyboard": ("shots/storyboard", ".png"), "clip": ("shots/clips", ".mp4"),
           "vertical": ("shots/vertical", ".mp4")}


def main(args):
    if len(args) != 3 or args[0] not in FOLDERS:
        sys.exit(__doc__)
    folder, ext = FOLDERS[args[0]]
    d = common.root() / folder
    take, target = d / f"{args[1]}__{args[2]}{ext}", d / f"{args[1]}{ext}"
    if not take.is_file():
        sys.exit(f"{take} does not exist")
    if target.exists() and target.samefile(take):
        print(f"{target.name} is already {take.name}")
        return
    if target.exists() and target.stat().st_nlink == 1:
        # the pick is not a link to any take (a loose file): keep it aside, never lose it
        n = 1
        while (d / f"{args[1]}.previous-{n}{ext}").exists():
            n += 1
        target.rename(d / f"{args[1]}.previous-{n}{ext}")
        print(f"the previous pick was not a take: kept as {args[1]}.previous-{n}{ext}")
    temp = d / f".{args[1]}.pick{ext}"
    temp.unlink(missing_ok=True)
    os.link(take, temp)
    os.replace(temp, target)
    print(f"{target.name} -> {take.name}")


if __name__ == "__main__":
    main(sys.argv[1:])
