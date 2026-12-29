"""Builds wide show tiles: main background photo + colour tint + logo.

Reads the show list from the AIOMetadata row given in the CATALOG_URL secret.
Without the secret it uses the saved list in shows-wide/shows.json.
"""
import colorsys, io, json, os, re, sys, urllib.request
from PIL import Image, ImageDraw, ImageFont, ImageStat

OUT, W, H = "shows-wide", 960, 540
VERSION = 1  # raise to rebuild every tile
UA = {"User-Agent": "Mozilla/5.0 (odin-tiles)"}
ART = re.compile(r"^https://(artworks\.thetvdb\.com|image\.tmdb\.org|assets\.fanart\.tv)/")


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
        return r.read()


def direct(url):
    """Drop the private server's image-cache prefix, keep only known art sites."""
    url = re.sub(r"^https?://[^/]+/poster-cache/\w+/(?=https?://)", "", url or "")
    return url if ART.match(url) else ""


def load_shows():
    saved = json.load(open(f"{OUT}/shows.json", encoding="utf-8"))
    url = os.environ.get("CATALOG_URL", "").strip()
    if not url:
        print("No CATALOG_URL secret: using the saved list")
        return saved
    try:
        metas = []
        for _ in range(5):  # the server sends 20 at a time
            page = url if not metas else re.sub(r"\.json$", f"/skip={len(metas)}.json", url)
            found = json.loads(get(page))["metas"]
            metas += found
            if len(found) < 20:
                break
    except Exception as e:  # never print the address
        sys.exit(f"Could not read the show list ({type(e).__name__} {getattr(e, 'code', '')})")
    shows = [{"id": m.get("imdb_id") or m["id"], "name": m["name"],
              "background": direct(m.get("background")), "logo": direct(m.get("logo"))} for m in metas]
    shows = [s for s in shows if re.fullmatch(r"tt\d+", s["id"]) and s["background"]]
    if not shows:
        sys.exit("The show list was empty")
    return shows


def tint(photo):
    """A dark version of the colour along the bottom of the photo."""
    r, g, b = ImageStat.Stat(photo.crop((0, H * 6 // 10, W, H))).mean
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    rgb = colorsys.hls_to_rgb(h, min(max(l, .13), .25), min(max(s, .2 if s > .06 else s), .55))
    return tuple(round(c * 255) for c in rgb)


def tile(show):
    photo = Image.open(io.BytesIO(get(show["background"]))).convert("RGB")
    k = max(W / photo.width, H / photo.height)
    photo = photo.resize((round(photo.width * k), round(photo.height * k)), Image.LANCZOS)
    x, y = (photo.width - W) // 2, (photo.height - H) // 2
    photo = photo.crop((x, y, x + W, y + H))
    colour = tint(photo)
    ramp = Image.new("L", (1, H))
    for row in range(H):
        up = 1 - row / (H - 1)
        a = .96 - (.18 * up / .24) if up < .24 else max(0, .78 * (1 - (up - .24) / .38))
        ramp.putpixel((0, row), round(a * 255))
    photo.paste(Image.new("RGB", (W, H), colour), (0, 0), ramp.resize((W, H)))
    if show["logo"]:
        logo = Image.open(io.BytesIO(get(show["logo"]))).convert("RGBA")
        logo = logo.crop(logo.getchannel("A").getbbox())
        k = min(W * .56 / logo.width, H * .30 / logo.height)
        logo = logo.resize((max(1, round(logo.width * k)), max(1, round(logo.height * k))), Image.LANCZOS)
        alpha = logo.getchannel("A")
        if ImageStat.Stat(logo.convert("L"), alpha).mean[0] < 60:  # black logo on a dark tint
            logo = Image.merge("RGBA", (*[Image.new("L", logo.size, 255)] * 3, alpha))
        photo.paste(logo, ((W - logo.width) // 2, H - round(H * .08) - logo.height), logo)
    else:  # no logo exists: write the name instead
        name = re.sub(r" \(\d{4}\)$", "", show["name"])
        size = 92
        while size > 30 and ImageFont.load_default(size).getlength(name) > W * .8:
            size -= 4
        ImageDraw.Draw(photo).text((W // 2, round(H * .92)), name, fill="white",
                                   font=ImageFont.load_default(size), anchor="md")
    return photo


def main():
    os.makedirs(OUT, exist_ok=True)
    try:
        made = json.load(open(f"{OUT}/made.json"))
    except FileNotFoundError:
        made = {}
    shows, failed = load_shows(), 0
    for s in shows:
        key, path = f"{VERSION}|{s['background']}|{s['logo'] or 'text'}", f"{OUT}/{s['id']}.jpg"
        if made.get(s["id"]) == key and os.path.exists(path):
            continue
        try:
            tile(s).save(path, quality=86, optimize=True, progressive=True)
            made[s["id"]] = key
            print("made", s["name"])
        except Exception as e:
            failed += 1
            print("skipped", s["name"], type(e).__name__, getattr(e, "code", ""))
    json.dump(shows, open(f"{OUT}/shows.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    json.dump(made, open(f"{OUT}/made.json", "w"), indent=1, sort_keys=True)
    if failed == len(shows):
        sys.exit("No tiles could be made")


main()
