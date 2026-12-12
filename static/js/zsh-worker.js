importScripts("../zsh.js");

let input = [];
let wake;
let shell;
let lastLine = "";
let written = 0;
const output = [];
const decoder = new TextDecoder();
function flush() {
    if (!output.length) return;
    const text = decoder.decode(new Uint8Array(output), { stream: true });
    lastLine = (lastLine + text).split("\n").pop().slice(-2048);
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

onmessage = async ({ data }) => {
    if (data.complete !== undefined) {
        const line = data.complete;
        const word = line.split(/\s+/).pop();
        const prefix = word.slice(0, word.lastIndexOf("/") + 1);
        let choices;
        if (!line.includes(" ")) {
            choices =
                "alias cat cd clear echo exit export factor grep help history ls mandelbrot name print pwd tree typeset unset whoami".split(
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
    const [rc, files] = await Promise.all([
        fetch("../zshrc.txt").then((response) => {
            if (!response.ok) throw new Error("Cannot load .zshrc");
            return response.text();
        }),
        fetch("../portfolio.json").then((response) => response.json()),
    ]);
    await createZsh({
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
                populate(module.FS, home, files);
                module.FS.writeFile(home + "/.zshrc", rc);
                module.FS.chdir(home);
            },
        ],
        onExit() {
            flush();
            postMessage({ exit: true });
        },
    });
};
