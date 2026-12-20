# Photo portfolio

**Easiest way:** double-click `Manage site.command`. It opens a page on this Mac for adding
categories, albums and photos, previewing and publishing. Anything you remove there is moved to
`removed/`, not deleted.

Or do it by hand:

1. Put photos (JPEG, PNG, TIFF or WebP) in the album folders inside `kuvat/`.
   The first photo by file name is the album cover, unless
   you choose another on the Manage page (`cover` in `site.json`). A new folder becomes a new album.
2. Double-click `Update site.command` to rebuild the site and preview it.
3. Double-click `Publish site.command` to put it online. It shows the preview and asks before
   uploading. GitHub Pages serves the `docs/` folder.

The site is built in Finnish (top level), Swedish (`/sv/`) and English (`/en/`). Album names are
`title`, `title_sv` and `title_en` in `site.json`, category names are in `group_names`, and the
subtitle is `subtitle`, `subtitle_sv` and `subtitle_en`. A missing translation shows the Finnish text.
The “about me” texts are in `about`, and its picture is the one file in `minusta/` (never uploaded; the site gets a small crop).
Species texts are in each album's `info`, and show only in the languages that have a text.
The small labels are in `WORDS` in `build.py`.

Edit `site.json` for titles, album order, groups and the opening photo (`hero`, an album
folder), and `hero_text` (`"right"` or `"left"`) to keep the title off the subject. Set `show_placeholders` to `false` to hide albums that have no photos yet.
Everything in `docs/` is generated, so don't edit it by hand.

Publishing stops if the folder holds anything that isn't part of the website. The list of allowed
files is in `check_publish.py`. The image library's version is fixed in `requirements.txt`; change the
number there to update it, and the next start installs it.

Originals in `kuvat/` are never uploaded: keep your own backup of them.
Web copies are at most 2400 px, with location and camera data removed.
