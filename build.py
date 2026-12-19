#!/usr/bin/env python3
"""Builds the website into docs/ from site.json and the photos in kuvat/."""
import hashlib, io, json, random, re, shutil, sys, unicodedata
from html import escape
from pathlib import Path
from PIL import Image, ImageCms, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent
PHOTOS, OUT = ROOT / "kuvat", ROOT / "docs"
IMG = OUT / "img"
WIDTHS = (640, 1280, 2400)   # longest side, in pixels
TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
used = set()
VERSION = hashlib.sha256(b"".join(
    p.read_bytes() for p in sorted((ROOT / "assets").iterdir()) if p.is_file())).hexdigest()[:8]


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def load(path):
    """Open upright and in sRGB. Metadata is dropped because only pixels are kept."""
    im = Image.open(path)
    icc = im.info.get("icc_profile")
    im = ImageOps.exif_transpose(im)
    if icc and im.mode == "RGB":
        try:
            im = ImageCms.profileToProfile(
                im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"))
        except ImageCms.PyCMSError:
            pass
    im = im.convert("RGB")
    clean = Image.new("RGB", im.size)
    clean.paste(im)
    return clean


def export(key, opener):
    """Write the web sizes once; returns [(filename, width, height)], smallest first."""
    marker = IMG / f"{key}.json"
    used.add(marker.name)
    if marker.exists():
        sizes = json.loads(marker.read_text())
        if all((IMG / s[0]).exists() for s in sizes):
            used.update(s[0] for s in sizes)
            return sizes
    im, sizes = opener(), []
    for w in WIDTHS:
        copy = im.copy()
        copy.thumbnail((w, w), Image.Resampling.LANCZOS)
        if sizes and copy.width == sizes[-1][1]:
            break
        name = f"{key}-{w}.webp"
        copy.save(IMG / name, quality=84, method=5)
        used.add(name)
        sizes.append([name, copy.width, copy.height])
    marker.write_text(json.dumps(sizes))
    return sizes


def placeholder(slug, group):
    """Soft out-of-focus colours, standing in until real photos are added."""
    rnd = random.Random(slug)
    tones = {"Linnut": [(62, 84, 44), (98, 112, 58), (38, 56, 36), (142, 128, 62)],
             "Nisäkkäät": [(112, 70, 38), (70, 52, 36), (146, 96, 52), (52, 58, 38)],
             "Maisemat": [(60, 84, 96), (110, 124, 122), (36, 52, 60), (168, 140, 104)]}
    colours = tones.get(group, tones["Linnut"])
    im = Image.new("RGB", (1200, 900), (26, 32, 24))
    draw = ImageDraw.Draw(im)
    for _ in range(34):
        x, y, r = rnd.randint(0, 1200), rnd.randint(0, 900), rnd.randint(50, 230)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=rnd.choice(colours))
    return im.filter(ImageFilter.GaussianBlur(60))


def collect(cfg):
    albums = [dict(a) for a in cfg["albums"]]
    known = {unicodedata.normalize("NFC", a["folder"]) for a in albums}
    PHOTOS.mkdir(exist_ok=True)
    for d in sorted(PHOTOS.iterdir()):     # a new folder becomes a new album
        if d.is_dir() and not d.name.startswith(".") and unicodedata.normalize("NFC", d.name) not in known:
            albums.append({"folder": d.name, "title": d.name})
    result, slugs = [], set()
    for a in albums:
        a["slug"] = slugify(a["folder"])
        if not a["slug"] or a["slug"] in slugs or a["slug"] in {"img", "assets"}:
            sys.exit(f'Folder name "{a["folder"]}" cannot be used or clashes with another. Rename it.')
        slugs.add(a["slug"])
        folder, a["photos"] = PHOTOS / a["folder"], []
        files = sorted(folder.iterdir(), key=lambda p: p.name.lower()) if folder.is_dir() else []
        for f in files:
            if f.name.startswith("."):
                continue
            if f.suffix.lower() not in TYPES:
                print(f"  Skipped {a['folder']}/{f.name}: export it as JPEG first")
                continue
            digest = hashlib.sha256(f.read_bytes()).hexdigest()[:10]
            try:
                a["photos"].append(export(f"{a['slug']}-{digest}", lambda: load(f)))
            except OSError as e:
                print(f"  Skipped {a['folder']}/{f.name}: {e}")
        a["empty"] = not a["photos"]
        if a["empty"]:
            if not cfg.get("show_placeholders"):
                continue
            a["photos"] = [export(f"{a['slug']}-placeholder",
                                  lambda: placeholder(a["slug"], a.get("group")))]
        print(f"  {a['title']}: " + ("placeholder" if a["empty"] else f"{len(a['photos'])} photo(s)"))
        result.append(a)
    return result


def picture(sizes, alt, up, display, eager=False):
    srcset = ", ".join(f"{up}img/{n} {w}w" for n, w, _ in sizes)
    n, w, h = sizes[min(1, len(sizes) - 1)]
    how = 'fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img src="{up}img/{n}" srcset="{srcset}" sizes="{display}" '
            f'width="{w}" height="{h}" alt="{escape(alt)}" {how} decoding="async">')


