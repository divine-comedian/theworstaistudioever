"""Build JSON Feed and the latest-entry shortcut from published files."""
import json
import sys
from pathlib import Path
from urllib.parse import quote


def local_asset(directory, name):
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        return None
    candidate = directory / name
    if candidate.resolve().is_relative_to(directory.resolve()) and candidate.is_file():
        return quote(candidate.relative_to(directory).as_posix())
    return None


def feed_item(entry, base, studio_icon):
    concept = json.loads((entry / "concept.json").read_text())
    slug = concept["slug"]
    url = f"{base}/entries/{slug}/"
    kit = concept.get("brand_kit") or {}
    logos = kit.get("logo") or {}
    mark = None
    for name in (logos.get("icon_file"), logos.get("primary_file")):
        if name and Path(name).suffix.lower() in {".png", ".jpg", ".jpeg"}:
            mark = local_asset(entry, name)
            if mark:
                break

    images = (concept.get("images") or {}).get("items", [])
    hero = next((image.get("file") for image in images if image.get("role") == "hero"), None)
    # build-entry-metadata.py also exports a studio-logo JPEG for image-less builds.
    # Only advertise that export as a hero when its source is a real build image.
    cover = None
    if local_asset(entry, hero or "hero.webp"):
        cover = local_asset(entry, "social-preview.jpg")

    summary = concept.get("one_liner") or (concept.get("hero") or {}).get("sub", "")
    item = {
        "id": url, "url": url, "title": concept["tagline"], "summary": summary,
        "content_text": summary, "date_published": concept["date"] + "T00:00:00Z",
        "_studio": {
            "app_name": concept.get("product_name", ""), "slug": slug, "demo_url": url + "demo.html",
            "assets": {"logo_url": url + mark if mark else None, "hero_url": url + cover if cover else None},
        },
    }
    palette = (concept.get("design_direction") or {}).get("palette") or {}
    if palette.get("bg") and (palette.get("ink") or palette.get("fg")):
        item["_studio"]["palette"] = {"bg": palette["bg"], "ink": palette.get("ink") or palette["fg"]}
    image = url + (cover or mark) if cover or mark else studio_icon
    if image:
        item["image"] = image
    return item


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def build(site, base, summary):
    feed = {"version": "https://jsonfeed.org/version/1.1", "title": "theworstaistudioever",
            "home_page_url": base + "/", "feed_url": base + "/feed.json", "description": summary}
    for name in ("favicon.png", "logo.png"):
        if local_asset(site, name):
            feed["icon"] = base + "/" + name
            break
    items = [feed_item(path.parent, base, feed.get("icon")) for path in sorted((site / "entries").glob("*/concept.json"))]
    items.sort(key=lambda item: (item["date_published"], item["_studio"]["slug"]), reverse=True)
    write(site / "feed.json", {**feed, "items": items})
    latest = items[0]
    studio = latest["_studio"]
    write(site / "latest.json", {"app_name": studio["app_name"], "tagline": latest["title"],
          "description": latest["summary"], "url": latest["url"], "demo_url": studio["demo_url"],
          "date_published": latest["date_published"], "slug": studio["slug"]})


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
