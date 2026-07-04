# -*- coding: utf-8 -*-
"""
Генератор на статичното двуезично копие на сайта на Община Благоевград.

Вход:  data/  (JSON, свален от официалния сайт)
Изход: docs/  (готов за GitHub Pages статичен сайт)

Използва само стандартната библиотека на Python 3.9+.
Стартиране:  python build.py
"""
import json
import os
import re
import shutil
import sys
import hashlib
import html as htmllib
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))
from translations import NAV, translate_nav, UI  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "docs")
ORIGIN = "https://blagoevgrad.bg"

# ---------------------------------------------------------------- помощни


def safe_name(slug, maxlen=90):
    if len(slug) <= maxlen:
        return slug
    h = hashlib.md5(slug.encode("utf-8")).hexdigest()[:8]
    return slug[:maxlen] + "-" + h


def jload(*parts):
    fn = os.path.join(DATA, *parts)
    if not os.path.exists(fn):
        return None
    with open(fn, encoding="utf-8") as f:
        return json.load(f)


def esc(s):
    return htmllib.escape(str(s or ""), quote=True)


def bg_date(iso, with_time=False):
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%d.%m.%Y" + (" %H:%M" if with_time else ""))
    except ValueError:
        return iso[:10]


_REL_LINK = re.compile(r'(href|src)=(["\'])/(?!/)([^"\']*)\2', re.I)
_ATTR = re.compile(r'(href|src)=(["\'])(.*?)\2', re.I | re.S)
_HOSTLIKE = re.compile(r'^[a-z0-9][a-z0-9.-]*\.(bg|com|org|net|eu|info)(/|$)', re.I)

# Оригиналното съдържание съдържа дефектни адреси (локални file:/// пътища,
# липсващи протоколи, news:// и др.) — тук ги поправяме или неутрализираме.


def _clean_url(u):
    """Връща поправен адрес или None, ако адресът е непоправим."""
    v = u.strip().replace("%0d", "").replace("%0D", "").replace("%0a", "").replace("%0A", "")
    v = v.strip()
    if not v or "<" in v or ">" in v:
        return None
    if v.startswith(("file:", "mhtml:", "outbind:")):
        return None
    v = re.sub(r"^news://", "https://", v)
    v = re.sub(r"^(https?):/(?!/)", r"\1://", v)  # https:/host -> https://host
    if v.startswith("www."):
        v = "https://" + v
    elif _HOSTLIKE.match(v):
        v = "https://" + v
    if v.startswith("/") and not v.startswith("//"):
        v = ORIGIN + v
    elif not re.match(r"^(https?:)?//", v):
        # гола относителна връзка (напр. ./scat123/x.html) — мъртва и в оригинала
        return None
    v = v.replace("http://blagoevgrad.bg", "https://blagoevgrad.bg")
    v = v.replace("http://www.blagoevgrad.bg", "https://blagoevgrad.bg")
    return v


def fix_html(content, prefix):
    """Поправя и абсолютизира връзките в съдържанието; отваря външните
    в нов раздел."""
    if not content:
        return ""
    # остатъци от CKEditor, които объркват обработката и браузърите
    content = content.replace("data-cke-saved-href", "data-cke-x")
    content = content.replace("data-cke-saved-src", "data-cke-y")
    bad = []

    def attr_sub(m):
        attr, q, val = m.group(1), m.group(2), m.group(3)
        if val.startswith(("mailto:", "tel:", "#", "data:")):
            return m.group(0)
        fixed = _clean_url(val)
        if fixed is None:
            bad.append(val)
            return f'{attr}={q}#{q} data-dead-link={q}1{q}'
        return f'{attr}={q}{htmllib.escape(fixed, quote=True)}{q}'

    out = _ATTR.sub(attr_sub, content)
    # анкери с непоправим адрес -> само текстът им
    out = re.sub(r'<a[^>]*data-dead-link="1"[^>]*>(.*?)</a>', r"\1", out, flags=re.S)
    # изображения с непоправим адрес -> премахват се
    out = re.sub(r'<img[^>]*data-dead-link="1"[^>]*/?>', "", out)
    # външни връзки в нов таб
    out = re.sub(r'<a (?![^>]*target=)([^>]*href=["\']https?://[^"\']*["\'][^>]*)>',
                 r'<a target="_blank" rel="noopener" \1>', out)
    return out


# ---------------------------------------------------------------- данни

MENU = jload("menu.json") or []
HOME = jload("home.json") or {}
REDIRECTS = jload("redirects.json") or {}
NEWS = (jload("special", "news_list.json") or {}).get("items") or []
EVENTS = (jload("special", "events_list.json") or {}).get("items") or []
USEFUL = jload("useful_links.json") or []

FLAT = []


def _walk(items, parents):
    for it in items:
        it["_parents"] = parents
        FLAT.append(it)
        _walk(it.get("children") or [], parents + [it])


_walk(MENU, [])
BY_SLUG = {it["slug"]: it for it in FLAT}

# Специални маршрути от оригинала -> наши страници
SPECIAL_ROUTES = {
    "/contacts-registry": "contacts-registry.html",
    "/contacts": "contacts.html",
    "/news": "news.html",
    "/events": "events.html",
    "/history": "history.html",
    "/photo-gallery": "gallery.html",
    "/sitemap": "sitemap.html",
    "/accessibility": "accessibility.html",
    "/structure/mayor": "mayor.html",
    "/structure/zamestnik-kmetove": "deputy-mayors.html",
    "/structure/sekretar": "secretary.html",
    "/town-halls": "town-halls.html",
    "/population": "population.html",
    "/municipality-mayors": "municipality-mayors.html",
    "/correspondence": "correspondence.html",
    "/frequently-asked-questions": "faq.html",
    "/disasters-and-accidents": "disasters.html",
}


def nav_href(it, prefix):
    """Определя адреса за елемент от менюто."""
    url = (it.get("url") or "").strip()
    slug = it["slug"]
    if url.startswith("http"):
        return url, True  # външен
    target = REDIRECTS.get(slug, "")
    if url.startswith("/header-menu/"):
        return f"{prefix}p/{safe_name(url.split('/')[-1])}.html", False
    for route, page in SPECIAL_ROUTES.items():
        if url == route or target == route:
            return prefix + page, False
    if url == "/business-catalog" or target == "/business-catalog":
        return ORIGIN + "/business-catalog", True
    if target.startswith("/news"):
        return prefix + "news.html", False
    if target.startswith("/events"):
        return prefix + "events.html", False
    return f"{prefix}p/{safe_name(slug)}.html", False


