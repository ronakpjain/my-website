[ronakpjain.com](https://ronakpjain.com)

^ served with ronfire

Built with xterm.js and font-awesome icons

Run `python freeze.py` with Emscripten 7.0.5 and make on PATH.
Before freezing, it downloads and verifies the official Zsh 5.9.2 source
and builds WebAssembly locally. Remove `.wasm-build/` for a clean build.

The terminal starts an interactive Zsh in a browser worker. Try `help`,
`echo $ZSH_VERSION`, or `mandelbrot`. `static/zshrc` sets the prompt and
portfolio commands. `terminal/programs.c` adds two C builtins. Files and
shell state last until reload. External processes and pipelines that
require `fork()` are unavailable.
