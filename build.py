#!/usr/bin/env python3
"""Builds the website into docs/ from site.json and the photos in kuvat/."""
import hashlib, io, json, random, re, shutil, sys, unicodedata
from html import escape
from pathlib import Path
from urllib.parse import unquote, urlsplit
from PIL import Image, ImageCms, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent
PHOTOS, OUT = ROOT / "kuvat", ROOT / "docs"
PORTRAIT = ROOT / "minusta"   # holds the one picture for the "about me" section
IMG = OUT / "img"
WIDTHS = (640, 1280, 2400)   # longest side, in pixels
TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
RESERVED = {"img", "assets", "sv", "en"}   # folder names the site needs for itself
used = set()
# Browsers only run and show what comes from the site itself. Inline styles are needed for photo shapes.
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; "
          "base-uri 'none'; form-action 'none'")
VERSION = hashlib.sha256(b"".join(
    p.read_bytes() for p in sorted((ROOT / "assets").iterdir()) if p.is_file())).hexdigest()[:8]


# Finnish lives at the top of the site, the others in their own folders.
LANGS = {"fi": "Suomi", "sv": "Svenska", "en": "English"}
WORDS = {
    "fi": {"soon": "Kuva tulossa", "filter": "Rajaa albumeja", "all": "Kaikki", "albums": "Albumit",
           "photo": "kuva", "others": "Muut albumit", "prev": "Edellinen", "next": "Seuraava",
           "all_albums": "Kaikki albumit", "close": "Sulje", "prev_photo": "Edellinen kuva",
           "next_photo": "Seuraava kuva", "language": "Kieli",
           "about": "Tietoa lajista", "source": "Lähde", "based": "Perustuu Wikipedian artikkeliin",
           "me": "Minusta"},
    "sv": {"soon": "Bild kommer", "filter": "Filtrera album", "all": "Alla", "albums": "Album",
           "photo": "bild", "others": "Andra album", "prev": "Föregående", "next": "Nästa",
           "all_albums": "Alla album", "close": "Stäng", "prev_photo": "Föregående bild",
           "next_photo": "Nästa bild", "language": "Språk",
           "about": "Om arten", "source": "Källa", "based": "Baserat på Wikipedia-artikeln",
           "me": "Om mig"},
    "en": {"soon": "Photo coming soon", "filter": "Filter albums", "all": "All", "albums": "Albums",
           "photo": "photo", "others": "Other albums", "prev": "Previous", "next": "Next",
           "all_albums": "All albums", "close": "Close", "prev_photo": "Previous photo",
           "next_photo": "Next photo", "language": "Language",
           "about": "About the species", "source": "Source", "based": "Based on the Wikipedia article",
           "me": "About me"},
}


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
        if not a["slug"] or a["slug"] in slugs or a["slug"] in RESERVED:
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
                if unicodedata.normalize("NFC", f.name) == unicodedata.normalize("NFC", a.get("cover", "")):
                    a["cover_photo"] = a["photos"][-1]
            except OSError as e:
                print(f"  Skipped {a['folder']}/{f.name}: {e}")
        a["empty"] = not a["photos"]
        if a["empty"]:
            if not cfg.get("show_placeholders"):
                continue
            a["photos"] = [export(f"{a['slug']}-placeholder",
                                  lambda: placeholder(a["slug"], a.get("group")))]
        a.setdefault("cover_photo", a["photos"][0])     # no cover chosen: use the first photo
        print(f"  {a['title']}: " + ("placeholder" if a["empty"] else f"{len(a['photos'])} photo(s)"))
        result.append(a)
    return result


def portrait_file():
    if not PORTRAIT.is_dir():
        return None
    return next((f for f in sorted(PORTRAIT.iterdir())
                 if not f.name.startswith(".") and f.suffix.lower() in TYPES), None)


