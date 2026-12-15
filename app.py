import hashlib
import html
import json
import os
from functools import lru_cache
from pathlib import Path

from flask import Flask, Response, render_template, request, url_for

app = Flask(__name__)

SITE_URL = "https://ronakpjain.com"
SITE_NAME = "Ronak Jain"
SOCIAL_URLS = (
    "https://github.com/ronakpjain",
    "https://instagram.com/ronakjain628",
    "https://x.com/ronakjain628",
    "https://linkedin.com/in/ronakpjain",
)
PERSON_DESCRIPTION = (
    "Ronak Jain is an electrical engineering student at Purdue University, "
    "a former SWE intern at Tesla, and the builder of the Roco RISC-V SoC, "
    "FIL, and Ronfire."
)
NON_PAGE_ENDPOINTS = {"static", "sitemap", "robots_txt", "llm_txt"}

VERSIONED_ASSETS = (
    "wasm/zsh.js",
    "wasm/zsh.wasm",
    "terminal/zshrc.txt",
    "terminal/portfolio.json",
    "wasm/vim.js",
    "wasm/vim.wasm",
    "terminal/vimrc.txt",
    "terminal/vim/ansi.vim",
    "terminal/vim/colors/catppuccin_mocha.vim",
    "terminal/vim/colors/lists/default.vim",
    "js/zsh-worker.js",
)


@lru_cache(maxsize=64)
def _file_digest(path, size, mtime_ns, ctime_ns):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha1").hexdigest()


def _content_digest(path):
    stat = Path(path).stat()
    return _file_digest(str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def asset_version():
    parts = [
        f"{name}:{_content_digest(Path(app.static_folder) / name)}"
        for name in VERSIONED_ASSETS
    ]
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def css_version():
    return _content_digest(Path(app.static_folder) / "styles/index.css")[:10]


def build_structured_data(page_type, title, description):
    person_id = f"{SITE_URL}/#person"
    website_id = f"{SITE_URL}/#website"
    canonical_url = SITE_URL + request.path
    og_image = f"{SITE_URL}{url_for('static', filename='images/og-card.png')}"
    page_node = {
        "@type": page_type,
        "@id": f"{canonical_url}#webpage",
        "url": canonical_url,
        "name": title,
        "description": description,
        "isPartOf": {"@id": website_id},
        "about": {"@id": person_id},
        "inLanguage": "en-US",
        "primaryImageOfPage": {"@type": "ImageObject", "url": og_image},
    }
    if page_type == "ProfilePage":
        page_node["mainEntity"] = {"@id": person_id}
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": website_id,
                "url": f"{SITE_URL}/",
                "name": SITE_NAME,
                "description": "Personal site of Ronak Jain, electrical engineering student at Purdue University.",
                "inLanguage": "en-US",
                "author": {"@id": person_id},
            },
            {
                "@type": "Person",
                "@id": person_id,
                "name": SITE_NAME,
                "url": f"{SITE_URL}/",
                "image": f"{SITE_URL}{url_for('static', filename='images/me.webp')}",
                "description": PERSON_DESCRIPTION,
                "affiliation": {
                    "@type": "CollegeOrUniversity",
                    "name": "Purdue University",
                },
                "sameAs": list(SOCIAL_URLS),
                "knowsAbout": [
                    "RISC-V",
                    "FPGA design",
                    "Embedded systems",
                    "C++",
                    "Web servers",
                ],
            },
            page_node,
        ],
    }


@app.context_processor
def inject_site_context():
    return {
        "css_version": css_version(),
        "site_url": SITE_URL,
        "canonical_url": SITE_URL + request.path,
        "og_image": f"{SITE_URL}{url_for('static', filename='images/og-card.png')}",
        "structured_data": build_structured_data,
    }


@app.route("/")
def home():
    return render_template(
        "index.html",
        title="Ronak Jain | Electrical Engineering at Purdue",
        description=PERSON_DESCRIPTION,
        page_type="ProfilePage",
        alt_home="terminal",
    )


@app.route("/terminal/")
def terminal():
    return render_template(
        "terminal.html",
        title="Terminal | Ronak Jain",
        description=(
            "Run an interactive Zsh and Vim terminal in your browser, compiled "
            "to WebAssembly, with a portfolio shell for Ronak Jain."
        ),
        page_type="WebPage",
        alt_home="home",
        asset_version=asset_version(),
    )


@app.route("/projects/")
def projects():
    return render_template(
        "projects.html",
        title="Projects | Ronak Jain",
        description=(
            "Projects by Ronak Jain: the Roco dual-core RISC-V SoC, FIL STM32 "
            "emulator, Purdue Electric Racing firmware, and Ronfire C++20 web server."
        ),
        page_type="CollectionPage",
        alt_home="home",
    )


