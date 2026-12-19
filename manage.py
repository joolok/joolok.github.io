#!/usr/bin/env python3
"""Local page for managing the portfolio. It only answers to this computer."""
import hashlib, io, json, mimetypes, os, re, shutil, subprocess, sys, threading, time, unicodedata
import urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from PIL import Image, ImageOps

from build import OUT, PHOTOS, PORTRAIT, RESERVED, ROOT, TYPES, portrait_file, slugify

PORT = int(os.environ.get("PORTFOLIO_PORT", "8130"))
CONFIG = ROOT / "site.json"
REMOVED = ROOT / "removed"          # removed photos and albums wait here, never uploaded
MAX_UPLOAD = 300 * 1024 * 1024
lock = threading.RLock()            # one change or build at a time
publishing = {"running": False, "ok": None, "log": ""}


class Problem(Exception):
    """A message that is shown to the user as it is."""
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def nfc(text):
    return unicodedata.normalize("NFC", text)


def read_config():
    raw = CONFIG.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()[:16]


def write_config(cfg):
    """Same layout as before: one album per line, so the file stays easy to read."""
    def dump(value):
        return json.dumps(value, ensure_ascii=False)
    lines = []
    for key, value in cfg.items():
        if key == "albums":
            rows = ",\n".join("    " + dump(a) for a in value)
            lines.append(f'  "albums": [\n{rows}\n  ]' if rows else '  "albums": []')
        else:
            lines.append(f"  {dump(key)}: {dump(value)}")
    temp = CONFIG.with_suffix(".tmp")
    temp.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
    temp.replace(CONFIG)


def photo_files(folder):
    path = PHOTOS / folder
    if not path.is_dir():
        return []
    return [f.name for f in sorted(path.iterdir(), key=lambda p: p.name.lower())
            if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in TYPES]


def all_albums(cfg):
    """Albums in site.json, followed by folders that were added by hand."""
    albums = [dict(a) for a in cfg["albums"]]
    known = {nfc(a["folder"]) for a in albums}
    PHOTOS.mkdir(exist_ok=True)
    for d in sorted(PHOTOS.iterdir()):
        if d.is_dir() and not d.name.startswith(".") and nfc(d.name) not in known:
            albums.append({"folder": d.name, "title": nfc(d.name)})
    return albums


def state():
    cfg, version = read_config()
    albums = [{**a, "photos": photo_files(a["folder"])} for a in all_albums(cfg)]
    picture = portrait_file()
    stamp = picture.stat().st_mtime_ns if picture else 0      # lets the browser notice a new picture
    return {"version": version, "portrait": str(stamp) if picture else "", "config": {**cfg, "albums": albums}}


def find_album(folder):
    cfg, _ = read_config()
    for a in all_albums(cfg):
        if a["folder"] == folder:
            return a
    raise Problem("That album no longer exists. Reload the page.", 404)


def text(value, what, limit=200):
    value = nfc(str(value or "")).strip()
    if not value:
        raise Problem(f"{what} can't be empty.")
    return value[:limit]


def translations(value, limit):
    """Swedish and English texts; empty ones are left out, so the site shows the Finnish text."""
    found = {}
    for lang in ("sv", "en"):
        translated = nfc(str((value or {}).get(lang) or "")).strip()[:limit]
        if translated:
            found[lang] = translated
    return found


def species_info(value):
    """Scientific name, and for each language a short text and the page it is based on."""
    info = {}
    latin = nfc(str((value or {}).get("latin") or "")).strip()[:80]
    if latin:
        info["latin"] = latin
    for lang in ("fi", "sv", "en"):
        given = (value or {}).get(lang) or {}
        entry = {"text": nfc(str(given.get("text") or "")).strip()[:1500],
                 "url": str(given.get("url") or "").strip()[:500]}
        if entry["url"] and not re.fullmatch(r"https://[^\s/]+\S*", entry["url"]):
            raise Problem("A source link must start with https://")
        entry = {k: v for k, v in entry.items() if v}
        if entry:
            info[lang] = entry
    return info


