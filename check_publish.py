#!/usr/bin/env python3
"""Run before publishing: stops if anything other than the website's own files would be uploaded."""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Everything that may be public. Add new program files or assets here when the site needs them.
FILES = {".gitignore", "README.md", "requirements.txt", "site.json", "build.py", "manage.py", "manage.html",
         "check_publish.py", "Manage site.command", "Publish site.command", "Update site.command",
         "docs/.nojekyll", "docs/index.html"}
ASSETS = {"icon.svg", "site.js", "style.css"}
FILES |= {f"{folder}/{name}" for folder in ("assets", "docs/assets") for name in ASSETS}
GENERATED = re.compile(r"docs/(?:(?:[a-z0-9-]+/){1,2}index\.html"
                       r"|img/[a-z0-9-]+-(?:[0-9a-f]{10}|placeholder)(?:-(?:640|1280|2400)\.webp|\.json))")


def git(*args):
    run = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return {name for name in run.stdout.decode("utf-8", "replace").split("\0") if name}


def unexpected():
    here = {f for f in git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
            if (ROOT / f).exists() or (ROOT / f).is_symlink()}
    waiting = git("log", "-z", "--format=", "--name-only", "--diff-filter=d", "origin/main..HEAD")   # saved, not yet uploaded
    return sorted(f for f in here | waiting
                  if (f not in FILES and not GENERATED.fullmatch(f)) or (ROOT / f).is_symlink())


if __name__ == "__main__":
    try:
        found = unexpected()
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"Could not check the files: {e}")
    if found:
        print("\nThese files are not part of the website, and publishing would make them public:")
        for name in found[:20]:
            print(f"  {name}")
        if len(found) > 20:
            print(f"  … and {len(found) - 20} more")
        print("Move them out of the portfolio folder, then publish again.")
        sys.exit(1)