# ---------------------------------------------------------------- шаблон


def render_nav(lang, prefix):
    t = (lambda n: n) if lang == "bg" else translate_nav
    parts = []
    for top in MENU:
        sub = []
        for ch in top.get("children") or []:
            href, ext = nav_href(ch, prefix)
            extat = ' target="_blank" rel="noopener"' if ext else ""
            caret = " ▸" if ch.get("children") else ""
            sub.append(f'<li><a href="{esc(href)}"{extat}>{esc(t(ch["name"]))}{caret}</a></li>')
        top_href, _ = nav_href(top, prefix)
        parts.append(f'''<li class="nav-item">
  <button class="nav-top" aria-expanded="false" aria-haspopup="true">{esc(t(top["name"]))}<span class="caret" aria-hidden="true"></span></button>
  <ul class="dropdown">
    <li class="dd-overview"><a href="{esc(top_href)}">{esc(t(top["name"]))} — {"всички" if lang == "bg" else "overview"}</a></li>
    {''.join(sub)}
  </ul>
</li>''')
    return "\n".join(parts)


def page(lang, prefix, title, body, description="", active="", extra_head="",
         path="index.html", alt_path=None):
    """path: път на страницата спрямо корена (без en/);
    alt_path: път на еквивалента на другия език, ако е различен."""
    ui = UI[lang]
    other = "en" if lang == "bg" else "bg"
    nav = render_nav(lang, prefix)
    year = datetime.now().year
    counterpart = alt_path or path
    lang_href = (prefix + "en/" + counterpart) if lang == "bg" else (prefix + counterpart)
    desc = esc(description or ("Официална информация на Община Благоевград" if lang == "bg"
                               else "Official information of Blagoevgrad Municipality"))
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{desc}">
<link rel="icon" href="{prefix}assets/img/favicon.ico">
<link rel="stylesheet" href="{prefix}assets/css/style.css">
{extra_head}
</head>
<body>
<a class="skip-link" href="#main">{esc(ui['skip_link'])}</a>
<header class="site-header">
  <div class="topbar">
    <div class="container topbar-in">
      <div class="topbar-links">
        <a href="https://signalin.blagoevgrad.bg/" target="_blank" rel="noopener">{esc(ui['report_signal'])}</a>
        <a href="https://imeon.blagoevgrad.bg" target="_blank" rel="noopener">{esc(ui['e_services'])}</a>
        <a href="https://kazva.bg/adminobsluzhvaneblg" target="_blank" rel="noopener">{esc(ui['rate_service'])}</a>
      </div>
      <div class="topbar-right">
        <a class="lang-switch" href="{esc(lang_href)}" lang="{other}" hreflang="{other}">{esc(ui['lang_switch'])}</a>
      </div>
    </div>
  </div>
  <div class="container header-main">
    <a class="brand" href="{prefix}index.html">
      <img src="{prefix}assets/img/logo.png" alt="{'Лого на Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality logo'}" width="172" height="69">
    </a>
    <form class="search-form" action="{prefix}search.html" method="get" role="search">
      <label class="sr-only" for="q">{esc(ui['search'])}</label>
      <input type="search" id="q" name="q" placeholder="{esc(ui['search_ph'])}" autocomplete="off">
      <button type="submit" aria-label="{esc(ui['search'])}">&#128269;</button>
    </form>
    <button class="nav-toggle" aria-expanded="false" aria-controls="mainnav">☰ <span>{esc(ui['menu'])}</span></button>
  </div>
  <nav class="mainnav" id="mainnav" aria-label="{'Основна навигация' if lang == 'bg' else 'Main navigation'}">
    <div class="container">
      <ul class="nav-list">
        <li class="nav-item"><a class="nav-top nav-home" href="{prefix}index.html">{esc(ui['home'])}</a></li>
        {nav}
      </ul>
    </div>
  </nav>
