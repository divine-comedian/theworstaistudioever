"""Wire the signup into the Pages artifact after the daily generator has run."""
import argparse
import hashlib
import html
import re
from pathlib import Path
from urllib.parse import urlsplit


def prepare(site, endpoint):
    url = urlsplit(endpoint)
    if url.scheme != "https" or not url.hostname or url.path not in ("", "/") or (
        url.username or url.password or url.query or url.fragment
    ):
        raise ValueError("NEWSLETTER_ORIGIN must be the HTTPS origin of the signup Worker")
    script = (site / "newsletter.js").read_bytes()
    version = hashlib.sha256(script).hexdigest()[:16]
    asset = site / f"newsletter.{version}.js"
    asset.write_bytes(script)
    tag = f'<script defer src="/{asset.name}" data-origin="{html.escape(endpoint.rstrip("/"), quote=True)}"></script>'
    previous = re.compile(r'<script defer src="/newsletter(?:\.[0-9a-f]{16})?\.js" data-origin="[^"]*"></script>')
    for page in [site / "index.html", *site.glob("entries/*/index.html")]:
        content = page.read_text()
        if tag in content:
            continue
        content = previous.sub("", content)
        ends = list(re.finditer(r"</body\s*>", content, re.I))
        if not ends:
            raise ValueError(f"Missing closing body in {page}")
        position = ends[-1].start()
        page.write_text(content[:position] + tag + content[position:])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("origin")
    args = parser.parse_args()
    prepare(args.site, args.origin)
