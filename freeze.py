from flask_frozen import Freezer

from app import app
from terminal.build import build_wasm

freezer = Freezer(app)


if __name__ == "__main__":
    build_wasm()
    freezer.freeze()