def portrait():
    """The small picture of the photographer, cropped to 4:5 and never larger than needed."""
    f = portrait_file()
    if not f:
        return None
    digest = hashlib.sha256(f.read_bytes()).hexdigest()[:10]
    try:
        return export(f"minusta-{digest}", lambda: ImageOps.fit(
            load(f), (640, 800), Image.Resampling.LANCZOS, centering=(.5, .4)))
    except OSError as e:
        print(f"  Skipped minusta/{f.name}: {e}")


def picture(sizes, alt, up, display, eager=False):
    srcset = ", ".join(f"{up}img/{n} {w}w" for n, w, _ in sizes)
    n, w, h = sizes[min(1, len(sizes) - 1)]
    how = 'fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img src="{up}img/{n}" srcset="{srcset}" sizes="{display}" '
            f'width="{w}" height="{h}" alt="{escape(alt)}" {how} decoding="async">')


def localise(cfg, albums, lang):
    """The same site with names in one language; a missing translation falls back to Finnish."""
    names = cfg.get("group_names", {})
    cfg = {**cfg, "lang": lang, "subtitle": cfg.get(f"subtitle_{lang}") or cfg["subtitle"],
           "group_label": {g: names.get(g, {}).get(lang) or g for g in cfg["groups"]}}
    return cfg, [{**a, "title": a.get(f"title_{lang}") or a["title"]} for a in albums]


def folder_of(lang):
    return "" if lang == "fi" else lang + "/"


def switcher(cfg, root, path):
    links = ""
    for lang, name in LANGS.items():
        current = ' aria-current="true"' if lang == cfg["lang"] else ""
        links += (f'<a href="{root + folder_of(lang) + path or "./"}" lang="{lang}" hreflang="{lang}" '
                  f'aria-label="{name}"{current}>{lang.upper()}</a>')
    return f'<nav class="langs" aria-label="{WORDS[cfg["lang"]]["language"]}">{links}</nav>'


def page(cfg, title, body, root, path, share):
    """root leads to the top of the site; path is the page's address within its language."""
    url = cfg.get("url", "").rstrip("/")
    social = ""
    if url:
        here = f"{url}/{folder_of(cfg['lang'])}{path}"
        others = "".join(f'<link rel="alternate" hreflang="{lang}" href="{escape(f"{url}/{folder_of(lang)}{path}")}">\n'
                         for lang in LANGS)
        social = (f'<link rel="canonical" href="{escape(here)}">\n{others}'
                  f'<link rel="alternate" hreflang="x-default" href="{escape(f"{url}/{path}")}">\n'
                  f'<meta property="og:url" content="{escape(here)}">\n'
                  f'<meta property="og:image" content="{escape(url)}/img/{share[min(1, len(share)-1)][0]}">\n'
                  '<meta name="twitter:card" content="summary_large_image">')
    return f"""<!DOCTYPE html>
<html lang="{cfg['lang']}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{POLICY}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(cfg['subtitle'])}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:type" content="website">
{social}
<meta name="theme-color" content="#10120f">
<link rel="icon" href="{root}assets/icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{root}assets/style.css?v={VERSION}">
<script src="{root}assets/site.js?v={VERSION}" defer></script>
</head>
<body>
{body}
<footer>© {escape(cfg['name'])}</footer>
</body>
</html>
"""


def note(a, words, tag):
    """Only albums still waiting for photos get a note beside their name."""
    return f'<{tag} class="meta">{words["soon"]}</{tag}>' if a["empty"] else ""


def used_groups(cfg, albums):
    return [g for g in cfg["groups"] if any(a.get("group") == g for a in albums)]


def group_anchor(g):
    """Address ending that opens the front page with this category selected."""
    return "kategoria-" + (slugify(g) or hashlib.sha256(g.encode()).hexdigest()[:6])


def about_me(cfg, root):
    """Shown under the albums, only in languages that have a text."""
    about = cfg.get("about", {})
    if not about.get(cfg["lang"]):
        return ""
    photo = picture(cfg["portrait"], cfg["name"], root, "240px") if cfg.get("portrait") else ""
    gear = f'<p class="gear">{escape(about["gear"])}</p>' if about.get("gear") else ""
    return (f'<section class="me" id="minusta">{photo}<div><h2>{WORDS[cfg["lang"]]["me"]}</h2>'
            f'<p>{escape(about[cfg["lang"]])}</p>{gear}</div></section>')


