# -*- coding: utf-8 -*-
"""Проверка на вътрешните връзки в генерирания сайт (docs/)."""
import os
import re
import sys
from urllib.parse import urlparse, unquote

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs")
ROOT = os.path.abspath(ROOT)

HREF = re.compile(r'(?:href|src)="([^"]+)"')

broken = []
checked_pages = 0
internal_links = 0
external = set()

for dirpath, _, files in os.walk(ROOT):
    for f in files:
        if not f.endswith(".html"):
            continue
        checked_pages += 1
        full = os.path.join(dirpath, f)
        with open(full, encoding="utf-8") as fh:
            html = fh.read()
        for m in HREF.finditer(html):
            url = m.group(1)
            if url.startswith(("http://", "https://")):
                external.add(url.split("#")[0])
                continue
            if url.startswith(("mailto:", "tel:", "#", "data:", "javascript:")):
                continue
            path = unquote(urlparse(url).path)
            if not path:
                continue
            target = os.path.normpath(os.path.join(dirpath, path))
            internal_links += 1
            if not os.path.exists(target):
                broken.append((os.path.relpath(full, ROOT), url))

print(f"pages: {checked_pages}, internal links: {internal_links}, "
      f"unique external: {len(external)}, broken internal: {len(broken)}")
for page_, url in broken[:40]:
    print("BROKEN:", page_, "->", url)
if len(broken) > 40:
    print(f"... and {len(broken) - 40} more")

# запис на външните за извадкова проверка
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "external_links.txt"),
          "w", encoding="utf-8") as fh:
    fh.write("\n".join(sorted(external)))

sys.exit(1 if broken else 0)
