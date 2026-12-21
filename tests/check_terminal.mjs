import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const workerDir = path.join(root, "static/js");

const messages = [];
let messageWaiter = null;

function nextMessage(predicate, timeoutMs = 10000) {
    const idx = messages.findIndex(predicate);
    if (idx >= 0) return Promise.resolve(messages.splice(idx, 1)[0]);
    return new Promise((resolve, reject) => {
        const timer = setTimeout(
            () => reject(new Error(`Timed out waiting for worker message`)),
            timeoutMs,
        );
        const prev = messageWaiter;
        messageWaiter = () => {
            const found = messages.findIndex(predicate);
            if (found >= 0) {
                clearTimeout(timer);
                messageWaiter = prev;
                resolve(messages.splice(found, 1)[0]);
            } else if (prev) {
                prev();
            }
        };
    });
}

let transcript = "";

const context = vm.createContext({
    console,
    setTimeout,
    clearTimeout,
    TextEncoder,
    TextDecoder,
    WebAssembly,
    Uint8Array,
    Int32Array,
    Uint32Array,
    DataView,
    ArrayBuffer,
    Map,
    Set,
    Promise,
    Error,
    BigInt,
    Math,
    Date,
    performance,
    crypto: globalThis.crypto,
    postMessage(msg) {
        if (msg.text) transcript += msg.text;
        messages.push(msg);
        messageWaiter?.();
    },
    fetch(url) {
        const clean = url.split("?")[0];
        const filePath = path.resolve(workerDir, clean);
        const data = fs.readFileSync(filePath);
        const contentType = clean.endsWith(".wasm")
            ? "application/wasm"
            : "text/plain";
        return Promise.resolve({
            ok: true,
            headers: { get: (k) => (k.toLowerCase() === "content-type" ? contentType : null) },
            arrayBuffer: async () =>
                data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength),
            text: async () => data.toString("utf8"),
            json: async () => JSON.parse(data.toString("utf8")),
            clone() {
                return this;
            },
        });
    },
    importScripts(...urls) {
        for (const url of urls) {
            const clean = url.split("?")[0];
            const filePath = path.resolve(workerDir, clean);
            vm.runInContext(fs.readFileSync(filePath, "utf8"), context, {
                filename: filePath,
            });
        }
    },
});
context.globalThis = context;
context.self = context;

vm.runInContext(
    fs.readFileSync(path.join(workerDir, "zsh-worker.js"), "utf8"),
    context,
    { filename: "zsh-worker.js" },
);

async function sendLine(line) {
    const start = transcript.length;
    context.onmessage({ data: { line, cols: 80, rows: 24 } });
    await nextMessage((m) => m.ready === true);
    return transcript.slice(start);
}

// 1. Boot Zsh worker
context.onmessage({ data: { cols: 80, rows: 24, version: "test" } });
const boot = await nextMessage((m) => m.ready === true);
assert.match(boot.prompt, /you@Olympus/);

// 2. Core shell builtins and portfolio commands
assert.match(await sendLine("echo $ZSH_VERSION"), /5\.9\.2/);
assert.match(await sendLine("help"), /Terminal/);
assert.match(await sendLine("ls"), /about\.txt/);
assert.match(await sendLine("cat about.txt"), /Purdue/i);
assert.match(await sendLine("tree"), /projects/);
assert.match(await sendLine("grep FPGA"), /FPGA/i);
assert.match(await sendLine("factor 360"), /360 = .*2 × 2 × 2 × 3 × 3 × 5/);
assert.match(await sendLine("mandelbrot 2"), /@/);
assert.match(await sendLine("cd projects && pwd && cd -"), /\/home\/you\/projects/);
assert.match(await sendLine("name tester && whoami"), /tester/);

// 3. Syntax error recovery (exercises Wasm EH setjmp/longjmp)
await sendLine("if then fi");
assert.match(await sendLine("echo still-alive"), /still-alive/);

// 4. Tab completion (commands + relative files)
context.onmessage({ data: { complete: "man" } });
const cmdComp = await nextMessage((m) => m.matches !== undefined);
assert.deepEqual(Array.from(cmdComp.matches), ["mandelbrot"]);

context.onmessage({ data: { complete: "cat ab" } });
const fileComp = await nextMessage((m) => m.matches !== undefined);
assert.deepEqual(Array.from(fileComp.matches), ["about.txt"]);

// 5. Vim opens existing ANSI portfolio file without timeout/signal errors
const vimAboutStart = transcript.length;
context.onmessage({ data: { line: "vim about.txt", cols: 80, rows: 24 } });
await nextMessage((m) => m.editing === true);
await new Promise((r) => setTimeout(r, 150));
context.onmessage({ data: { keys: ":q!\r" } });
await nextMessage((m) => m.editing === false);
await nextMessage((m) => m.ready === true);
const vimAboutOut = transcript.slice(vimAboutStart);
assert.doesNotMatch(vimAboutOut, /E1289|E1286|Function not implemented/);

// 6. Vim edit + resize + :wq persistence into shared VFS
context.onmessage({ data: { line: "vim note.txt", cols: 80, rows: 24 } });
await nextMessage((m) => m.editing === true);
// Allow Vim to initialize and enter waitForKeys
await new Promise((r) => setTimeout(r, 150));
context.onmessage({ data: { resize: true, cols: 100, rows: 30 } });
await new Promise((r) => setTimeout(r, 30));
context.onmessage({ data: { keys: "ihello clang vim\x1b:wq\r" } });
await nextMessage((m) => m.editing === false);
await nextMessage((m) => m.ready === true);
assert.match(await sendLine("cat note.txt"), /hello clang vim/);

// 6. Vim :q! discards unsaved changes
context.onmessage({ data: { line: "vim note.txt", cols: 80, rows: 24 } });
await nextMessage((m) => m.editing === true);
await new Promise((r) => setTimeout(r, 150));
context.onmessage({ data: { keys: "oDISCARD_ME\x1b:q!\r" } });
await nextMessage((m) => m.editing === false);
await nextMessage((m) => m.ready === true);
const afterDiscard = await sendLine("cat note.txt");
assert.match(afterDiscard, /hello clang vim/);
assert.doesNotMatch(afterDiscard, /DISCARD_ME/);

// 7. Clean exit
context.onmessage({ data: { line: "exit", cols: 80, rows: 24 } });
await nextMessage((m) => m.exit === true);

console.log("Terminal worker checks passed (Zsh 5.9.2 + Vim 9.1.1000 + VFS + completion + resize + SJLJ)");