def home(cfg, albums):
    words, root = WORDS[cfg["lang"]], "" if cfg["lang"] == "fi" else "../"
    hero = next((a for a in albums if a["folder"] == cfg.get("hero")), albums[0])
    groups = used_groups(cfg, albums)
    buttons = "".join(f'<button type="button" data-filter="{escape(g)}" data-anchor="{group_anchor(g)}" aria-pressed="false">{escape(cfg["group_label"][g])}</button>'
                      for g in groups)
    filters = (f'<div class="filters" role="group" aria-label="{words["filter"]}" hidden>'
               f'<button type="button" data-filter="" aria-pressed="true">{words["all"]}</button>{buttons}</div>'
               if len(groups) > 1 else "")
    tiles = ""
    for i, a in enumerate(albums):
        wide = " wide" if i == len(albums) - 1 and len(albums) % 2 else ""
        tiles += (f'<li class="tile{wide}" data-album="{a["slug"]}" data-group="{escape(a.get("group", ""))}"><a href="{a["slug"]}/">'
                  f'<span class="frame">{picture(a["cover_photo"], "", root, "(min-width: 700px) 50vw, 100vw")}</span>'
                  f'<span class="label"><span class="name">{escape(a["title"])}</span>'
                  f'{note(a, words, "span")}</span></a></li>\n')
    me = about_me(cfg, root)
    me_link = f'<a href="#minusta">{words["me"]}</a>' if me else ""
    side = " text-right" if cfg.get("hero_text") == "right" else ""
    return page(cfg, f"{cfg['name']} – {cfg['title']}", f"""<header class="hero{side}">
{picture(hero["cover_photo"], hero["title"], root, "100vw", eager=True)}
<div class="top"><p>{escape(cfg['name'])}</p>{me_link}{switcher(cfg, root, "")}</div>
<div class="intro">
<h1 lang="en">{escape(cfg['title'])}</h1>
<p>{escape(cfg['subtitle'])}</p>
</div>
</header>
<main id="albumit">
<h2 class="sr">{words["albums"]}</h2>
{filters}
<ul class="albums">
{tiles}</ul>
{me}
</main>""", root, "", hero["cover_photo"])


def species(cfg, a):
    """Short text about the species with its source, shown only in languages that have a text."""
    info, words = a.get("info", {}), WORDS[cfg["lang"]]
    entry = info.get(cfg["lang"], {})
    if not entry.get("text"):
        return ""
    latin = f' <i lang="la">{escape(info["latin"])}</i>' if info.get("latin") else ""
    source, url = "", entry.get("url", "")
    if url.startswith("https://"):
        parts = urlsplit(url)
        if parts.netloc.endswith(".wikipedia.org"):
            name = unquote(parts.path.rsplit("/", 1)[-1]).replace("_", " ")
            source = (f'{words["based"]} <a href="{escape(url)}">{escape(name)}</a>, '
                      f'<a href="https://creativecommons.org/licenses/by-sa/4.0/deed.{cfg["lang"]}" rel="license">CC BY-SA 4.0</a>')
        else:
            source = f'{words["source"]}: <a href="{escape(url)}">{escape(parts.netloc.removeprefix("www."))}</a>'
        source = f'<p class="source">{source}</p>'
    return (f'<section class="species" aria-label="{words["about"]}"><h2>{escape(a["title"])}{latin}</h2>'
            f'<p>{escape(entry["text"])}</p>{source}</section>')


