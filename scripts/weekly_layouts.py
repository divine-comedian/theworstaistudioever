"""Inline-styled email layouts for the weekly builds design review."""
from dataclasses import dataclass
from datetime import date
from html import escape
import re
from urllib.parse import urlsplit


MONO = "Consolas,'Courier New',monospace"
SANS = "Arial,Helvetica,sans-serif"
SERIF = "Georgia,'Times New Roman',serif"


DIRECTORY_TITLE = "Startups of the week"
SITE_SERIF = "'Times New Roman',Georgia,serif"
SITE_SANS = "-apple-system,'Helvetica Neue',Helvetica,Arial,sans-serif"
SITE_MONO = "ui-monospace,Menlo,monospace"


def web_url(value):
    if not isinstance(value, str):
        return ""
    parts = urlsplit(value)
    return escape(value, quote=True) if parts.scheme == "https" and parts.hostname else ""


@dataclass
class Story:
    title: str
    name: str
    summary: str
    url: str
    day: str
    logo: str
    hero: str
    background: str

    @classmethod
    def from_item(cls, item):
        studio = item.get("_studio") or {}
        assets = studio.get("assets") or {}
        day = date.fromisoformat(item["date_published"][:10])
        palette = studio.get("palette") or {}
        bg = palette.get("bg")
        if not isinstance(bg, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", bg):
            bg = "#ffffff"
        return cls(escape(item["title"]), escape(studio.get("app_name") or ""),
                   escape(item["summary"]), web_url(item["url"]), f"{day:%b} {day.day}",
                   web_url(assets.get("logo_url")), web_url(assets.get("hero_url", item.get("image"))), bg)


def table(rows, style="", attrs='width="100%"'):
    return (f'<table role="presentation" cellspacing="0" cellpadding="0" border="0" {attrs} '
            f'style="border-collapse:separate;border-spacing:0;{style}">{rows}</table>')


def image(url, width, alt="", fluid=False):
    if not url:
        return ""
    sizing = f"width:100%;max-width:{width}px" if fluid else f"width:{width}px;max-width:100%"
    return f'<img src="{url}" alt="{alt}" width="{width}" style="display:block;border:0;height:auto;{sizing}">'


def label(text, color):
    return (f'<span style="font: bold 11px/16px {MONO};letter-spacing:1px;'
            f'text-transform:uppercase;color:{color}">{text}</span>')


def title(story, color, font):
    return (f'<h2 style="margin:4px 0 7px;font:{font}"><a href="{story.url}" '
            f'style="color:{color};text-decoration:none">{story.title}</a></h2>')


def summary(story, color):
    return f'<p style="margin:0;color:{color};font:16px/1.5 {SANS}">{story.summary}</p>'


def brand(mark, color):
    icon = f'<td width="42">{image(mark, 32)}</td>' if mark else ""
    return table(f'<tr>{icon}<td>{label("The Worst AI Studio Ever", color)}</td></tr>', attrs="")


def edition(stories, period, mark):
    ink, paper, red = "#28231e", "#fffaf0", "#a53520"
    header = (brand(mark, ink) +
              f'<h1 style="margin:22px 0 12px;font:italic 48px/1 {SERIF};color:{ink}">The Weekly Edition</h1>'
              f'<div style="border-top:3px solid {ink};border-bottom:1px solid {ink};padding:7px 0">'
              f'{label(period, red)}</div>')
    rows = []
    for i, story in enumerate(stories):
        byline = label(" · ".join(filter(None, [story.name, story.day])), red)
        if i == 0:
            hero = image(story.hero, 560, fluid=True) if story.hero else image(story.logo, 64)
            row = (f'<tr><td style="padding:18px 0"><a href="{story.url}" aria-label="{story.title}">{hero}</a></td></tr>'
                   if hero else "")
            rows.append('<tr><td style="padding:17px 0 0">' + byline +
                        title(story, ink, f"bold 32px/1.08 {SERIF}") + '</td></tr>' + row +
                        '<tr><td style="padding:0 0 22px">' + summary(story, ink) + '</td></tr>')
        else:
            art = image(story.hero, 110, fluid=True) if story.hero else image(story.logo, 54)
            art_cell = f'<td width="24%" valign="top" style="padding-right:12px">{art}</td>' if art else ""
            article = table(f'<tr>{art_cell}<td valign="top">{byline}'
                            + title(story, ink, f"bold 23px/1.12 {SERIF}") + summary(story, ink) + '</td></tr>')
            rows.append(f'<tr><td style="padding:19px 0;border-top:1px solid #c1b7a5">{article}</td></tr>')
    return "#e3dccd", paper, ink, header + table("".join(rows))


def directory(stories, period, mark):
    paper, ink, border = "#f5f2ec", "#393731", "#a39c90"
    meta = f"font:12px/1.4 {SITE_MONO};letter-spacing:.05em;text-transform:uppercase"
    wordmark = table(f'<tr><td width="59">{image(mark, 50)}</td>'
                     f'<td style="{meta};font-weight:700;color:{ink}">theworstaistudioever</td></tr>', attrs="")
    number = len(stories)
    words = ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven")
    count = words[number] if number < len(words) else str(number)
    count += " startup" if number == 1 else " startups"
    header = (wordmark + f'<h1 style="margin:28px 0 20px;color:{ink};text-align:center;'
              f'font:italic 48px/1.05 {SITE_SERIF}">{DIRECTORY_TITLE}</h1>')
    header += table(f'<tr><td style="{meta};color:#605b52;padding-right:8px">{period}</td>'
                    f'<td align="right" style="{meta};color:{ink}">{count}</td></tr>',
                    f"border-top:1px solid {border};padding:12px 0 18px")
    cards = []
    for story in stories:
        # Keep pale portfolio colors. Give darker brands a light tint for email.
        rgb = bytes.fromhex(story.background[1:])
        bg = story.background if min(rgb) >= 210 else "#" + bytes((4 * 255 + c) // 5 for c in rgb).hex()
        identity = table(f'<tr><td width="56">{image(story.logo or mark, 42)}</td>'
                         f'<td style="{meta};font-weight:bold;color:{ink}">{story.name}</td>'
                         f'<td align="right" style="{meta};color:{ink}">{story.day}</td></tr>')
        card = (f'<tr><td style="padding:18px 20px 0">{identity}</td></tr>'
                '<tr><td align="center" style="padding:16px 20px 28px">'
                + title(story, ink, f"italic 34px/1.05 {SITE_SERIF}")
                + f'<p style="margin:12px 0 18px;color:{ink};font:17px/1.45 {SITE_SANS}">{story.summary}</p>'
                + f'<a href="{story.url}" aria-label="Visit {story.title}" style="display:inline-block;'
                  f'padding:10px 21px;border:1px solid {ink};border-radius:999px;color:{ink};'
                  f'font:13px/18px {SITE_MONO};letter-spacing:.1em;text-decoration:none">VISIT →</a></td></tr>')
        framed = table(card, f"border:1px solid {border};border-radius:6px;background:{bg}",
                       attrs=f'width="100%" bgcolor="{bg}"')
        cards.append(f'<tr><td style="padding-bottom:18px">{framed}</td></tr>')
    return paper, paper, ink, header + table("".join(cards))


def gallery(stories, period, mark):
    night, cream, orange = "#222029", "#fff6e4", "#ffae78"
    header = brand(mark, cream)
    header += (f'<h1 style="margin:24px 0 8px;font:bold 48px/1 {SANS};letter-spacing:-2px;color:{orange}">'
               'Screening room</h1>' + label(period, cream))
    rows = []
    for story in stories:
        if story.hero:
            still = image(story.hero, 560, fluid=True)
            art_style = 'background:#332f39'
        else:
            still = image(story.logo or mark, 86)
            art_style = 'background:#d3c5de;padding:24px'
        details = (label(" · ".join(filter(None, [story.day, story.name])), "#ffccac")
                   + title(story, cream, f"italic 29px/1.15 {SERIF}") + summary(story, "#ece4e7"))
        row = (f'<tr><td align="center" style="{art_style}"><a href="{story.url}" aria-label="{story.title}">{still}</a></td></tr>'
               f'<tr><td style="padding:16px 18px 20px;background:#332f39;border-bottom:3px solid #d89166">{details}</td></tr>')
        rows.append(f'<tr><td style="padding-top:22px">{table(row)}</td></tr>')
    return "#17161b", night, cream, header + table("".join(rows))


DESIGNS = {"edition": edition, "directory": directory, "gallery": gallery}


def render(design, items, period, studio_icon):
    stories = [Story.from_item(item) for item in items]
    outer, background, ink, content = DESIGNS[design](stories, period, web_url(studio_icon))
    body_font = SITE_SANS if design == "directory" else SANS
    footer = (f'<p style="margin:22px 0 0;padding-top:14px;border-top:1px solid {ink};'
              f'color:{ink};font:13px/1.5 {body_font}">You signed up for the studio’s weekly builds.<br>'
              f'<a style="color:{ink}" href="{{{{{{RESEND_UNSUBSCRIBE_URL}}}}}}">Unsubscribe</a></p>')
    body = table(f'<tr><td style="padding:24px 5%;background:{background}">{content}{footer}</td></tr>',
                 f"width:100%;max-width:624px;text-align:left;background:{background}",
                 attrs='width="100%" align="center"')
    # Outlook desktop's Word renderer ignores max-width.
    fixed = '<!--[if mso]><table role="presentation" width="624" align="center"><tr><td><![endif]-->'
    end = '<!--[if mso]></td></tr></table><![endif]-->'
    return table(f'<tr><td align="center" style="padding:16px 6px">{fixed}{body}{end}</td></tr>',
                 f"background:{outer}", attrs=f'width="100%" bgcolor="{outer}"')
