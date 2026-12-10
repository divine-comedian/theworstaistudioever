"""Preview or send the studio's weekly Resend broadcast."""
import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from weekly_layouts import DESIGNS, DIRECTORY_TITLE, render


def issue(items, monday, design="directory", studio_icon=None):
    end = monday + timedelta(days=7)
    builds = [item for item in items if monday <= date.fromisoformat(item["date_published"][:10]) < end]
    if not builds:
        return None
    builds.sort(key=lambda item: item["date_published"], reverse=True)
    sunday = end - timedelta(days=1)
    period = f"{monday:%b} {monday.day} – {sunday:%b} {sunday.day}, {sunday.year}"
    subject = DIRECTORY_TITLE if design == "directory" else "The weekly builds"
    name = f"Studio weekly builds / {monday.isoformat()}"
    return {
        "name": name,
        "subject": f"{subject} · {period}",
        "html": classic_html(builds, period) if design == "classic" else render(design, builds, period, studio_icon),
    }


def classic_html(builds, period):
    rows = []
    for build in builds:
        rows.append(
            '<div style="border-top:1px solid #cec9c0;padding:16px 0">'
            f'<a style="font:bold 20px Georgia,serif;color:#231f1c" href="{escape(build["url"], quote=True)}">'
            f'{escape(build["title"])}</a><p style="margin:6px 0">{escape(build["summary"])}</p></div>'
        )
    return (
        '<div style="max-width:560px;margin:auto;padding:24px;color:#231f1c;font:16px/1.5 Arial,sans-serif">'
        '<p style="font:13px monospace">THE WORST AI STUDIO EVER</p>'
        '<h1 style="font:italic 36px Georgia,serif;margin-bottom:4px">The weekly builds</h1>'
        f'<p style="margin-top:0">{period}</p>' + "".join(rows) +
        '<p style="font-size:13px">You signed up for the studio’s weekly builds. '
        '<a href="{{{RESEND_UNSUBSCRIBE_URL}}}">Unsubscribe</a></p></div>'
    )


def resend(path, body=None):
    request = Request(
        "https://api.resend.com" + path, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + os.environ["RESEND_API_KEY"], "Content-Type": "application/json",
                 "User-Agent": "studio-weekly-builds/1"},
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def existing_issue(name, segment):
    params = {"limit": 100}
    while True:
        page = resend("/broadcasts?" + urlencode(params))
        for broadcast in page["data"]:
            if broadcast["name"] == name and broadcast["segment_id"] == segment:
                return broadcast
        if not page["has_more"]:
            return None
        params["after"] = page["data"][-1]["id"]


def send(payload, segment, sender):
    if not segment or not sender:
        raise ValueError("Set RESEND_SEGMENT_ID and RESEND_FROM before sending")
    # The workflow serializes runs. Resend keeps the named draft if a run stops
    # between creation and sending, including when an API response is lost.
    broadcast = existing_issue(payload["name"], segment)
    if broadcast is None:
        broadcast = resend("/broadcasts", {**payload, "segment_id": segment, "from": sender})
    elif broadcast["status"] != "draft":
        status = broadcast["status"]
        if status in {"sent", "sending", "scheduled", "queued"}:
            print(f"Issue already {status}.")
            return
        raise RuntimeError(f"Existing broadcast is {status}. Review it in Resend.")
    broadcast_id = broadcast["id"]
    resend(f"/broadcasts/{broadcast_id}/send", {})
    print(f'Resend accepted issue {payload["name"]} ({broadcast_id}).')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed", type=Path, default=Path("site/feed.json"))
    parser.add_argument("--week-start", type=date.fromisoformat, help="Monday of the issue (YYYY-MM-DD)")
    parser.add_argument("--design", choices=["classic", *DESIGNS], default="directory")
    parser.add_argument("--send", action="store_true", help="Send through Resend. Default prints an HTML preview.")
    args = parser.parse_args()
    today = datetime.now(timezone.utc).date()
    last_monday = today - timedelta(days=today.weekday() + 7)
    monday = args.week_start or last_monday
    if monday.weekday() != 0 or monday > last_monday:
        parser.error("choose the Monday of a completed week")
    feed = json.loads(args.feed.read_text())
    payload = issue(feed["items"], monday, args.design, feed.get("icon"))
    if not payload:
        print(f"No builds published in the week of {monday}.")
    elif args.send:
        send(payload, os.environ["RESEND_SEGMENT_ID"], os.environ["RESEND_FROM"])
    else:
        print(payload["html"])
