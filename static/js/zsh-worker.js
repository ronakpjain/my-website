let input = [];
let wake;
let shell;
let editor;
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
function instantiate(module, imports, done) {
    module.then(
        (binary) => done(new WebAssembly.Instance(binary, imports), binary),
        (error) => {
            console.error(error);
            postMessage({ text: `\r\n${error.message}\r\n` });
        },
    );
    return {};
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

function populate(fs, dir, files) {
    fs.mkdirTree(dir);
    for (const [name, value] of Object.entries(files)) {
        const path = `${dir}/${name}`;
        if (typeof value === "string")
            fs.writeFile(path, value.replaceAll("\r\n", "\n"));
        else populate(fs, path, value);
    }
}

async function edit(filename) {
    flush();
    postMessage({ editing: true });
    try {
        const wasm = compileWasm(asset("../wasm/vim.wasm"));
        const [vimrc, ansiPlugin, colorscheme, colorList] = await Promise.all([
            fetch(asset("../terminal/vimrc.txt")).then((response) => response.text()),
            fetch(asset("../terminal/vim/ansi.vim")).then((response) => response.text()),
            fetch(asset("../terminal/vim/colors/catppuccin_mocha.vim")).then((response) =>
                response.text(),
            ),
            fetch(asset("../terminal/vim/colors/lists/default.vim")).then((response) =>
                response.text(),
            ),
        ]);
        if (typeof createVim === "undefined") importScripts(asset("../wasm/vim.js"));
        return await new Promise((resolve, reject) => {
            const keys = [];
            let notify;
            let resized = false;
            const options = {
                instantiateWasm: (imports, done) =>
                    instantiate(wasm, imports, done),
                thisProgram: "vim",
                arguments: [
                    "-N",
                    "-u",
                    "/home/you/.vimrc",
                    "-i",
                    "NONE",
                    "-n",
                    "--",
                    ...(filename ? [filename] : []),
                ],
                locateFile: (file) => "../" + file,
                cols: shell.cols,
                rows: shell.rows,
                stdin: () => keys.shift() ?? null,
                stdout: write,
                stderr: write,
                preRun: [
                    (module) => {
                        Object.assign(module.ENV, {
                            TERM: "xterm",
                            HOME: "/home/you",
                        });
                        for (const root of ["/home", "/tmp"]) {
                            module.FS.mount(
                                module.PROXYFS,
                                { root, fs: shell.FS },
                                root,
                            );
                        }
                        module.FS.chdir(shell.FS.cwd());
                        module.FS.writeFile("/home/you/.vimrc", vimrc);
                        module.FS.mkdirTree("/home/you/.vim/plugin");
                        module.FS.writeFile(
                            "/home/you/.vim/plugin/ansi.vim",
                            ansiPlugin,
                        );
                        module.FS.mkdirTree("/home/you/.vim/colors");
                        module.FS.writeFile(
                            "/home/you/.vim/colors/catppuccin_mocha.vim",
                            colorscheme,
                        );
                        module.FS.mkdirTree("/home/you/.vim/colors/lists");
                        module.FS.writeFile(
                            "/home/you/.vim/colors/lists/default.vim",
                            colorList,
                        );
                    },
                ],
                async waitForKeys(ms) {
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
                onExit: resolve,
                onAbort: reject,
            };
            editor = (data) => {
                if (data.keys) {
                    for (const byte of new TextEncoder().encode(data.keys))
                        keys.push(byte);
                } else if (data.cols) {
                    options.cols = shell.cols = data.cols;
                    options.rows = shell.rows = data.rows;
                    resized = true;
                }
                written = 0;
                notify?.();
            };
            createVim(options).catch(reject);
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
            const fs = shell.FS;
            const dir = prefix.replace(/^~\//, "/home/you/") || "./";
            try {
                choices = fs
                    .readdir(dir)
                    .filter((name) => !name.startsWith("."))
                    .map(
                        (name) =>
                            prefix +
                            name +
                            (fs.isDir(fs.stat(dir + name).mode) ? "/" : ""),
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
        Object.assign(shell, { cols: data.cols, rows: data.rows });
        lastLine = "";
        input = Array.from(
            new TextEncoder().encode(data.line + "\n"),
        ).reverse();
        wake?.();
        return;
    }
    const home = "/home/you";
    version = data.version || "";
    const wasm = compileWasm(asset("../wasm/zsh.wasm"));
    const rc = fetch(asset("../terminal/zshrc.txt")).then((response) => {
        if (!response.ok) throw new Error("Cannot load .zshrc");
        return response.text();
    });
    const files = fetch(asset("../terminal/portfolio.json")).then((response) =>
        response.json(),
    );
    importScripts(asset("../wasm/zsh.js"));
    const [rcText, fileTree] = await Promise.all([rc, files]);
    await createZsh({
        edit,
        instantiateWasm: (imports, done) => instantiate(wasm, imports, done),
        locateFile: (file) => "../" + file,
        thisProgram: "zsh",
        arguments: ["-i", "+m", "+Z"],
        stdin: () => input.pop() ?? null,
        stdout: write,
        stderr: write,
        hasInput: () => input.length > 0,
        waitForInput() {
            flush();
            postMessage({ ready: true, prompt: lastLine });
            return new Promise((resolve) => {
                wake = resolve;
            });
        },
        preRun: [
            (module) => {
                shell = module;
                Object.assign(shell, data);
                Object.assign(module.ENV, {
                    HOME: home,
                    USER: "you",
                    TERM: "xterm-256color",
                });
                populate(module.FS, home, fileTree);
                module.FS.writeFile(home + "/.zshrc", rcText);
                module.FS.chdir(home);
            },
        ],
        onExit() {
            flush();
            postMessage({ exit: true });
        },
    });
};