def album(cfg, albums, i):
    a, words = albums[i], WORDS[cfg["lang"]]
    root = "../" if cfg["lang"] == "fi" else "../../"
    shots = ""
    for n, sizes in enumerate(a["photos"], 1):
        big, w, h = sizes[-1]
        alt = a["title"] if len(a["photos"]) == 1 else f'{a["title"]}, {words["photo"]} {n}/{len(a["photos"])}'
        # As tall as 86% of the window at most, the same limit as in style.css
        display = f"(min-width: 700px) min(96vw, {86 * w / h:.0f}vh), 100vw"
        shots += (f'<a class="shot" href="{root}img/{big}" style="--r:{w / h:.4f}">'
                  f'{picture(sizes, alt, root, display, eager=n == 1)}</a>\n')
    back, groups = "", used_groups(cfg, albums)
    if len(groups) > 1 and a.get("group") in groups:
        # The album's name at the end brings the visitor back to the same place in the list
        back = (f'<a class="back" href="../#{group_anchor(a["group"])}/{a["slug"]}">'
                f'<span aria-hidden="true">← </span>{escape(cfg["group_label"][a["group"]])}</a>')
    nav = ""
    if len(albums) > 1:
        # Stay within the category, unless this is its only album
        near = [b for b in albums if b.get("group") == a.get("group")]
        if len(near) < 2:
            near = albums
        at = near.index(a)
        prev, nxt = near[at - 1], near[(at + 1) % len(near)]
        nav = (f'<nav class="pager" aria-label="{words["others"]}">'
               f'<a href="../{prev["slug"]}/" rel="prev"><span>{words["prev"]}</span>{escape(prev["title"])}</a>{back}'
               f'<a href="../{nxt["slug"]}/" rel="next"><span>{words["next"]}</span>{escape(nxt["title"])}</a></nav>')
    single = " single" if len(a["photos"]) == 1 else ""
    return page(cfg, f"{a['title']} – {cfg['name']}", f"""<header class="bar">
<a href="../">{escape(cfg['name'])}</a><a href="../#albumit">{words["all_albums"]}</a>{switcher(cfg, root, a["slug"] + "/")}
</header>
<main>
{back}
<div class="heading"><h1>{escape(a['title'])}</h1>{note(a, words, "p")}</div>
<div class="gallery{single}">
{shots}</div>
{species(cfg, a)}
{nav}
</main>
<dialog class="viewer" aria-label="{escape(a['title'])}">
<img alt="">
<button type="button" class="close" aria-label="{words["close"]}">✕</button>
<button type="button" class="prev" aria-label="{words["prev_photo"]}">←</button>
<button type="button" class="next" aria-label="{words["next_photo"]}">→</button>
<p class="count" aria-live="polite"></p>
</dialog>""", root, a["slug"] + "/", a["cover_photo"])


def main():
    cfg = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    IMG.mkdir(parents=True, exist_ok=True)
    print("Building the site…")
    albums = collect(cfg)
    if not albums:
        sys.exit("No albums to show. Add photos to a folder inside kuvat/.")
    cfg["portrait"] = portrait()
    shutil.copytree(ROOT / "assets", OUT / "assets", dirs_exist_ok=True)
    (OUT / ".nojekyll").touch()
    for lang in LANGS:
        base = OUT / folder_of(lang)
        base.mkdir(exist_ok=True)
        local, named = localise(cfg, albums, lang)
        (base / "index.html").write_text(home(local, named), encoding="utf-8")
        for i, a in enumerate(named):
            (base / a["slug"]).mkdir(exist_ok=True)
            (base / a["slug"] / "index.html").write_text(album(local, named, i), encoding="utf-8")
    # Clear out images and pages that no longer belong to the site (docs/ is all generated)
    for f in IMG.iterdir():
        if f.name not in used:
            f.unlink()
    keep = {a["slug"] for a in albums} | RESERVED
    for lang in LANGS:
        for d in (OUT / folder_of(lang)).iterdir():
            if d.is_dir() and d.name not in keep and [x.name for x in d.iterdir()] == ["index.html"]:
                shutil.rmtree(d)
    print(f"Done: {len(albums)} albums in {len(LANGS)} languages, in docs/")


if __name__ == "__main__":
    main()
