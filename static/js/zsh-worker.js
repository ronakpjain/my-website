let input = [];
let wake;
let shellProc;
let editor;
let cols = 80;
let rows = 24;
let lastLine = "";
// Invisible marker at the start of PS1, so the prompt cache ignores editor output.
const PROMPT = "\x1b[?2004h";

// Compile the Wasm while the rest of the page is still starting up.
function compileWasm(path) {
    return fetch(path, { credentials: "same-origin" }).then(
        async (response) => {
            if (!response.ok) throw new Error(`Cannot load ${path}`);
            if (response.headers.get("content-type") === "application/wasm") {
                try {
                    return await WebAssembly.compileStreaming(response.clone());
                } catch {}
            }
            return WebAssembly.compile(await response.arrayBuffer());
        },
    );
}

let written = 0;
let version = "";
const asset = (path) => (version ? `${path}?v=${version}` : path);
const output = [];
const decoder = new TextDecoder();

function flush() {
    if (!output.length) return;
    const text = decoder.decode(new Uint8Array(output), { stream: true });
    // Cache only the latest prompt, using the invisible PS1 marker.
    lastLine = (lastLine + text).slice(-4096);
    const start = lastLine.lastIndexOf(PROMPT);
    if (start >= 0) lastLine = lastLine.slice(start);
    postMessage({ text });
    output.length = 0;
}

function write(byte) {
    if (byte == null) return flush();
    // Keep runaway loops from flooding the main thread before Ctrl+C.
    if (++written > 262144) {
        if (written === 262145) {
            flush();
            postMessage({ text: "\n[output truncated]\n" });
        }
        return;
    }
    output.push(byte);
    if (output.length >= 4096) flush();
}

function populate(vfs, dir, files) {
    vfs.mkdirTree(dir);
    for (const [name, value] of Object.entries(files)) {
        const path = `${dir}/${name}`;
        if (typeof value === "string")
            vfs.writeFile(path, value.replaceAll("\r\n", "\n"));
        else populate(vfs, path, value);
    }
}

async function edit(proc, filenamePtr) {
    const filename = filenamePtr ? proc.readCString(filenamePtr) : null;
    flush();
    postMessage({ editing: true });
    try {
        const wasmPromise = compileWasm(asset("../wasm/vim.wasm"));
        const [vimrc, ansiPlugin, colorscheme, colorList] = await Promise.all([
            fetch(asset("../terminal/vimrc.txt")).then((response) =>
                response.text(),
            ),
            fetch(asset("../terminal/vim/ansi.vim")).then((response) =>
                response.text(),
            ),
            fetch(
                asset("../terminal/vim/colors/catppuccin_mocha.vim"),
            ).then((response) => response.text()),
            fetch(asset("../terminal/vim/colors/lists/default.vim")).then(
                (response) => response.text(),
            ),
        ]);
        const wasm = await wasmPromise;

        const vfs = proc.vfs;
        vfs.writeFile("/home/you/.vimrc", vimrc);
        vfs.mkdirTree("/home/you/.vim/plugin");
        vfs.writeFile("/home/you/.vim/plugin/ansi.vim", ansiPlugin);
        vfs.mkdirTree("/home/you/.vim/colors");
        vfs.writeFile(
            "/home/you/.vim/colors/catppuccin_mocha.vim",
            colorscheme,
        );
        vfs.mkdirTree("/home/you/.vim/colors/lists");
        vfs.writeFile("/home/you/.vim/colors/lists/default.vim", colorList);

        const keys = [];
        let notify;
        let resized = false;

        editor = (data) => {
            if (data.keys) {
                for (const byte of new TextEncoder().encode(data.keys))
                    keys.push(byte);
            } else if (data.cols) {
                cols = data.cols;
                rows = data.rows;
                resized = true;
            }
            written = 0;
            notify?.();
        };

        return await WasmRuntime.runWasm(wasm, {
            vfs,
            cwd: proc.cwd,
            argv: [
                "vim",
                "-N",
                "-u",
                "/home/you/.vimrc",
                "-i",
                "NONE",
                "-n",
                "--",
                ...(filename ? [filename] : []),
            ],
            env: {
                TERM: "xterm",
                HOME: "/home/you",
            },
            stdin: () => keys.shift() ?? null,
            stdout: write,
            stderr: write,
            getSize: () => ({ cols, rows }),
            suspending: ["browser_wait"],
            imports: {
                browser_cols: () => cols,
                browser_rows: () => rows,
                async browser_wait(_vimProc, ms) {
                    flush();
                    if (!keys.length && !resized && ms !== 0) {
                        await new Promise((done) => {
                            const timer = ms > 0 ? setTimeout(done, ms) : null;
                            notify = () => {
                                clearTimeout(timer);
                                done();
                            };
                        });
                    }
                    if (resized) {
                        resized = false;
                        return 2;
                    }
                    return keys.length ? 1 : 0;
                },
            },
        });
    } catch (error) {
        console.error(error);
        postMessage({ text: "\r\nCannot start Vim.\r\n" });
        return 1;
    } finally {
        editor = null;
        flush();
        postMessage({ editing: false });
    }
}

