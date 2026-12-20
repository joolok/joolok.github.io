#!/bin/zsh
# Double-click: opens a page on this Mac for managing categories, albums and photos.
cd "$(dirname "$0")" || exit 1
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up…"
  python3 -m venv .venv || exit 1
fi
.venv/bin/python -c "import PIL; assert f'Pillow=={PIL.__version__}' == open('requirements.txt').read().strip()" 2>/dev/null || .venv/bin/pip install -q -r requirements.txt || exit 1
(sleep 1; open http://localhost:8130) &
exec .venv/bin/python manage.py
