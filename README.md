[ronakpjain.com](https://ronakpjain.com)

^ served with ronfire

Built with xterm.js and font-awesome icons

Run `python freeze.py` with Emscripten 7.0.5 and make on PATH.
`/sitemap.xml` is generated from the Flask routes during the freeze.
The `/roco/` explorer builds from a sibling `../roco` checkout. Its
`soc/model` standalone target also needs Verilator 5.054 and riscv64-elf
binutils. The frozen site includes the entire simulator.
Before freezing, it downloads and verifies the Zsh 5.9.2 and Vim 9.1.1000 sources
and builds WebAssembly locally. It also detects a project-local SDK:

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

GitHub Actions runs Ruff on every push to `main` and pull request. The production
build job checks out `roco` at the commit pinned in `.github/workflows/ci.yml`
as the sibling `../roco`, builds with Emscripten and Verilator, freezes the site,
and runs the same checks against the fresh `build/`.

The terminal starts an interactive Zsh in a browser worker. Try `help`,
`echo $ZSH_VERSION`, or `mandelbrot`. `static/terminal/zshrc.txt` sets the prompt and
portfolio commands. `terminal/programs.c` adds the C builtins. Files and
shell state last until reload. External processes and pipelines that
require `fork()` are unavailable.

`vim about.txt` loads Vim on demand, sharing the shell's `/home` and `/tmp`
through Emscripten PROXYFS. `:wq` writes changes for this tab; `:q!` discards them.
The browser modifications in `terminal/vim.py` and `terminal/vim.c` are
distributed under the [Vim license](static/licenses/vim-license.txt).