</header>
<main id="main" class="{'page-' + active if active else ''}">
{body}
</main>
<footer class="site-footer">
  <div class="container footer-grid">
    <div class="f-col">
      <img src="{prefix}assets/img/logo.png" alt="" width="140" height="56" loading="lazy">
      <address>
        <strong>{'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}</strong><br>
        {'Благоевград 2700' if lang == 'bg' else '2700 Blagoevgrad, Bulgaria'}<br>
        {'пл. „Георги Измирлиев“ №1' if lang == 'bg' else '1 Georgi Izmirliev Square'}
      </address>
      <p><strong>{esc(ui['working_time'])}</strong><br>
      {esc(ui['citizens_center'])}:<br>{'Пон – Пет' if lang == 'bg' else 'Mon – Fri'}: 8:00 – 18:00<br>
      {esc(ui['administration'])}:<br>{'Пон – Пет' if lang == 'bg' else 'Mon – Fri'}: 8:30 – 17:30</p>
    </div>
    <div class="f-col">
      <h2>{esc(ui['phones'])}</h2>
      <p><a href="{prefix}contacts-registry.html">{'Телефонен указател' if lang == 'bg' else 'Phone directory'}</a></p>
      <p>{esc(ui['secretary'])}:<br><a href="tel:+35973884459">073 88 44 59</a>, <a href="tel:+35973867828">073 86 78 28</a></p>
      <p>{esc(ui['records_office'])}:<br><a href="tel:+35973867701">073 867 701</a>, <a href="tel:+35973867704">073 867 704</a>, <a href="tel:+35973867715">073 867 715</a></p>
      <p>{esc(ui['email'])}: <a href="mailto:delo@blagoevgrad.bg">delo@blagoevgrad.bg</a></p>
      <h2>{esc(ui['emergency'])}</h2>
      <p class="small">{esc(ui['emergency_text'])}</p>
      <p><a href="tel:+35973884406">073 88 44 06</a>, <a href="tel:+35973867769">073 86 77 69</a>, <a href="tel:+35973885620">073 88 56 20</a></p>
    </div>
    <div class="f-col">
      <h2>{'Бързи връзки' if lang == 'bg' else 'Quick links'}</h2>
      <ul class="f-links">
        <li><a href="{prefix}index.html">{esc(ui['home'])}</a></li>
        <li><a href="{prefix}news.html">{esc(ui['news'])}</a></li>
        <li><a href="{prefix}events.html">{esc(ui['events'])}</a></li>
        <li><a href="{prefix}gallery.html">{esc(ui['gallery'])}</a></li>
        <li><a href="{prefix}history.html">{esc(ui['history'])}</a></li>
        <li><a href="{prefix}contacts.html">{esc(ui['contacts'])}</a></li>
        <li><a href="{prefix}sitemap.html">{esc(ui['sitemap'])}</a></li>
        <li><a href="{prefix}accessibility.html">{esc(ui['accessibility'])}</a></li>
      </ul>
      <div class="f-social">
        <a href="https://www.facebook.com/profile.php?id=61556853256238" target="_blank" rel="noopener" aria-label="Facebook">Facebook</a>
        <a href="https://youtube.com/@blgmun_official" target="_blank" rel="noopener" aria-label="YouTube">YouTube</a>
        <a href="https://invite.viber.com/?g2=AQBcaqMPrQHwi1ALRytW3mid01xN7ruvkW%2BaRhkkgjrMu%2BUDw9NAk6UAZc6XmmuU&amp;lang=en" target="_blank" rel="noopener" aria-label="Viber">Viber</a>
      </div>
    </div>
    <div class="f-col">
      <h2>{esc(ui['useful_links'])}</h2>
      <ul class="f-links f-links-scroll">
        {''.join(f'<li><a href="{esc(u["url"])}" target="_blank" rel="noopener">{esc(u["name"])}</a></li>' for u in USEFUL)}
      </ul>
    </div>
  </div>
  <div class="footer-bottom">
    <div class="container">
      <p>© {year} {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'} · {esc(ui['footer_note'])} <a href="https://blagoevgrad.bg" target="_blank" rel="noopener">blagoevgrad.bg</a></p>
    </div>
  </div>
</footer>
<script src="{prefix}assets/js/main.js" defer></script>
</body>
</html>"""


def breadcrumb(items, lang, prefix):
    ui = UI[lang]
    t = (lambda n: n) if lang == "bg" else translate_nav
    li = [f'<li><a href="{prefix}index.html">{esc(ui["breadcrumb_home"])}</a></li>']
    for name, href in items[:-1]:
        li.append(f'<li><a href="{esc(href)}">{esc(t(name))}</a></li>')
    if items:
        li.append(f'<li aria-current="page">{esc(t(items[-1][0]))}</li>')
    return f'<nav class="breadcrumb" aria-label="breadcrumb"><ol>{"".join(li)}</ol></nav>'


def page_head(title, crumbs, lang, prefix):
    return f'''<div class="page-head">
  <div class="container">
    <h1>{esc(title)}</h1>
    {breadcrumb(crumbs, lang, prefix)}
  </div>
</div>'''


# ---------------------------------------------------------------- страници


def write(path, content):
    fn = os.path.join(OUT, path)
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    with open(fn, "w", encoding="utf-8") as f:
        f.write(content)


SEARCH_INDEX = []


def add_index(lang, title, url, section=""):
    SEARCH_INDEX.append({"t": title, "u": url, "s": section, "l": lang})


def content_block(sc, lang, prefix, open_first=False):
    """Едно съдържание (обява/документ/текст) като разгъващ се блок."""
    ui = UI[lang]
    body = fix_html(sc.get("content"), prefix)
    date = bg_date(sc.get("created_at"))
    imgs = "".join(
        f'<img src="{ORIGIN}{esc(u if isinstance(u, str) else u.get("url", ""))}" alt="" loading="lazy" class="content-img">'
        for u in (sc.get("images") or [])[:10]
    )
    files = ""
    if sc.get("files"):
        rows = "".join(
            f'<li><a href="{ORIGIN}{esc(f if isinstance(f, str) else f.get("url", ""))}" target="_blank" rel="noopener">'
            f'{esc((f.get("name") if isinstance(f, dict) else f.split("/")[-1]) or "файл")}</a></li>'
            for f in sc["files"]
        )
        files = f'<h3 class="files-h">{esc(ui["documents"])}</h3><ul class="files-list">{rows}</ul>'
    op = " open" if open_first else ""
    return f'''<details class="content-item"{op} id="c{sc.get("id", "")}">
  <summary><span class="ci-title">{esc(sc.get("title", ""))}</span><span class="ci-date">{esc(date)}</span></summary>
  <div class="ci-body">{body}{imgs}{files}</div>
</details>'''


def category_page(it, lang, _prefix_unused=None):
    """Страница за елемент от менюто (в подпапка p/ -> собствен префикс)."""
    prefix = "../" if lang == "bg" else "../../"
    ui = UI[lang]
    t = (lambda n: n) if lang == "bg" else translate_nav
    slug = it["slug"]
    name = t(it["name"])
    d = jload("categories", f"{safe_name(slug)}.json")
    redir = jload("special", f"{safe_name('redir-' + slug)}.json")
    crumbs = [(p["name"], nav_href(p, prefix)[0]) for p in it["_parents"]] + [(it["name"], "")]
    parts = []

    orig_link = f'<p class="orig-link"><a href="{ORIGIN}/category/{it["id"]}/{esc(slug)}" target="_blank" rel="noopener">{esc(ui["original_page"])} ↗</a></p>'

    # подстраници
    children = it.get("children") or []
    if children:
        cards = []
        for ch in children:
            href, ext = nav_href(ch, prefix)
            extat = ' target="_blank" rel="noopener"' if ext else ""
            mark = " ↗" if ext else ""
            cards.append(f'<a class="subcard" href="{esc(href)}"{extat}>{esc(t(ch["name"]))}{mark}</a>')
        parts.append(f'<h2 class="section-h">{esc(ui["subpages"])}</h2><div class="subgrid">{"".join(cards)}</div>')

    contents = (d or {}).get("data", {}).get("static_contents") or []
    single = (redir or {}).get("item")
    if single:
        parts.append(f'<article class="static-article">{fix_html(single.get("content"), prefix)}</article>')
    if contents:
        if lang == "en" and ui["content_bg_only"]:
            parts.append(f'<p class="notice">{esc(ui["content_bg_only"])}</p>')
        n = len(contents)
        filt = ""
        if n > 8:
            filt = (f'<div class="filter-wrap"><label class="sr-only" for="flt">{esc(ui["search"])}</label>'
                    f'<input id="flt" type="search" class="list-filter" '
                    f'placeholder="{"Филтрирай по заглавие…" if lang == "bg" else "Filter by title…"}" data-target="clist"></div>')
        blocks = "".join(content_block(sc, lang, prefix, open_first=(i == 0 and n == 1)) for i, sc in enumerate(contents))
        parts.append(f'{filt}<div id="clist">{blocks}</div>')
        parts.append(f'<p class="doc-note">{esc(ui["official_docs_note"])}</p>')
    if not parts:
        parts.append(f'<p class="notice">{esc(ui["no_content"])}</p>')
    parts.append(orig_link)

    body = page_head(name, crumbs, lang, prefix) + f'<div class="container content-wrap">{"".join(parts)}</div>'
    out_path = (f"en/p/{safe_name(slug)}.html" if lang == "en" else f"p/{safe_name(slug)}.html")
    write(out_path, page(lang, prefix, f"{name} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, active="category", path=f"p/{safe_name(slug)}.html"))
    url_rel = f"p/{safe_name(slug)}.html" if lang == "bg" else f"en/p/{safe_name(slug)}.html"
    section = t(it["_parents"][0]["name"]) if it["_parents"] else name
    add_index(lang, name, url_rel, section)
    if lang == "bg":
        for sc in contents:
            add_index("bg", sc.get("title", ""), f"p/{safe_name(slug)}.html#c{sc.get('id', '')}", it["name"])


# ---------------------------------------------------------------- начало


def home_page(lang, prefix):
    ui = UI[lang]
    t = (lambda n: n) if lang == "bg" else translate_nav
    news = NEWS[:6] if NEWS else (HOME.get("introNews", {}).get("articles") or [])[:6]
    events = EVENTS[:4] if EVENTS else (HOME.get("introEvents", {}).get("events") or [])[:4]
    anns = (HOME.get("announcementsData", {}).get("static_contents") or [])[:6]
    accents = HOME.get("accents") or []

    def news_card(a):
        img = ""
        for im in a.get("images") or []:
            u = im.get("url") if isinstance(im, dict) else im
            if u:
                img = f'<img src="{ORIGIN}{esc(u)}" alt="" loading="lazy">'
                break
        date = bg_date(a.get("publish_date") or a.get("created_at"))
        return f'''<a class="news-card" href="{prefix}n/{esc(safe_name(a.get("slug", "")))}.html">
  <div class="nc-img">{img}</div>
  <div class="nc-body"><time>{esc(date)}</time><h3>{esc(a.get("title", ""))}</h3></div>
</a>'''

    def event_row(e):
        d1 = bg_date(e.get("date_from"))
        return f'''<li class="event-row">
  <span class="ev-date">{esc(d1)}</span>
  <span class="ev-title">{esc(e.get("title", ""))}</span>
</li>'''

    acc_cards = []
    for a in accents[:9]:
        title = a.get("title") or ""
        aslug = a.get("slug") or ""
        img = ""
        for im in a.get("images") or []:
            u = im.get("url") if isinstance(im, dict) else im
            if u:
                img = f'<img src="{ORIGIN}{esc(u)}" alt="" loading="lazy">'
                break
        acc_cards.append(f'''<a class="accent-card" href="{ORIGIN}/static/{a.get("id", "")}" target="_blank" rel="noopener">
  {img}<span>{esc(title)}</span></a>''')

    ann_rows = "".join(
        f'<li><a href="{prefix}p/obiavi-i-suobshteniia.html#c{a.get("id", "")}">{esc(a.get("title", ""))}</a>'
        f'<time>{esc(bg_date(a.get("created_at")))}</time></li>'
        for a in anns
    )

    quick = [
        ("https://imeon.blagoevgrad.bg", ui["e_services"], True),
        ("https://signalin.blagoevgrad.bg/", ui["report_signal"], True),
        (prefix + "p/uslugi-po-danuci-i-taksi.html", "Данъци и такси" if lang == "bg" else "Taxes and Fees", False),
        (prefix + "p/administrativni-uslugi.html", "Административни услуги" if lang == "bg" else "Administrative Services", False),
        (prefix + "contacts-registry.html", "Телефонен указател" if lang == "bg" else "Phone Directory", False),
        (prefix + "p/biudjet.html", "Бюджет" if lang == "bg" else "Budget", False),
    ]
    quick_html = "".join(
        f'<a class="quick-card" href="{esc(h)}"{" target=_blank rel=noopener" if ext else ""}><span>{esc(n)}</span></a>'
        for h, n, ext in quick
    )

    hero_title = "Община Благоевград" if lang == "bg" else "Blagoevgrad Municipality"
    hero_sub = ("Официална информация, услуги и новини" if lang == "bg"
                else "Official information, services and news")

    body = f'''
<section class="hero" style="background-image:linear-gradient(to right, rgba(6,22,58,.75), rgba(6,22,58,.25)), url('{prefix}assets/img/hero.jpg')">
  <div class="container">
    <h1>{esc(hero_title)}</h1>
    <p>{esc(hero_sub)}</p>
    <form class="hero-search" action="{prefix}search.html" method="get" role="search">
      <label class="sr-only" for="hq">{esc(ui['search'])}</label>
      <input type="search" id="hq" name="q" placeholder="{esc(ui['search_ph'])}">
      <button type="submit">{esc(ui['search'])}</button>
    </form>
  </div>
</section>
<section class="container section">
  <div class="quick-grid">{quick_html}</div>
</section>
<section class="container section">
  <div class="two-col">
    <div>
      <header class="section-head"><h2>{esc(ui['news'])}</h2><a href="{prefix}news.html">{esc(ui['all_news'])} →</a></header>
      <div class="news-grid">{''.join(news_card(a) for a in news)}</div>
    </div>
    <aside>
      <header class="section-head"><h2>{esc(ui['events'])}</h2><a href="{prefix}events.html">{esc(ui['all_events'])} →</a></header>
      <ul class="events-list">{''.join(event_row(e) for e in events)}</ul>
      <header class="section-head mt"><h2>{esc(ui['announcements'])}</h2><a href="{prefix}p/obiavi-i-suobshteniia.html">→</a></header>
      <ul class="ann-list">{ann_rows}</ul>
    </aside>
  </div>
</section>
<section class="container section">
  <header class="section-head"><h2>{'Акценти' if lang == 'bg' else 'Highlights'}</h2></header>
  <div class="accent-grid">{''.join(acc_cards)}</div>
</section>'''
    fname = "index.html" if lang == "bg" else "en/index.html"
    write(fname, page(lang, prefix, hero_title, body,
                      description=hero_sub, active="home"))
    add_index(lang, hero_title, fname, "")


# ---------------------------------------------------------------- новини/събития


def news_pages():
    for lang, prefix in (("bg", ""), ("en", "../")):
        ui = UI[lang]
        pf = prefix if lang == "en" else ""
        # списък
        cards = []
        for a in NEWS:
            img = ""
            for im in a.get("images") or []:
                u = im.get("url") if isinstance(im, dict) else im
                if u:
                    img = f'<img src="{ORIGIN}{esc(u)}" alt="" loading="lazy">'
                    break
            date = bg_date(a.get("publish_date") or a.get("created_at"))
            link = f'{pf}n/{esc(safe_name(a.get("slug", "")))}.html' if lang == "bg" else f'../n/{esc(safe_name(a.get("slug", "")))}.html'
            cards.append(f'''<a class="news-card" href="{link}">
  <div class="nc-img">{img}</div>
  <div class="nc-body"><time>{esc(date)}</time><h3>{esc(a.get("title", ""))}</h3></div>
</a>''')
        note = f'<p class="notice">{esc(ui["content_bg_only"])}</p>' if lang == "en" and ui["content_bg_only"] else ""
        more = (f'<p class="doc-note"><a href="{ORIGIN}/news" target="_blank" rel="noopener">'
                f'{"Още новини в официалния сайт" if lang == "bg" else "More news on the official website"} ↗</a></p>')
        body = (page_head(ui["news"], [(ui["news"], "")], lang, prefix)
                + f'<div class="container content-wrap">{note}<div class="news-grid news-grid-full">{"".join(cards)}</div>{more}</div>')
        write(("news.html" if lang == "bg" else "en/news.html"),
              page(lang, prefix, f"{ui['news']} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, active="news", path="news.html"))
        add_index(lang, ui["news"], "news.html" if lang == "bg" else "en/news.html")

    # детайлни страници (само BG — оригиналните текстове са на български)
    for a in NEWS:
        slug = a.get("slug") or str(a.get("id"))
        title = a.get("title", "")
        date = bg_date(a.get("publish_date") or a.get("created_at"))
        imgs = "".join(
            f'<img src="{ORIGIN}{esc(im.get("url") if isinstance(im, dict) else im)}" alt="" loading="lazy" class="content-img">'
            for im in (a.get("images") or [])[:6]
        )
        content = fix_html(a.get("content"), "../")
        body = (page_head(title, [("Новини", "../news.html"), (title, "")], "bg", "../")
                + f'''<div class="container content-wrap"><article class="static-article">
<p class="pub-date">Публикувано на {esc(date)}</p>{content}{imgs}
<p class="orig-link"><a href="{ORIGIN}/news/{esc(slug)}" target="_blank" rel="noopener">Виж в официалния сайт ↗</a></p>
</article></div>''')
        write(f"n/{safe_name(slug)}.html", page("bg", "../", f"{title} — Община Благоевград", body, description=title, active="news", path=f"n/{safe_name(slug)}.html", alt_path="news.html"))
        add_index("bg", title, f"n/{safe_name(slug)}.html", "Новини")


def events_page():
    for lang, prefix in (("bg", ""), ("en", "../")):
        ui = UI[lang]
        rows = []
        for e in EVENTS:
            d1, d2 = bg_date(e.get("date_from")), bg_date(e.get("date_to"))
            period = d1 + (f" – {d2}" if d2 and d2 != d1 else "")
            content = fix_html(e.get("content"), prefix)
            rows.append(f'''<details class="content-item">
  <summary><span class="ci-title">{esc(e.get("title", ""))}</span><span class="ci-date">{esc(period)}</span></summary>
  <div class="ci-body">{content}</div>
</details>''')
        note = f'<p class="notice">{esc(ui["content_bg_only"])}</p>' if lang == "en" and ui["content_bg_only"] else ""
        body = (page_head(ui["events"], [(ui["events"], "")], lang, prefix)
                + f'<div class="container content-wrap">{note}{"".join(rows)}</div>')
        write(("events.html" if lang == "bg" else "en/events.html"),
              page(lang, prefix, f"{ui['events']} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, active="events", path="events.html"))
        add_index(lang, ui["events"], "events.html" if lang == "bg" else "en/events.html")


# ---------------------------------------------------------------- специални


def special_simple(json_name, out_name, title_bg, title_en, lang, prefix, en_html=None):
    """Страница от специален JSON: търси item/content полета."""
    ui = UI[lang]
    d = jload("special", f"{json_name}.json") or {}
    title = title_bg if lang == "bg" else title_en
    content = ""
    item = d.get("item") or d.get("data") or {}
    if isinstance(item, dict) and item.get("content"):
        content = item["content"]
    elif d.get("content"):
        content = d["content"]
    else:  # търси първото поле със списък от съдържания
        for v in d.values():
            if isinstance(v, dict) and v.get("static_contents"):
                content = "".join(f'<h2>{esc(s.get("title", ""))}</h2>' + (s.get("content") or "")
                                  for s in v["static_contents"])
                break
    if lang == "en" and en_html:
        content = en_html
    note = ""
    if lang == "en" and not en_html and ui["content_bg_only"]:
        note = f'<p class="notice">{esc(ui["content_bg_only"])}</p>'
    body = (page_head(title, [(title, "")], lang, prefix)
            + f'<div class="container content-wrap">{note}<article class="static-article">{fix_html(content, prefix)}</article></div>')
    out = out_name if lang == "bg" else f"en/{out_name}"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, path=out_name))
    add_index(lang, title, out)


def structure_person_page(json_name, out_name, title_bg, title_en, lang, prefix):
    ui = UI[lang]
    d = jload("special", f"{json_name}.json") or {}
    title = title_bg if lang == "bg" else title_en
    persons = None
    for key in ("position", "positions", "data", "item", "persons"):
        v = d.get(key)
        if isinstance(v, list) and v and isinstance(v[0], dict):
            persons = v
            break
        if isinstance(v, dict) and v.get("content"):
            persons = [v]
            break
    if persons is None:
        persons = [v for v in d.values() if isinstance(v, dict) and v.get("content")]
    blocks = []
    for p in persons or []:
        img = ""
        for im in p.get("images") or []:
            u = im.get("url") if isinstance(im, dict) else im
            if u:
                img = f'<img src="{ORIGIN}{esc(u)}" alt="{esc(p.get("name", ""))}" class="person-img" loading="lazy">'
                break
        blocks.append(f'''<section class="person">
  {img}
  <div><h2>{esc(p.get("name", ""))}</h2>{fix_html(p.get("content"), prefix)}</div>
</section>''')
    note = f'<p class="notice">{esc(ui["content_bg_only"])}</p>' if lang == "en" and ui["content_bg_only"] else ""
    body = (page_head(title, [("Администрация" if lang == "bg" else "Administration", ""), (title, "")], lang, prefix)
            + f'<div class="container content-wrap">{note}{"".join(blocks)}</div>')
    out = out_name if lang == "bg" else f"en/{out_name}"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, path=out_name))
    add_index(lang, title, out)


def contacts_registry_page(lang, prefix):
    """Телефонен указател: йерархия от звена с контакти."""
    ui = UI[lang]
    d = jload("special", "contacts-registry.json") or {}
    title = "Телефонен указател" if lang == "bg" else "Phone Directory"
    bgl = lang == "bg"

    def person_row(c):
        fn = (c.get("first_name_bg") if bgl else c.get("first_name_en")) or c.get("first_name_bg") or ""
        ln = (c.get("last_name_bg") if bgl else c.get("last_name_en")) or c.get("last_name_bg") or ""
        room = (c.get("room_bg") if bgl else c.get("room_en")) or c.get("room_bg") or ""
        ph = c.get("phone_number") or ""
        em = c.get("email") or ""
        ph_html = f'<a href="tel:{esc(ph)}">{esc(ph)}</a>' if ph else ""
        em_html = f'<a href="mailto:{esc(em)}">{esc(em)}</a>' if em else ""
        return (f'<tr><td>{esc((fn + " " + ln).strip())}</td>'
                f'<td>{esc(room)}</td><td>{ph_html}</td><td>{em_html}</td></tr>')

    def unit(u, level=2):
        rows = "".join(person_row(c) for c in u.get("contacts") or [])
        hdr = ("<th>Име</th><th>Стая</th><th>Телефон</th><th>Имейл</th>" if bgl
               else "<th>Name</th><th>Room</th><th>Phone</th><th>E-mail</th>")
        table = (f'<div class="table-wrap"><table class="data-table"><thead><tr>{hdr}</tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>') if rows else ""
        kids = "".join(unit(ch, min(level + 1, 4)) for ch in u.get("children") or [])
        return (f'<section class="registry-unit"><h{level}>{esc(u.get("name", ""))}</h{level}>'
                f'{table}{kids}</section>')

    units = "".join(unit(u) for u in d.get("registry") or [])
    filt = (f'<div class="filter-wrap"><label class="sr-only" for="flt">{esc(ui["search"])}</label>'
            f'<input id="flt" type="search" class="registry-filter" '
            f'placeholder="{"Търси по име, звено или телефон…" if bgl else "Search by name, unit or phone…"}"></div>')
    body = (page_head(title, [(title, "")], lang, prefix)
            + f'<div class="container content-wrap">{filt}<div id="registry">{units}</div></div>')
    out = "contacts-registry.html" if lang == "bg" else "en/contacts-registry.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if bgl else 'Blagoevgrad Municipality'}", body, path="contacts-registry.html"))
    add_index(lang, title, out)


def contacts_page(lang, prefix):
    ui = UI[lang]
    title = ui["contacts"]
    bgl = lang == "bg"
    body_inner = f'''
<div class="contact-grid">
  <section class="contact-card">
    <h2>{esc(ui['address_label'])}</h2>
    <address>{'Община Благоевград' if bgl else 'Blagoevgrad Municipality'}<br>
    {'пл. „Георги Измирлиев“ №1' if bgl else '1 Georgi Izmirliev Square'}<br>
    {'2700 Благоевград' if bgl else '2700 Blagoevgrad, Bulgaria'}</address>
    <p>{esc(ui['email'])}: <a href="mailto:delo@blagoevgrad.bg">delo@blagoevgrad.bg</a></p>
  </section>
  <section class="contact-card">
    <h2>{esc(ui['working_time'])}</h2>
    <p>{esc(ui['citizens_center'])}:<br><strong>{'Пон – Пет' if bgl else 'Mon – Fri'}: 8:00 – 18:00</strong></p>
    <p>{esc(ui['administration'])}:<br><strong>{'Пон – Пет' if bgl else 'Mon – Fri'}: 8:30 – 17:30</strong></p>
  </section>
  <section class="contact-card">
    <h2>{esc(ui['phones'])}</h2>
    <p>{esc(ui['secretary'])}: <a href="tel:+35973884459">073 88 44 59</a>, <a href="tel:+35973867828">073 86 78 28</a></p>
    <p>{esc(ui['records_office'])}: <a href="tel:+35973867701">073 867 701</a>, <a href="tel:+35973867704">073 867 704</a>, <a href="tel:+35973867715">073 867 715</a></p>
    <p><a href="{prefix}contacts-registry.html">{'Пълен телефонен указател' if bgl else 'Full phone directory'} →</a></p>
  </section>
  <section class="contact-card">
    <h2>{esc(ui['emergency'])}</h2>
    <p class="small">{esc(ui['emergency_text'])}</p>
    <p><a href="tel:+35973884406">073 88 44 06</a>, <a href="tel:+35973867769">073 86 77 69</a>, <a href="tel:+35973885620">073 88 56 20</a></p>
  </section>
</div>
<div class="map-wrap">
  <iframe title="{'Карта — Община Благоевград' if bgl else 'Map — Blagoevgrad Municipality'}"
    src="https://www.openstreetmap.org/export/embed.html?bbox=23.0879%2C42.0135%2C23.1079%2C42.0235&amp;layer=mapnik&amp;marker=42.0185%2C23.0979"
    loading="lazy"></iframe>
  <p><a href="https://www.openstreetmap.org/?mlat=42.0185&amp;mlon=23.0979#map=17/42.0185/23.0979" target="_blank" rel="noopener">OpenStreetMap ↗</a></p>
</div>'''
    body = page_head(title, [(title, "")], lang, prefix) + f'<div class="container content-wrap">{body_inner}</div>'
    out = "contacts.html" if lang == "bg" else "en/contacts.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if bgl else 'Blagoevgrad Municipality'}", body, path="contacts.html"))
    add_index(lang, title, out)


def gallery_page(lang, prefix):
    ui = UI[lang]
    d = jload("special", "photo-gallery.json") or {}
    title = ui["gallery"]
    galleries = None
    for v in d.values():
        if isinstance(v, dict) and v.get("galleries"):
            galleries = v["galleries"]
            break
        if isinstance(v, list) and v and isinstance(v[0], dict) and "images" in v[0]:
            galleries = v
            break
    if galleries is None:
        galleries = HOME.get("introGalleries", {}).get("galleries") or []
    cards = []
    for g in galleries:
        img = ""
        for im in g.get("images") or []:
            u = im.get("url") if isinstance(im, dict) else im
            if u:
                img = f'<img src="{ORIGIN}{esc(u)}" alt="" loading="lazy">'
                break
        n_img = len(g.get("images") or [])
        cards.append(f'''<a class="news-card" href="{ORIGIN}/photo-gallery/{esc(g.get("slug", ""))}" target="_blank" rel="noopener">
  <div class="nc-img">{img}</div>
  <div class="nc-body"><h3>{esc(g.get("title", ""))}</h3><time>{n_img} {'снимки' if lang == 'bg' else 'photos'}</time></div>
</a>''')
    body = (page_head(title, [(title, "")], lang, prefix)
            + f'<div class="container content-wrap"><div class="news-grid news-grid-full">{"".join(cards)}</div>'
            + f'<p class="doc-note">{"Галериите се отварят в официалния сайт." if lang == "bg" else "Galleries open on the official website."}</p></div>')
    out = "gallery.html" if lang == "bg" else "en/gallery.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, path="gallery.html"))
    add_index(lang, title, out)


def sitemap_page(lang, prefix):
    ui = UI[lang]
    t = (lambda n: n) if lang == "bg" else translate_nav

    def tree(items):
        li = []
        for it in items:
            href, ext = nav_href(it, prefix)
            extat = ' target="_blank" rel="noopener"' if ext else ""
            sub = tree(it.get("children") or [])
            li.append(f'<li><a href="{esc(href)}"{extat}>{esc(t(it["name"]))}</a>{sub}</li>')
        return f'<ul>{"".join(li)}</ul>' if li else ""

    title = ui["sitemap"]
    body = (page_head(title, [(title, "")], lang, prefix)
            + f'<div class="container content-wrap sitemap-tree">{tree(MENU)}</div>')
    out = "sitemap.html" if lang == "bg" else "en/sitemap.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, path="sitemap.html"))


def search_page(lang, prefix):
    ui = UI[lang]
    title = ui["search"]
    body = f'''{page_head(title, [(title, "")], lang, prefix)}
<div class="container content-wrap">
  <form class="search-form search-form-page" action="" method="get" role="search">
    <label class="sr-only" for="sq">{esc(ui['search'])}</label>
    <input type="search" id="sq" name="q" placeholder="{esc(ui['search_ph'])}" autofocus>
    <button type="submit">{esc(ui['search'])}</button>
  </form>
  <div id="search-results" data-lang="{lang}" data-prefix="{prefix}"
       data-noresults="{esc(ui['no_results'])}" data-results="{esc(ui['results'])}"></div>
</div>'''
    out = "search.html" if lang == "bg" else "en/search.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body,
                    path="search.html",
                    extra_head=f'<script src="{prefix}assets/js/search.js" defer></script>'))


def faq_page(lang, prefix):
    ui = UI[lang]
    d = jload("special", "frequently-asked-questions.json") or {}
    title = "Често задавани въпроси" if lang == "bg" else "Frequently Asked Questions"
    blocks = []
    for q in d.get("faq") or []:
        blocks.append(f"""<details class="content-item">
  <summary><span class="ci-title">{esc(q.get('question', ''))}</span></summary>
  <div class="ci-body">{fix_html(q.get('answer'), prefix)}</div>
</details>""")
    note = f'<p class="notice">{esc(ui["content_bg_only"])}</p>' if lang == "en" and ui["content_bg_only"] else ""
    body = (page_head(title, [(title, "")], lang, prefix)
            + f'<div class="container content-wrap">{note}{"".join(blocks)}</div>')
    out = "faq.html" if lang == "bg" else "en/faq.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, path="faq.html"))
    add_index(lang, title, out)


def disasters_page(lang, prefix):
    ui = UI[lang]
    d = jload("special", "disasters-and-accidents.json") or {}
    title = "Бедствия и аварии" if lang == "bg" else "Disasters and Emergencies"
    rows = []
    for doc in d.get("disastersAndAccidents") or []:
        href = doc.get("pdf") or ""
        if href.startswith("/"):
            href = ORIGIN + href
        rows.append(f'<li><a href="{esc(href)}" target="_blank" rel="noopener">{esc(doc.get("header", ""))}</a>'
                    f' <span class="ci-date">{esc(doc.get("date", ""))}</span></li>')
    note = f'<p class="notice">{esc(ui["content_bg_only"])}</p>' if lang == "en" and ui["content_bg_only"] else ""
    body = (page_head(title, [(title, "")], lang, prefix)
            + f'<div class="container content-wrap">{note}'
            + f'<ul class="files-list files-list-lg">{"".join(rows)}</ul>'
            + f'<p class="doc-note">{esc(ui["official_docs_note"])}</p></div>')
    out = "disasters.html" if lang == "bg" else "en/disasters.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, path="disasters.html"))
    add_index(lang, title, out)


def accessibility_page(lang, prefix):
    ui = UI[lang]
    title = ui["accessibility"]
    if lang == "bg":
        content = """<h2>Достъпност на това копие</h2>
<p>Този сайт е статично двуезично копие на официалния сайт на Община Благоевград.
Изграден е при спазване на добрите практики за достъпност (WCAG 2.1, ниво AA):</p>
<ul>
<li>семантична HTML структура със заглавия, ориентири и списъци;</li>
<li>клавиатурно достъпна навигация с видим фокус;</li>
<li>връзка „Прескочи към съдържанието“ на всяка страница;</li>
<li>достатъчен цветови контраст на текста;</li>
<li>алтернативен текст за логото и декоративни изображения, маркирани като такива;</li>
<li>адаптивен дизайн за мобилни устройства и режим за печат.</li>
</ul>
<p>Официалната декларация за достъпност на Община Благоевград е публикувана на
<a href="https://blagoevgrad.bg/accessibility" target="_blank" rel="noopener">официалния сайт</a>.</p>"""
    else:
        content = """<h2>Accessibility of this copy</h2>
<p>This website is a static bilingual copy of the official website of Blagoevgrad Municipality.
It follows accessibility best practices (WCAG 2.1, level AA):</p>
<ul>
<li>semantic HTML structure with headings, landmarks and lists;</li>
<li>keyboard-accessible navigation with a visible focus indicator;</li>
<li>a "Skip to content" link on every page;</li>
<li>sufficient text colour contrast;</li>
<li>alternative text for the logo; decorative images are marked as such;</li>
<li>responsive design for mobile devices and a print stylesheet.</li>
</ul>
<p>The official accessibility statement of Blagoevgrad Municipality is published on the
<a href="https://blagoevgrad.bg/accessibility" target="_blank" rel="noopener">official website</a>.</p>"""
    body = (page_head(title, [(title, "")], lang, prefix)
            + f'<div class="container content-wrap"><article class="static-article">{content}</article></div>')
    out = "accessibility.html" if lang == "bg" else "en/accessibility.html"
    write(out, page(lang, prefix, f"{title} — {'Община Благоевград' if lang == 'bg' else 'Blagoevgrad Municipality'}", body, path="accessibility.html"))
    add_index(lang, title, out)


def error_page():
    for lang, prefix in (("bg", "/"), ):
        body = f'''<div class="container content-wrap center">
  <h1>404</h1>
  <p>Страницата не е намерена. / Page not found.</p>
  <p><a href="index.html">Начало</a> · <a href="en/index.html">Home</a></p>
</div>'''
        write("404.html", page("bg", "", "404 — Община Благоевград", body))


# ---------------------------------------------------------------- assets


def copy_assets():
    src = os.path.join(ROOT, "assets")
    dst = os.path.join(OUT, "assets")
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def main():
    os.makedirs(OUT, exist_ok=True)
    copy_assets()

    for lang, prefix in (("bg", ""), ("en", "../")):
        home_page(lang, prefix)
        contacts_page(lang, prefix)
        contacts_registry_page(lang, prefix)
        gallery_page(lang, prefix)
        sitemap_page(lang, prefix)
        search_page(lang, prefix)
        accessibility_page(lang, prefix)
        special_simple("redir-istoriia", "history.html", "История", "History", lang, prefix,
                       en_html=EN_OVERRIDES.get("history") if lang == "en" else None)
        special_simple("redir-naselenie", "population.html", "Население", "Population", lang, prefix,
                       en_html=EN_OVERRIDES.get("population") if lang == "en" else None)
        special_simple("redir-kmetove-na-obshtinata", "municipality-mayors.html",
                       "Кметове на общината", "Mayors of the Municipality", lang, prefix)
        special_simple("redir-adres-za-korespondenciia", "correspondence.html",
                       "Адрес за кореспонденция", "Correspondence Address", lang, prefix,
                       en_html=EN_OVERRIDES.get("correspondence") if lang == "en" else None)
        special_simple("redir-kmetstva", "town-halls.html", "Кметства", "Mayoralties", lang, prefix)
        faq_page(lang, prefix)
        disasters_page(lang, prefix)
        structure_person_page("structure-mayor", "mayor.html", "Кмет", "Mayor", lang, prefix)
        structure_person_page("redir-zamestnik-kmetove", "deputy-mayors.html",
                              "Заместник-кметове", "Deputy Mayors", lang, prefix)
        structure_person_page("redir-sekretar", "secretary.html", "Секретар", "Secretary", lang, prefix)
        for it in FLAT:
            url = (it.get("url") or "").strip()
            if url.startswith("http"):
                continue  # външни — няма страница
            category_page(it, lang, prefix)

    news_pages()
    events_page()
    error_page()

    # търсачен индекс
    with open(os.path.join(OUT, "search-index.json"), "w", encoding="utf-8") as f:
        json.dump(SEARCH_INDEX, f, ensure_ascii=False)

    # sitemap.xml + robots.txt (коректни, за разлика от оригинала)
    base = "https://ИМЕ.github.io/ИМЕ-НА-ХРАНИЛИЩЕТО"
    for i, a in enumerate(sys.argv):
        if a == "--base" and i + 1 < len(sys.argv):
            base = sys.argv[i + 1].rstrip("/")
    pages = sorted({e["u"] for e in SEARCH_INDEX if "#" not in e["u"]})
    urls = "\n".join(f"  <url><loc>{base}/{p}</loc></url>" for p in pages)
    write("sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n'
          f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n')
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")
    write(".nojekyll", "")

    try:
        print(f"OK: {len(SEARCH_INDEX)} записа в търсачния индекс")
        print(f"Изход: {OUT}")
    except UnicodeEncodeError:  # конзоли с cp1252
        print(f"OK: {len(SEARCH_INDEX)} index entries -> {OUT}")


EN_OVERRIDES = jload("en_overrides.json") or {}

if __name__ == "__main__":
    main()
