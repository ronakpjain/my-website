import json
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
from urllib.parse import urlparse

import app as app_module
from app import PERSON_DESCRIPTION, SITE_NAME, SITE_URL, SOCIAL_URLS, app

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
STATIC = ROOT / "static"
RESUME_PDF = "/Ronak_Jain_Resume.pdf"
SITEMAP_NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}

PAGES = {
    "/": {"type": "ProfilePage", "file": "index.html"},
    "/blog/": {"type": "Blog", "file": "blog/index.html"},
    "/projects/": {"type": "CollectionPage", "file": "projects/index.html"},
    "/resume/": {"type": "ProfilePage", "file": "resume/index.html"},
    "/roco/": {"type": "WebPage", "file": "roco/index.html"},
    "/roco/explorer/": {"type": "WebPage", "file": "roco/explorer/index.html"},
    "/terminal/": {"type": "WebPage", "file": "terminal/index.html"},
}
BASE_PAGES = [path for path in PAGES if path != "/roco/explorer/"]


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.html_attrs = {}
        self.metas = {}
        self.links = []
        self.refs = []
        self.scripts = []
        self._script = None
        self._title_parts = []
        self._in_title = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        if tag == "html":
            self.html_attrs = attrs
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            if "charset" in attrs:
                self.metas["charset"] = attrs["charset"]
            for key in ("name", "property"):
                if key in attrs:
                    self.metas[attrs[key]] = attrs.get("content", "")
        elif tag == "link":
            self.links.append(attrs)
        elif tag == "script":
            self._script = (attrs, [])
        for attr in ("href", "src"):
            if attr in attrs:
                self.refs.append((tag, attrs[attr]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == "script":
            script_attrs, _ = self._script
            self.scripts.append((script_attrs, ""))
            self._script = None

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._script is not None:
            script_attrs, parts = self._script
            self.scripts.append((script_attrs, "".join(parts)))
            self._script = None

    def handle_data(self, data):
        if self._in_title:
            self._title_parts.append(data)
        if self._script is not None:
            self._script[1].append(data)

    def close(self):
        super().close()
        self.title = "".join(self._title_parts).strip()


def parse_page(html):
    parser = PageParser()
    parser.feed(html)
    parser.close()
    return parser


def json_ld(page):
    blocks = [
        body
        for attrs, body in page.scripts
        if attrs.get("type") == "application/ld+json"
    ]
    return [json.loads(body) for body in blocks]


class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        cls.client = app.test_client()
        cls.responses = {path: cls.client.get(path) for path in PAGES}
        cls.text_responses = {
            name: cls.client.get(name)
            for name in ("/sitemap.xml", "/robots.txt", "/llm.txt")
        }
        cls.pages = {
            path: parse_page(response.get_data(as_text=True))
            for path, response in cls.responses.items()
        }

    def test_pages_render_with_seo_metadata(self):
        titles = set()
        for path in PAGES:
            with self.subTest(path=path):
                response = self.responses[path]
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "text/html")
                page = self.pages[path]
                self.assertEqual(page.html_attrs.get("lang"), "en")
                self.assertTrue(page.title)
                self.assertNotIn(page.title, titles)
                titles.add(page.title)
                description = page.metas.get("description")
                self.assertTrue(description)
                canonical = [
                    link["href"]
                    for link in page.links
                    if link.get("rel") == "canonical"
                ]
                self.assertEqual(canonical, [SITE_URL + path])
                self.assertEqual(page.metas.get("og:url"), SITE_URL + path)
                self.assertEqual(page.metas.get("og:title"), page.title)
                self.assertEqual(page.metas.get("og:description"), description)
                self.assertEqual(
                    page.metas.get("og:image"),
                    f"{SITE_URL}/static/images/og-card.png",
                )
                self.assertEqual(page.metas.get("og:image:width"), "1200")
                self.assertEqual(page.metas.get("og:image:height"), "630")
                self.assertEqual(page.metas.get("twitter:card"), "summary_large_image")
                self.assertEqual(page.metas.get("twitter:title"), page.title)
                self.assertEqual(page.metas.get("twitter:description"), description)
                self.assertEqual(
                    page.metas.get("robots"),
                    "index, follow, max-image-preview:large",
                )

    def test_structured_data_matches_page(self):
        for path, meta in PAGES.items():
            with self.subTest(path=path):
                page = self.pages[path]
                blocks = json_ld(page)
                self.assertEqual(len(blocks), 1)
                data = blocks[0]
                self.assertEqual(data["@context"], "https://schema.org")
                nodes = {node["@type"]: node for node in data["@graph"]}
                self.assertEqual(nodes["WebSite"]["@id"], f"{SITE_URL}/#website")
                self.assertEqual(nodes["WebSite"]["name"], SITE_NAME)
                person = nodes["Person"]
                self.assertEqual(person["@id"], f"{SITE_URL}/#person")
                self.assertEqual(person["name"], SITE_NAME)
                self.assertEqual(person["description"], PERSON_DESCRIPTION)
                self.assertEqual(person["sameAs"], list(SOCIAL_URLS))
                self.assertEqual(person["url"], f"{SITE_URL}/")
                self.assertIn(meta["type"], nodes)
                page_node = nodes[meta["type"]]
                self.assertEqual(page_node["url"], SITE_URL + path)
                self.assertEqual(page_node["@id"], f"{SITE_URL}{path}#webpage")
                self.assertEqual(page_node["name"], page.title)
                self.assertEqual(page_node["description"], page.metas["description"])
                if meta["type"] == "ProfilePage":
                    self.assertEqual(page_node["mainEntity"], {"@id": person["@id"]})

    def test_base_pages_are_complete(self):
        for path in BASE_PAGES:
            with self.subTest(path=path):
                html = self.responses[path].get_data(as_text=True)
                page = self.pages[path]
                self.assertNotIn("{{", html)
                self.assertNotIn("{%", html)
                self.assertEqual(page.tags.count("h1"), 1)
                self.assertEqual(page.metas.get("viewport"), "width=device-width, initial-scale=1.0")
                self.assertIn("header", page.tags)
                self.assertIn("footer", page.tags)
                self.assertIn('aria-label="Main"', html)
                self.assertIn("Ronak Jain 2026", html)

    def test_footer_credits_and_links(self):
        expected_links = (
            "https://github.com/ronakpjain/ronfire",
            "https://www.zsh.org/",
            "https://www.vim.org/",
            "https://emscripten.org/",
            "https://xtermjs.org/",
            "https://fontawesome.com",
            "https://sourcefoundry.org/hack/",
        )
        for path in BASE_PAGES:
            with self.subTest(path=path):
                hrefs = {link.get("href") for link in self.pages[path].links}
                hrefs.update(
                    href for tag, href in self.pages[path].refs if tag == "a"
                )
                for href in expected_links:
                    self.assertIn(href, hrefs)

    def test_internal_links_and_assets_resolve(self):
        for path in PAGES:
            with self.subTest(path=path):
                for tag, ref in self.pages[path].refs:
                    if ref.startswith(("http://", "https://", "//", "data:", "mailto:", "#")):
                        continue
                    target = urlparse(ref).path
                    if target == RESUME_PDF:
                        continue
                    if target.startswith("/static/"):
                        asset = BUILD / target.lstrip("/")
                        self.assertTrue(
                            asset.is_file(), f"{path}: missing {tag} asset {ref}"
                        )
                    else:
                        self.assertIn(
                            target, PAGES, f"{path}: unknown {tag} link {ref}"
                        )

    def test_sitemap_lists_every_page(self):
        response = self.text_responses["/sitemap.xml"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/xml")
        root = ET.fromstring(response.data)
        self.assertEqual(root.tag, f"{{{SITEMAP_NS['s']}}}urlset")
        locs = [node.text for node in root.findall("s:url/s:loc", SITEMAP_NS)]
        self.assertEqual(locs, [SITE_URL + path for path in sorted(PAGES)])

    def test_robots_and_llm_text(self):
        robots = self.text_responses["/robots.txt"]
        self.assertEqual(robots.status_code, 200)
        self.assertEqual(robots.mimetype, "text/plain")
        robots_text = robots.get_data(as_text=True)
        self.assertIn("User-agent: *\nAllow: /\n", robots_text)
        self.assertIn(f"Sitemap: {SITE_URL}/sitemap.xml\n", robots_text)

        llm = self.text_responses["/llm.txt"]
        self.assertEqual(llm.status_code, 200)
        self.assertEqual(llm.mimetype, "text/plain")
        llm_text = llm.get_data(as_text=True)
        self.assertTrue(llm_text.startswith("# Ronak Jain\n"))
        self.assertNotIn("{{", llm_text)
        self.assertNotIn("{%", llm_text)
        for path in PAGES:
            self.assertIn(f"({SITE_URL}{path})", llm_text)
        self.assertIn(f"{SITE_URL}{RESUME_PDF}", llm_text)
        for url in SOCIAL_URLS:
            self.assertIn(url, llm_text)
        listed = set(re.findall(r"https://ronakpjain\.com[^\s)]*", llm_text))
        self.assertEqual(listed, {SITE_URL + path for path in PAGES} | {SITE_URL + RESUME_PDF})

    def test_versioned_assets(self):
        home = self.responses["/"].get_data(as_text=True)
        self.assertRegex(home, r'/static/styles/index\.css\?v=[0-9a-f]{10}"')
        terminal = self.responses["/terminal/"].get_data(as_text=True)
        self.assertRegex(terminal, r'/static/wasm/zsh\.wasm\?v=[0-9a-f]{10}"')

    def test_versions_follow_content_not_mtimes(self):
        names = (*app_module.VERSIONED_ASSETS, "styles/index.css")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in names:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(f"original:{name}".encode())
            with mock.patch.object(app_module.app, "_static_folder", str(root)):
                app_module._file_digest.cache_clear()
                bundle = app_module.asset_version()
                css = app_module.css_version()
                self.assertRegex(bundle, r"^[0-9a-f]{10}$")
                self.assertRegex(css, r"^[0-9a-f]{10}$")
                self.assertGreater(app_module._file_digest.cache_info().maxsize, 0)

                before = app_module._file_digest.cache_info()
                self.assertEqual(app_module.asset_version(), bundle)
                self.assertEqual(app_module.css_version(), css)
                after = app_module._file_digest.cache_info()
                self.assertEqual(
                    after.hits - before.hits,
                    len(app_module.VERSIONED_ASSETS) + 1,
                )
                self.assertEqual(after.misses, before.misses)

                for name in names:
                    target = root / name
                    stat = target.stat()
                    os.utime(
                        target,
                        ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000),
                    )
                self.assertEqual(app_module.asset_version(), bundle)
                self.assertEqual(app_module.css_version(), css)

                worker = root / "js/zsh-worker.js"
                content = worker.read_bytes()
                worker.write_bytes(bytes([content[0] ^ 1]) + content[1:])
                self.assertEqual(worker.stat().st_size, len(content))
                self.assertNotEqual(app_module.asset_version(), bundle)
                self.assertEqual(app_module.css_version(), css)

                stylesheet = root / "styles/index.css"
                content = stylesheet.read_bytes()
                stylesheet.write_bytes(bytes([content[0] ^ 1]) + content[1:])
                self.assertEqual(stylesheet.stat().st_size, len(content))
                self.assertNotEqual(app_module.css_version(), css)
                app_module._file_digest.cache_clear()

    def test_terminal_bundle_version_only_computed_on_terminal_route(self):
        with mock.patch(
            "app.asset_version", wraps=app_module.asset_version
        ) as version:
            for path in PAGES:
                self.assertEqual(self.client.get(path).status_code, 200)
            self.assertEqual(version.call_count, 1)
        with mock.patch(
            "app.asset_version", wraps=app_module.asset_version
        ) as version:
            self.assertEqual(self.client.get("/").status_code, 200)
            version.assert_not_called()
            self.assertEqual(self.client.get("/terminal/").status_code, 200)
            version.assert_called_once()

    def test_frozen_build_matches_flask_routes(self):
        self.assertTrue(BUILD.is_dir(), "run python freeze.py before the site checks")
        for path, meta in PAGES.items():
            with self.subTest(path=path):
                frozen = BUILD / meta["file"]
                self.assertTrue(frozen.is_file(), f"missing frozen page {frozen}")
                self.assertEqual(
                    frozen.read_bytes(),
                    self.responses[path].data,
                    f"frozen page is stale: {frozen}",
                )
        for name, response in self.text_responses.items():
            with self.subTest(path=name):
                frozen = BUILD / name.lstrip("/")
                self.assertTrue(frozen.is_file(), f"missing frozen file {frozen}")
                self.assertEqual(
                    frozen.read_bytes(),
                    response.data,
                    f"frozen file is stale: {frozen}",
                )

    def test_frozen_build_page_set(self):
        built = {
            str(path.relative_to(BUILD))
            for path in BUILD.rglob("*.html")
        }
        self.assertEqual(built, {meta["file"] for meta in PAGES.values()})

    def test_frozen_static_files_match_source(self):
        self.assertTrue((BUILD / "static").is_dir())
        sources = {
            path.relative_to(STATIC)
            for path in STATIC.rglob("*")
            if path.is_file()
        }
        built = {
            path.relative_to(BUILD / "static")
            for path in (BUILD / "static").rglob("*")
            if path.is_file()
        }
        self.assertEqual(built, sources)
        for relative in sorted(sources):
            with self.subTest(asset=str(relative)):
                self.assertEqual(
                    (BUILD / "static" / relative).read_bytes(),
                    (STATIC / relative).read_bytes(),
                )

    def test_frozen_wasm_and_licenses_are_complete(self):
        wasm = BUILD / "static/wasm"
        for name in ("zsh.wasm", "vim.wasm"):
            with self.subTest(file=name):
                data = (wasm / name).read_bytes()
                self.assertTrue(data.startswith(b"\0asm"))
                self.assertGreater(len(data), 100_000)
        for name in ("zsh.js", "vim.js"):
            with self.subTest(file=name):
                self.assertGreater((wasm / name).stat().st_size, 10_000)
        for name in ("zsh-license.txt", "vim-license.txt"):
            with self.subTest(file=name):
                self.assertGreater(
                    (BUILD / "static/licenses" / name).stat().st_size, 100
                )

    def test_web_manifest_icons_exist(self):
        manifest_path = BUILD / "static/manifests/site.webmanifest"
        manifest = json.loads(manifest_path.read_text())
        self.assertEqual(manifest["name"], "Ronak Jain")
        self.assertEqual(manifest["theme_color"], "#1e1e2e")
        self.assertEqual(len(manifest["icons"]), 2)
        for icon in manifest["icons"]:
            with self.subTest(icon=icon["src"]):
                self.assertTrue(icon["src"].startswith("/static/"))
                self.assertTrue((BUILD / icon["src"].lstrip("/")).is_file())

    def test_frozen_roco_explorer_is_standalone(self):
        frozen = (BUILD / "roco/explorer/index.html").read_text()
        self.assertGreater(len(frozen), 1_000_000)
        self.assertIn("<title>Roco SoC Explorer | Ronak Jain</title>", frozen)
        self.assertNotIn("<title>Roco · SoC explorer</title>", frozen)
        theme = (ROOT / "templates/roco.css").read_text()
        self.assertIn(theme, frozen)
        for asset in (
            '"model.wasm":',
            '"rtl.wasm":',
            '"hello.bin":',
            '"duet.bin":',
            '"os.bin":',
            '"os.json":',
            '"topology.json":',
        ):
            self.assertIn(asset, frozen)
        self.assertIn("window.rocoBundle =", frozen)
        self.assertNotIn('src="app.js"', frozen)


if __name__ == "__main__":
    unittest.main()
