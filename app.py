import hashlib
from pathlib import Path

from flask import Flask, render_template

app = Flask(__name__)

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


if __name__ == "__main__":
    app.run(debug=True)
