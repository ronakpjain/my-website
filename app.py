import hashlib
from pathlib import Path

from flask import Flask, Response, render_template, url_for

app = Flask(__name__)

SITE_URL = "https://ronakpjain.com"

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
)


def asset_version():
    parts = []
    for name in VERSIONED_ASSETS:
        stat = (Path(app.static_folder) / name).stat()
        parts.append(f"{name}:{stat.st_size}:{stat.st_mtime_ns}")
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def css_version():
    stat = (Path(app.static_folder) / "styles/index.css").stat()
    return hashlib.sha1(f"{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()[:10]


@app.context_processor
def inject_asset_version():
    return {"asset_version": asset_version(), "css_version": css_version()}


@app.route("/")
def home():
    return render_template("index.html", title="Home", alt_home="terminal")


@app.route("/terminal/")
def terminal():
    return render_template("terminal.html", title="Terminal", alt_home="home")


@app.route("/projects/")
def projects():
    return render_template("projects.html", title="Projects", alt_home="home")


@app.route("/roco/")
def roco():
    return render_template("roco.html", title="Roco SoC", alt_home="home")


@app.route("/roco/explorer/")
def roco_explorer():
    root = Path(app.root_path)
    explorer = (root.parent / "roco/soc/model/roco.html").read_text()
    theme = (root / "templates/roco.css").read_text()
    before, end, after = explorer.rpartition("</style>")
    return before + theme + end + after


@app.route("/resume/")
def resume():
    return render_template("resume.html", title="Resume", alt_home="home")


@app.route("/blog/")
def blog():
    return render_template("blog/index.html", title="Blog", alt_home="home")


@app.route("/sitemap.xml")
def sitemap():
    paths = sorted(
        url_for(rule.endpoint)
        for rule in app.url_map.iter_rules()
        if rule.endpoint != "static"
        and rule.endpoint != "sitemap"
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
