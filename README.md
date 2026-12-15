[ronakpjain.com](https://ronakpjain.com)

^ served with ronfire

Built with xterm.js and font-awesome icons

Run `python freeze.py` with Emscripten 7.0.5 on PATH (and `make` when building
the Roco explorer locally). `/sitemap.xml` is generated from the Flask routes
during the freeze.
By default, the `/roco/` explorer builds from a sibling `../roco` checkout:
`freeze.py` runs `make -C ../roco/soc/model standalone` and `app.py` reads
`../roco/soc/model/roco.html`. That target needs Verilator 5.054 and riscv64-elf
binutils in addition to Emscripten. To use a prebuilt explorer without checking
out or building `roco`, set `ROCO_EXPLORER_HTML` to a local `roco.html` path:

```sh
export ROCO_EXPLORER_HTML=/path/to/roco.html
python freeze.py
```

When `ROCO_EXPLORER_HTML` is set, `freeze.py` skips the Roco make and `app.py`
serves that file. The frozen site includes the entire simulator.
The six terminal WebAssembly outputs and licenses are committed under
`static/`, and `terminal/manifest.json` records the terminal source digest and
the SHA256 of those six files. If the manifest and tracked outputs match,
`freeze.py` skips Emscripten and compilation entirely. After changing terminal
sources, run `python freeze.py` with Emscripten and commit the updated outputs
and manifest. On a mismatch it downloads and verifies the Zsh 5.9.2 and Vim
9.1.1000 sources and builds WebAssembly locally. It also detects a project-local
SDK:

```sh
git clone --depth 1 https://github.com/emscripten-core/emsdk.git .wasm-build/emsdk
.wasm-build/emsdk/emsdk install 7.0.5
.wasm-build/emsdk/emsdk activate 7.0.5
python freeze.py
```

Remove `.wasm-build/zsh-5.9.2/` and `.wasm-build/vim-9.1.1000/` to reconfigure after changing toolchains.

After freezing, run the site checks:

```sh
python -m unittest discover -s tests -v
```

GitHub Actions runs Ruff on pushes to `master` and pull requests, except
README-only changes. The production
build job downloads the prebuilt `roco.html` asset from
`https://github.com/ronakpjain/roco/releases/download/explorer-<fullsha>/roco.html`,
verifies its pinned SHA256, and passes its local path to `freeze.py` and the site
checks through `ROCO_EXPLORER_HTML`. It does not check out or build `roco`,
Verilator, or the RISC-V toolchain. It checks `terminal/manifest.json` against the
terminal sources and tracked outputs: when they match it skips Emscripten setup
and terminal compilation entirely; when they mismatch it restores the cached
Emscripten SDK, builds the terminal WebAssembly locally, and updates the
manifest. It then freezes the site and runs the site checks against the fresh
`build/`.

The terminal starts an interactive Zsh in a browser worker. Try `help`,
`echo $ZSH_VERSION`, or `mandelbrot`. `static/terminal/zshrc.txt` sets the prompt and
portfolio commands. `terminal/programs.c` adds the C builtins. Files and
shell state last until reload. External processes and pipelines that
require `fork()` are unavailable.

`vim about.txt` loads Vim on demand, sharing the shell's `/home` and `/tmp`
through Emscripten PROXYFS. `:wq` writes changes for this tab; `:q!` discards them.
The browser modifications in `terminal/vim.py` and `terminal/vim.c` are
distributed under the [Vim license](static/licenses/vim-license.txt).