def page(cfg, title, body, up, path, share):
    url = cfg.get("url", "").rstrip("/")
    social = ""
    if url:
        social = (f'<link rel="canonical" href="{escape(url)}/{path}">\n'
                  f'<meta property="og:url" content="{escape(url)}/{path}">\n'
                  f'<meta property="og:image" content="{escape(url)}/img/{share[min(1, len(share)-1)][0]}">\n'
                  '<meta name="twitter:card" content="summary_large_image">')
    return f"""<!DOCTYPE html>
<html lang="fi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(cfg['subtitle'])}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:type" content="website">
{social}
<meta name="theme-color" content="#10120f">
<link rel="icon" href="{up}assets/icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{up}assets/style.css?v={VERSION}">
<script src="{up}assets/site.js?v={VERSION}" defer></script>
</head>
<body>
{body}
<footer>© {escape(cfg['name'])}</footer>
</body>
</html>
"""


def meta(a):
    note = "Kuva tulossa" if a["empty"] else ""
    return " · ".join(str(x) for x in (a.get("year"), note) if x)


def home(cfg, albums):
    hero = next((a for a in albums if a["folder"] == cfg.get("hero")), albums[0])
    groups = [g for g in cfg["groups"] if any(a.get("group") == g for a in albums)]
    buttons = "".join(f'<button type="button" data-filter="{escape(g)}" aria-pressed="false">{escape(g)}</button>'
                      for g in groups)
    filters = (f'<div class="filters" role="group" aria-label="Rajaa albumeja" hidden>'
               f'<button type="button" data-filter="" aria-pressed="true">Kaikki</button>{buttons}</div>'
               if len(groups) > 1 else "")
    tiles = ""
    for i, a in enumerate(albums):
        wide = " wide" if i == len(albums) - 1 and len(albums) % 2 else ""
        tiles += (f'<li class="tile{wide}" data-group="{escape(a.get("group", ""))}"><a href="{a["slug"]}/">'
                  f'<span class="frame">{picture(a["photos"][0], "", "", "(min-width: 700px) 50vw, 100vw")}</span>'
                  f'<span class="label"><span class="name">{escape(a["title"])}</span>'
                  f'<span class="meta">{escape(meta(a))}</span></span></a></li>\n')
    side = " text-right" if cfg.get("hero_text") == "right" else ""
    return page(cfg, f"{cfg['name']} – {cfg['title']}", f"""<header class="hero{side}">
{picture(hero["photos"][0], hero["title"], "", "100vw", eager=True)}
<p class="owner">{escape(cfg['name'])}</p>
<div class="intro">
<h1 lang="en">{escape(cfg['title'])}</h1>
<p>{escape(cfg['subtitle'])}</p>
</div>
</header>
<main id="albumit">
<h2 class="sr">Albumit</h2>
{filters}
<ul class="albums">
{tiles}</ul>
</main>""", "", "", hero["photos"][0])


def album(cfg, albums, i):
    a = albums[i]
    shots = ""
    for n, sizes in enumerate(a["photos"], 1):
        big, w, h = sizes[-1]
        alt = a["title"] if len(a["photos"]) == 1 else f'{a["title"]}, kuva {n}/{len(a["photos"])}'
        display = "96vw" if len(a["photos"]) == 1 else "(min-width: 700px) 60vw, 100vw"
        shots += (f'<a class="shot" href="../img/{big}" style="--r:{w / h:.4f}">'
                  f'{picture(sizes, alt, "../", display, eager=n == 1)}</a>\n')
    nav = ""
    if len(albums) > 1:
        prev, nxt = albums[i - 1], albums[(i + 1) % len(albums)]
        nav = (f'<nav class="pager" aria-label="Muut albumit">'
               f'<a href="../{prev["slug"]}/" rel="prev"><span>Edellinen</span>{escape(prev["title"])}</a>'
               f'<a href="../{nxt["slug"]}/" rel="next"><span>Seuraava</span>{escape(nxt["title"])}</a></nav>')
    single = " single" if len(a["photos"]) == 1 else ""
    return page(cfg, f"{a['title']} – {cfg['name']}", f"""<header class="bar">
<a href="../">{escape(cfg['name'])}</a><a href="../#albumit">Kaikki albumit</a>
</header>
<main>
<div class="heading"><h1>{escape(a['title'])}</h1><p>{escape(meta(a))}</p></div>
<div class="gallery{single}">
{shots}</div>
{nav}
</main>
<dialog class="viewer" aria-label="{escape(a['title'])}">
<img alt="">
<button type="button" class="close" aria-label="Sulje">✕</button>
<button type="button" class="prev" aria-label="Edellinen kuva">←</button>
<button type="button" class="next" aria-label="Seuraava kuva">→</button>
<p class="count" aria-live="polite"></p>
</dialog>""", "../", a["slug"] + "/", a["photos"][0])


def main():
    cfg = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    IMG.mkdir(parents=True, exist_ok=True)
    print("Building the site…")
    albums = collect(cfg)
    if not albums:
        sys.exit("No albums to show. Add photos to a folder inside kuvat/.")
    shutil.copytree(ROOT / "assets", OUT / "assets", dirs_exist_ok=True)
    (OUT / ".nojekyll").touch()
    (OUT / "index.html").write_text(home(cfg, albums), encoding="utf-8")
    for i, a in enumerate(albums):
        (OUT / a["slug"]).mkdir(exist_ok=True)
        (OUT / a["slug"] / "index.html").write_text(album(cfg, albums, i), encoding="utf-8")
    # Clear out images and pages that no longer belong to the site (docs/ is all generated)
    for f in IMG.iterdir():
        if f.name not in used:
            f.unlink()
    keep = {a["slug"] for a in albums} | {"img", "assets"}
    for d in OUT.iterdir():
        if d.is_dir() and d.name not in keep and [x.name for x in d.iterdir()] == ["index.html"]:
            shutil.rmtree(d)
    print(f"Done: {len(albums)} albums in docs/")


if __name__ == "__main__":
    main()
