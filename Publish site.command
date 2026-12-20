#!/bin/zsh
# Double-click: rebuilds the site, previews it, and uploads it to GitHub after you say yes.
cd "$(dirname "$0")" || exit 1
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
fail() { echo; echo "✗ $1"; exit 1; }

if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up…"
  python3 -m venv .venv || fail "Setup failed. Nothing was published."
fi
.venv/bin/python -c "import PIL; assert f'Pillow=={PIL.__version__}' == open('requirements.txt').read().strip()" 2>/dev/null || .venv/bin/pip install -q -r requirements.txt || fail "Setup failed. Nothing was published."
.venv/bin/python build.py || fail "The site could not be built. Nothing was published."

.venv/bin/python check_publish.py || fail "Nothing was published."

git add -A || fail "Could not prepare the files. Nothing was published."
if git diff --cached --quiet && [ -z "$(git log origin/main..HEAD --oneline)" ]; then
  echo; echo "✓ Nothing new to publish. The website is already up to date."
  exit 0
fi

if [ "$1" != "--yes" ]; then   # the Manage page has already asked
  .venv/bin/python -m http.server 8123 --bind 127.0.0.1 --directory docs >/dev/null 2>&1 &
  server=$!
  trap 'kill $server 2>/dev/null' EXIT
  sleep 1
  open http://localhost:8123
  echo; echo "The preview is open in your browser. Only the albums listed above will be on the site."
  read "answer?Publish this to the internet? Type y and press Enter (anything else cancels): "
  if [[ "$answer" != [yY]* ]]; then
    echo "Cancelled. Nothing was published."
    exit 0
  fi
fi

git diff --cached --quiet || git commit -q -m "Update site $(date '+%Y-%m-%d %H:%M')" || fail "Could not save the changes. Nothing was published."
echo "Uploading…"
git push -q origin main || fail "The upload failed. Check your internet connection and double-click Publish again.
  If it mentions signing in, run this in Terminal: gh auth login"

echo "Uploaded. Waiting for GitHub to update the website…"
commit=$(git rev-parse HEAD)
for i in {1..30}; do
  state=$(gh api repos/joolok/joolok.github.io/pages/builds/latest --jq '.commit + " " + .status' 2>/dev/null)
  if [ "$state" = "$commit built" ]; then
    echo "✓ Published: https://joolok.github.io  (reload the page if you see the old version)"
    [ "$1" = "--yes" ] || open https://joolok.github.io
    exit 0
  fi
  [ "$state" = "$commit errored" ] && fail "GitHub received the files but could not update the website. Try again later."
  sleep 10
done
echo "The files are uploaded, but GitHub is taking longer than usual. Check https://joolok.github.io in a few minutes."
