import os
from pathlib import Path
from subprocess import run

from flask_frozen import Freezer

from app import app
from terminal.build import build_wasm

freezer = Freezer(app)


if __name__ == "__main__":
    if not os.environ.get("ROCO_EXPLORER_HTML"):
        run(["make", "-C", Path(app.root_path).parent / "roco/soc/model", "standalone"], check=True)
    build_wasm()
    freezer.freeze()