def wikipedia(lang, title):
    query = urlencode({"action": "query", "format": "json", "redirects": 1, "titles": title, "explaintext": 1,
                       "prop": "extracts|langlinks|info|pageprops", "ppprop": "disambiguation",
                       "inprop": "url", "lllimit": 500})
    request = urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php?{query}",
                                     headers={"User-Agent": "photo-portfolio-manager/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            page = next(iter(json.load(response)["query"]["pages"].values()))
    except urllib.error.HTTPError as e:
        raise Problem("Wikipedia is busy. Wait a minute and try again." if e.code == 429
                      else f"Wikipedia answered with an error ({e.code}). Try again later.", 502)
    except (OSError, ValueError, KeyError):
        raise Problem("Can't reach Wikipedia. Check your internet connection.", 502)
    return None if "missing" in page or "invalid" in page else page


def draft(article):
    """The first few sentences, about 200 to 400 characters, as a starting point for editing."""
    body = " ".join(line.strip() for line in article.splitlines() if line.strip() and not line.startswith("="))
    result = ""
    for sentence in re.split(r"(?<=[a-zåäö)][.!?])\s+(?=[A-ZÅÄÖ])", body):
        if result and (len(result) >= 200 or len(result) + len(sentence) > 400):
            break
        result = f"{result} {sentence}".strip()
    return result[:600]


def fetch_species(data):
    """Look the album up in Finnish Wikipedia and follow its links to Swedish and English."""
    album = find_album(data.get("album"))
    title = album["title"]
    url = urlsplit(album.get("info", {}).get("fi", {}).get("url", ""))
    if url.netloc == "fi.wikipedia.org" and url.path.startswith("/wiki/"):
        title = unquote(url.path[len("/wiki/"):])
    page = wikipedia("fi", title)
    if not page or not page.get("extract"):
        raise Problem(f'Finnish Wikipedia has no article called "{title}". Paste the right link into the Finnish source field and fetch again.', 404)
    if "disambiguation" in page.get("pageprops", {}):
        raise Problem(f'"{title}" has several meanings in Wikipedia. Paste the right link into the Finnish source field and fetch again.', 404)
    latin = re.search(r"\(([A-Z][a-z]+ [a-z]+)\b", page["extract"][:400])
    info = {"latin": latin[1] if latin else "", "fi": {"text": draft(page["extract"]), "url": page["fullurl"]}}
    links = {link["lang"]: link["*"] for link in page.get("langlinks", [])}
    for lang in ("sv", "en"):
        other = wikipedia(lang, links[lang]) if lang in links else None
        if other and other.get("extract"):
            info[lang] = {"text": draft(other["extract"]), "url": other["fullurl"]}
    return {"info": info}


def save(data):
    cfg, version = read_config()
    if data.get("version") != version:
        raise Problem("The site was changed somewhere else. Reload the page and try again.", 409)
    new = data["config"]
    groups = [text(g, "A category name", 40) for g in new["groups"]]
    if len({g.casefold() for g in groups}) != len(groups):
        raise Problem("There is already a category with that name.")
    albums, slugs = [], set()
    existing = {a["folder"] for a in all_albums(cfg)}
    for a in new["albums"]:
        title = text(a.get("title"), "An album name", 80)
        folder = a.get("folder")
        if not folder:                                # a new album: name the folder after it
            folder = base = slugify(title) or "albumi"
            n = 2
            taken = {slugify(f) for f in existing} | slugs | RESERVED
            while folder in taken:
                folder, n = f"{base}-{n}", n + 1
        elif folder not in existing:
            raise Problem("That album no longer exists. Reload the page.", 409)
        slug = slugify(folder)
        if not slug or slug in slugs or slug in RESERVED:
            raise Problem(f'The folder name "{folder}" is reserved or clashes with another album. Rename the folder.')
        slugs.add(slug)
        row = {"folder": folder, "title": title}
        names = translations({lang: a.get(f"title_{lang}") for lang in ("sv", "en")}, 80)
        row.update({f"title_{lang}": name for lang, name in names.items()})
        if a.get("year") not in (None, ""):
            try:
                row["year"] = int(a["year"])
            except (TypeError, ValueError):
                raise Problem("The year must be a number, for example 2026.")
            if not 1800 <= row["year"] <= 2200:
                raise Problem("The year must be a number, for example 2026.")
        if a.get("group"):
            if a["group"] not in groups:
                raise Problem(f'There is no category called "{a["group"]}".')
            row["group"] = a["group"]
        if a.get("cover") in photo_files(folder):
            row["cover"] = a["cover"]
        info = species_info(a.get("info"))
        if info:
            row["info"] = info
        albums.append(row)
    cfg["title"] = text(new.get("title"), "The site title")
    cfg["subtitle"] = text(new.get("subtitle"), "The subtitle")
    cfg["hero"] = new["hero"] if new.get("hero") in {a["folder"] for a in albums} else cfg.get("hero", "")
    cfg["hero_text"] = "right" if new.get("hero_text") == "right" else "left"
    for lang in ("sv", "en"):
        cfg.pop(f"subtitle_{lang}", None)
    subtitles = translations({lang: new.get(f"subtitle_{lang}") for lang in ("sv", "en")}, 200)
    cfg.update({f"subtitle_{lang}": value for lang, value in subtitles.items()})
    about = {key: nfc(str((new.get("about") or {}).get(key) or "")).strip()[:limit]
             for key, limit in (("fi", 2000), ("sv", 2000), ("en", 2000), ("gear", 200))}
    cfg["about"] = {key: value for key, value in about.items() if value}
    names = {nfc(str(g)).strip(): translations(v, 40) for g, v in (new.get("group_names") or {}).items()}
    for key in ("groups", "group_names", "albums"):      # keep the long lists last in the file
        cfg.pop(key, None)
    cfg["groups"] = groups
    cfg["group_names"] = {g: names[g] for g in groups if names.get(g)}
    cfg["albums"] = albums
    for a in albums:
        (PHOTOS / a["folder"]).mkdir(parents=True, exist_ok=True)
    write_config(cfg)
    return state()


def set_aside(path):
    """Move to removed/ instead of deleting."""
    REMOVED.mkdir(exist_ok=True)
    stamp, n = time.strftime("%Y-%m-%d %H.%M.%S"), 1
    target = REMOVED / f"{stamp} {path.name}"
    while target.exists():
        n += 1
        target = REMOVED / f"{stamp} ({n}) {path.name}"
    shutil.move(path, target)


def remove_album(data):
    album = find_album(data.get("album"))
    path = PHOTOS / album["folder"]
    if path.is_dir():
        if any(not f.name.startswith(".") for f in path.iterdir()):
            set_aside(path)
        else:
            shutil.rmtree(path)
    cfg, _ = read_config()
    cfg["albums"] = [a for a in cfg["albums"] if a["folder"] != album["folder"]]
    write_config(cfg)
    return state()


def photo_path(folder, name):
    album = find_album(folder)
    if name not in photo_files(album["folder"]):
        raise Problem("That photo no longer exists. Reload the page.", 404)
    return PHOTOS / album["folder"] / name


def remove_photo(data):
    set_aside(photo_path(data.get("album"), data.get("name")))
    return state()


def check_photo(name, body):
    """Returns a safe file name, or says why the file can't be used."""
    name = nfc(name).replace("\\", "/").split("/")[-1].strip().lstrip(".")
    stem, suffix = Path(name).stem, Path(name).suffix
    if not stem or suffix.lower() not in TYPES:
        raise Problem(f"{name}: this file type isn't supported. Export it as JPEG first.")
    try:
        with Image.open(io.BytesIO(body)) as im:
            im.verify()
    except Exception:
        raise Problem(f"{name}: this file isn't a readable photo.")
    return name


def set_portrait(name, body):
    name = check_photo(name, body)
    PORTRAIT.mkdir(exist_ok=True)
    temp = PORTRAIT / ".new.part"
    temp.write_bytes(body)
    while old := portrait_file():
        set_aside(old)
    temp.replace(PORTRAIT / f"portrait{Path(name).suffix.lower()}")
    return state()


def add_photo(folder, name, body):
    album = find_album(folder)
    name = check_photo(name, body)
    stem, suffix = Path(name).stem, Path(name).suffix
    path = PHOTOS / album["folder"]
    path.mkdir(parents=True, exist_ok=True)
    target, n = path / name, 2
    while target.exists():
        if target.read_bytes() == body:
            return state()                            # the same photo is already there
        target, n = path / f"{stem}-{n}{suffix}", n + 1
    temp = path / f".{target.name}.part"
    temp.write_bytes(body)
    temp.replace(target)
    return state()


thumbs = {}


def thumbnail(path):
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key not in thumbs:
        with Image.open(path) as im:
            im.draft("RGB", (640, 640))
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((360, 360))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=80)
        thumbs[key] = out.getvalue()
    return thumbs[key]