@app.route("/roco/")
def roco():
    return render_template(
        "roco.html",
        title="Roco RISC-V SoC | Ronak Jain",
        description=(
            "Roco is a dual-core RISC-V computer with its own C compiler and "
            "operating system, built for a Lattice ECP5 FPGA."
        ),
        page_type="WebPage",
        alt_home="home",
    )


def roco_explorer_html():
    override = os.environ.get("ROCO_EXPLORER_HTML")
    if override:
        return Path(override)
    return Path(app.root_path).parent / "roco/soc/model/roco.html"


@app.route("/roco/explorer/")
def roco_explorer():
    root = Path(app.root_path)
    explorer = roco_explorer_html().read_text()
    theme = (root / "templates/roco.css").read_text()
    title = "Roco SoC Explorer | Ronak Jain"
    description = (
        "Explore the Roco dual-core RISC-V SoC in your browser: inspect the "
        "system, schematic, and pipeline, then run the Roco OS in a live terminal."
    )
    canonical_url = f"{SITE_URL}/roco/explorer/"
    og_image = f"{SITE_URL}/static/images/og-card.png"
    image_alt = "Ronak Jain — Electrical Engineering at Purdue"
    structured_json = json.dumps(
        build_structured_data("WebPage", title, description), ensure_ascii=True
    ).replace("</", "<\\/")
    meta_lines = [
        f"  <title>{html.escape(title)}</title>",
        f'  <meta name="description" content="{html.escape(description, quote=True)}" />',
        '  <meta name="author" content="Ronak Jain" />',
        '  <meta name="robots" content="index, follow, max-image-preview:large" />',
        '  <meta name="theme-color" content="#1e1e2e" />',
        f'  <link rel="canonical" href="{canonical_url}" />',
        '  <link rel="icon" type="image/svg+xml" href="/static/images/favicon.svg" />',
        '  <meta property="og:type" content="website" />',
        '  <meta property="og:site_name" content="Ronak Jain" />',
        '  <meta property="og:locale" content="en_US" />',
        f'  <meta property="og:title" content="{html.escape(title, quote=True)}" />',
        f'  <meta property="og:description" content="{html.escape(description, quote=True)}" />',
        f'  <meta property="og:url" content="{canonical_url}" />',
        f'  <meta property="og:image" content="{og_image}" />',
        '  <meta property="og:image:type" content="image/png" />',
        '  <meta property="og:image:width" content="1200" />',
        '  <meta property="og:image:height" content="630" />',
        f'  <meta property="og:image:alt" content="{image_alt}" />',
        '  <meta name="twitter:card" content="summary_large_image" />',
        '  <meta name="twitter:site" content="@ronakjain628" />',
        '  <meta name="twitter:creator" content="@ronakjain628" />',
        f'  <meta name="twitter:title" content="{html.escape(title, quote=True)}" />',
        f'  <meta name="twitter:description" content="{html.escape(description, quote=True)}" />',
        f'  <meta name="twitter:image" content="{og_image}" />',
        f'  <meta name="twitter:image:alt" content="{image_alt}" />',
        f'  <script type="application/ld+json">{structured_json}</script>',
    ]
    explorer = explorer.replace(
        "  <title>Roco · SoC explorer</title>", "\n".join(meta_lines), 1
    )
    before, end, after = explorer.rpartition("</style>")
    return before + theme + end + after


@app.route("/resume/")
def resume():
    return render_template(
        "resume.html",
        title="Resume | Ronak Jain",
        description=(
            "View or download the resume of Ronak Jain, an electrical engineering "
            "student at Purdue University and former software engineering intern at Tesla."
        ),
        page_type="ProfilePage",
        alt_home="home",
    )


@app.route("/blog/")
def blog():
    return render_template(
        "blog/index.html",
        title="Blog | Ronak Jain",
        description=(
            "Notes and writing by Ronak Jain about hardware, embedded systems, "
            "software, and other projects."
        ),
        page_type="Blog",
        alt_home="home",
    )


@app.route("/robots.txt")
def robots_txt():
    body = (
        "# Search engines, AI crawlers, and other agents are welcome.\n"
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )
    return Response(body, mimetype="text/plain")


@app.route("/llm.txt")
def llm_txt():
    return Response(render_template("llm.txt"), mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    paths = sorted(
        url_for(rule.endpoint)
        for rule in app.url_map.iter_rules()
        if rule.endpoint not in NON_PAGE_ENDPOINTS
        and "GET" in rule.methods
        and not rule.arguments
    )
    entries = "\n".join(
        f"  <url><loc>{SITE_URL}{path}</loc></url>" for path in paths
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}\n"
        "</urlset>\n"
    )
    return Response(xml, mimetype="application/xml")


if __name__ == "__main__":
    app.run(debug=True)
