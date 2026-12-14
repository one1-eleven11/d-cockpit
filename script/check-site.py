#!/usr/bin/env python3
"""Fail the build when the published site would load a third-party resource.

Allowed external addresses are real links (href on <a>, including mailto)
and the GoatCounter count endpoint attribute. License text in fonts/OFL.txt
and the two attribution comments inside the vendored count.js are reported
and are not requests the pages make.
"""

from __future__ import annotations

import hashlib
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ENDPOINT = "https://d-cockpit.goatcounter.com/count"
COUNT_SHA256 = "792b7abd26c1fb6ae62906833e09a301251e2641816e69e4f95aba518f3fe3f0"
URL_RE = re.compile(r"https?://[^\s\"'<>)]+")
SCRIPT = (
    '<script data-goatcounter="https://d-cockpit.goatcounter.com/count" '
    'async src="js/count.js"></script>'
)

errors: list[str] = []


def fail(message: str) -> None:
    errors.append(message)


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.allowed: set[str] = set()
        self.stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.stack.append(tag)
        self._attrs(tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._attrs(tag, attrs)

    def _attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value for key, value in attrs}
        for key, value in values.items():
            if not value:
                continue
            urls = URL_RE.findall(value)
            mailto = value.startswith("mailto:")
            if tag == "a" and key == "href" and (mailto or urls):
                if mailto:
                    self.allowed.add(value)
                self.allowed.update(urls)
                continue
            if key == "data-goatcounter" and value == ENDPOINT:
                self.allowed.add(value)
                continue
            if urls or value.startswith("//") or mailto:
                fail(f"<{tag} {key}> points off-site: {value}")

    def handle_endtag(self, tag: str) -> None:
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()


def file_urls(text: str) -> list[str]:
    return URL_RE.findall(text)


def check_html(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if SCRIPT not in text:
        fail(f"{path.name}: missing self-hosted GoatCounter snippet")
    if "Datenschutz (folgt)" in text:
        fail(f"{path.name}: placeholder footer is still present")
    if 'href="datenschutz.html"' not in text:
        fail(f"{path.name}: footer does not link to datenschutz.html")
    if "gc.zgo.at" in text or "fonts.googleapis" in text or "fonts.gstatic" in text:
        fail(f"{path.name}: external host in page source")
    parser = LinkParser()
    parser.feed(text)
    for url in file_urls(text):
        if url not in parser.allowed:
            fail(f"{path.name}: external URL is not a link: {url}")
    for ref in re.findall(r'(?:href|src)="([^"]+)"', text):
        if ref.startswith(("mailto:", "tel:", "http://", "https://", "#")):
            continue
        target = ref.split("#", 1)[0]
        if target in ("", "./", "/"):
            continue
        if not (path.parent / target).is_file():
            fail(f"{path.name}: missing local target {ref}")


def check_css(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if file_urls(text) or re.search(r"url\(\s*['\"]?(?:https?:)?//", text):
        fail(f"{path.name}: stylesheet references an external URL")
    for raw in re.findall(r"url\(\s*['\"]?([^)'\"]+)", text):
        target = (path.parent / raw).resolve()
        if not target.is_file():
            fail(f"{path.name}: missing file {raw}")


def check_js(path: Path) -> None:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != COUNT_SHA256:
        fail(f"{path.name}: sha256 {digest} does not match the vendored gc.zgo.at copy")
    code_urls: list[str] = []
    comment_urls: list[str] = []
    for line in data.decode("utf-8").splitlines():
        found = file_urls(line)
        if line.lstrip().startswith("//"):
            comment_urls.extend(found)
        else:
            code_urls.extend(found)
    if code_urls:
        fail(f"{path.name}: external URL in script code: {code_urls}")
    return comment_urls


def check_svg(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    namespaces = []
    for url in file_urls(text):
        if url in ("http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"):
            namespaces.append(url)
            continue
        fail(f"{path.name}: svg references an external URL: {url}")
    return namespaces


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check-site.py _site", file=sys.stderr)
        return 2
    site = Path(sys.argv[1])
    cname = (site / "CNAME").read_bytes()
    if cname != b"d-cockpit.de":
        fail(f"CNAME must stay exactly d-cockpit.de with no extra newline, got {cname!r}")

    for forbidden in ("screenshots", "d-cockpit-startseite-v04.zip", "README.md", "_includes"):
        if (site / forbidden).exists():
            fail(f"published tree contains {forbidden}")

    required = [
        "index.html",
        "impressum.html",
        "datenschutz.html",
        "css/style.css",
        "js/count.js",
        "svg/logo.svg",
        "fonts/poppins-regular.woff2",
        "fonts/poppins-medium.woff2",
        "fonts/poppins-semibold.woff2",
        "fonts/OFL.txt",
        "CNAME",
    ]
    for rel in required:
        if not (site / rel).is_file():
            fail(f"missing {rel}")

    impressum = (site / "impressum.html").read_text(encoding="utf-8")
    if "tel:+494023868488" not in impressum or "+49 40 23868488" not in impressum:
        fail("impressum is missing the 1-11.eu phone number")
    if "mailto:cockpit@1-11.eu" not in impressum or "contact@1-11.eu" in impressum:
        fail("impressum email changed")

    privacy = (site / "datenschutz.html").read_text(encoding="utf-8")
    for secret in ("Prüfen:", "Noch nicht veröffentlicht", "keine Rechtsberatung", "Entwurf, Stand"):
        if secret in privacy:
            fail(f"datenschutz.html still contains an editorial note ({secret})")

    comment_urls: list[str] = []
    if (site / "js/count.js").is_file():
        comment_urls = check_js(site / "js/count.js")
    for page in ("index.html", "impressum.html", "datenschutz.html"):
        check_html(site / page)
    if (site / "css/style.css").is_file():
        check_css(site / "css/style.css")
    namespaces: list[str] = []
    if (site / "svg/logo.svg").is_file():
        namespaces = check_svg(site / "svg/logo.svg")

    license_urls: list[str] = []
    license_file = site / "fonts/OFL.txt"
    if license_file.is_file():
        license_urls = file_urls(license_file.read_text(encoding="utf-8"))

    if errors:
        print("site check failed:")
        for message in errors:
            print("-", message)
        return 1

    print("site check ok")
    print("cname: d-cockpit.de")
    print("goatcounter endpoint:", ENDPOINT)
    print("count.js sha256:", COUNT_SHA256)
    print("count.js comment urls (not loaded):")
    for url in comment_urls:
        print(" ", url)
    print("font license urls in fonts/OFL.txt (not loaded by the pages):")
    for url in license_urls:
        print(" ", url)
    print("svg namespace urls (not loaded):")
    for url in namespaces:
        print(" ", url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