def build(_=None):
    run = subprocess.run([sys.executable, "build.py"], cwd=ROOT, capture_output=True, text=True)
    if run.returncode:
        lines = (run.stderr or run.stdout).strip().splitlines()
        raise Problem(lines[-1] if lines else "The site could not be built.", 500)
    return {"log": run.stdout}


def publish(_=None):
    if publishing["running"]:
        raise Problem("Publishing is already under way.", 409)
    publishing.update(running=True, ok=None, log="")

    def work():
        code = 1
        try:
            run = subprocess.Popen(["/bin/zsh", "Publish site.command", "--yes"], cwd=ROOT, text=True,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            for line in run.stdout:
                publishing["log"] += line
            code = run.wait()
        except OSError as e:
            publishing["log"] += f"\n{e}"
        finally:
            publishing.update(running=False, ok=code == 0)

    threading.Thread(target=work, daemon=True).start()
    return publishing


ACTIONS = {"/api/save": save, "/api/album/remove": remove_album, "/api/photo/remove": remove_photo,
           "/api/species": fetch_species, "/api/build": build, "/api/publish": publish}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value, status=200):
        self.send(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def local(self):
        """Refuse other websites that try to reach this page through the browser."""
        if self.headers.get("Host") not in {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}:
            raise Problem("Not allowed.", 403)

    def answer(self, work):
        try:
            self.local()
            work()
        except Problem as e:
            self.send_json({"error": str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            print(f"Error: {e!r}", file=sys.stderr)
            self.send_json({"error": f"Something went wrong: {e}"}, 500)

    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)

    def get(self):
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            self.send(200, (ROOT / "manage.html").read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/api/state":
            with lock:
                result = state()
            self.send_json(result)
        elif url.path == "/api/publish":
            self.send_json(publishing)
        elif url.path == "/thumb":
            self.send(200, thumbnail(photo_path(query.get("album"), query.get("name"))), "image/jpeg")
        elif url.path == "/portrait":
            if not portrait_file():
                raise Problem("There is no picture yet.", 404)
            self.send(200, thumbnail(portrait_file()), "image/jpeg")
        elif url.path.startswith("/preview/"):
            path = (OUT / unquote(url.path[len("/preview/"):])).resolve()
            if path.is_dir():
                path = path / "index.html"
            if not path.is_relative_to(OUT.resolve()) or not path.is_file():
                raise Problem("Page not found.", 404)
            kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send(200, path.read_bytes(), kind + ("; charset=utf-8" if kind.startswith("text/") else ""))
        else:
            raise Problem("Page not found.", 404)

    def post(self):
        # Browsers don't let other websites send this header here
        if self.headers.get("X-Portfolio") != "1":
            raise Problem("Not allowed.", 403)
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_UPLOAD:
            raise Problem("That file is too large (over 300 MB).", 413)
        body = self.rfile.read(size)
        url = urlsplit(self.path)
        if publishing["running"]:
            raise Problem("Wait until publishing has finished.", 409)
        with lock:
            if url.path == "/api/photo":
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                result = add_photo(query.get("album"), query.get("name", ""), body)
            elif url.path == "/api/portrait":
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                result = set_portrait(query.get("name", ""), body)
            elif url.path in ACTIONS:
                result = ACTIONS[url.path](json.loads(body or b"{}"))
            else:
                raise Problem("Page not found.", 404)
        self.send_json(result)


if __name__ == "__main__":
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"Already running at http://localhost:{PORT}")
    print(f"Manage your site at http://localhost:{PORT}\nKeep this window open while you work. Close it when you're done.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