onmessage = async ({ data }) => {
    if (editor) return editor(data);
    if (data.keys || data.resize) return;
    if (data.complete !== undefined) {
        if (!shellProc) return;
        const line = data.complete;
        const word = line.split(/\s+/).pop();
        const prefix = word.slice(0, word.lastIndexOf("/") + 1);
        let choices;
        if (!line.includes(" ")) {
            choices =
                "alias cat cd clear echo exit export factor grep help history ls mandelbrot name print pwd tree typeset unset vim whoami".split(
                    " ",
                );
        } else {
            const vfs = shellProc.vfs;
            const dir = prefix.replace(/^~\//, "/home/you/") || "./";
            try {
                choices = vfs
                    .readdir(dir, shellProc.cwdNode)
                    .filter((name) => !name.startsWith("."))
                    .map(
                        (name) =>
                            prefix +
                            name +
                            (vfs.isDir(
                                vfs.stat(dir + name, shellProc.cwdNode).mode,
                            )
                                ? "/"
                                : ""),
                    );
            } catch {
                return;
            }
        }
        postMessage({
            line,
            word,
            matches: choices.filter((name) => name.startsWith(word)),
        });
        return;
    }
    if (data.line !== undefined) {
        written = 0;
        if (data.cols) cols = data.cols;
        if (data.rows) rows = data.rows;
        lastLine = "";
        input = Array.from(
            new TextEncoder().encode(data.line + "\n"),
        ).reverse();
        wake?.();
        return;
    }
    const home = "/home/you";
    version = data.version || "";
    if (data.cols) cols = data.cols;
    if (data.rows) rows = data.rows;
    const wasmPromise = compileWasm(asset("../wasm/zsh.wasm"));
    const rc = fetch(asset("../terminal/zshrc.txt")).then((response) => {
        if (!response.ok) throw new Error("Cannot load .zshrc");
        return response.text();
    });
    const files = fetch(asset("../terminal/portfolio.json")).then((response) =>
        response.json(),
    );
    if (typeof WasmRuntime === "undefined")
        importScripts(asset("wasm-runtime.js"));
    const [wasm, rcText, fileTree] = await Promise.all([
        wasmPromise,
        rc,
        files,
    ]);
    const vfs = new WasmRuntime.VFS();
    populate(vfs, home, fileTree);
    vfs.writeFile(home + "/.zshrc", rcText);

    await WasmRuntime.runWasm(wasm, {
        vfs,
        cwd: home,
        argv: ["zsh", "-i", "+m", "+Z"],
        env: {
            HOME: home,
            USER: "you",
            TERM: "xterm-256color",
        },
        stdin: () => input.pop() ?? null,
        stdout: write,
        stderr: write,
        getSize: () => ({ cols, rows }),
        onReady(proc) {
            shellProc = proc;
        },
        suspending: ["browser_wait_input", "browser_edit"],
        imports: {
            browser_has_input: () => (input.length > 0 ? 1 : 0),
            browser_wait_input() {
                flush();
                postMessage({ ready: true, prompt: lastLine });
                return new Promise((resolve) => {
                    wake = () => resolve(0);
                });
            },
            browser_edit: edit,
            browser_cols: () => cols,
            browser_rows: () => rows,
        },
    });
    flush();
    postMessage({ exit: true });
};
