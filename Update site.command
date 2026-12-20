#!/bin/zsh
# Double-click: rebuilds the site from kuvat/ and opens a preview on this Mac.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up…"
  python3 -m venv .venv || exit 1
fi
.venv/bin/python -c "import PIL; assert f'Pillow=={PIL.__version__}' == open('requirements.txt').read().strip()" 2>/dev/null || .venv/bin/pip install -q -r requirements.txt || exit 1
.venv/bin/python build.py || exit 1
echo "Preview: http://localhost:8123  (close this window to stop)"
(sleep 1; open http://localhost:8123) &
exec .venv/bin/python -m http.server 8123 --bind 127.0.0.1 --directory docs
