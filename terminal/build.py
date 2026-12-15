import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from urllib.request import urlopen
from .vim import build_vim

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".wasm-build"
STATIC = ROOT / "static"
VERSION = "zsh-5.9.2"
SHA256 = "36fa734374b44783582cec09bcd67822e2f992c779ec1624ab5596df078d2f81"
OUTPUTS = (
    STATIC / "wasm/zsh.js",
    STATIC / "wasm/zsh.wasm",
    STATIC / "wasm/vim.js",
    STATIC / "wasm/vim.wasm",
    STATIC / "licenses/zsh-license.txt",
    STATIC / "licenses/vim-license.txt",
)
MANIFEST = ROOT / "terminal/manifest.json"


def input_digest():
    """Hash only the sources that change the wasm outputs."""
    digest = hashlib.sha256()
    sources = sorted(
        path
        for pattern in ("*.c", "*.h", "*.py")
        for path in (ROOT / "terminal").glob(pattern)
    )
    for path in sources:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def output_hashes():
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in OUTPUTS
    }


def manifest_matches(digest=None):
    if not all(path.is_file() for path in OUTPUTS) or not MANIFEST.is_file():
        return False
    try:
        manifest = json.loads(MANIFEST.read_text())
    except (OSError, ValueError):
        return False
    return manifest == {
        "input_digest": digest or input_digest(),
        "outputs": output_hashes(),
    }


def write_manifest(digest):
    MANIFEST.write_text(
        json.dumps(
            {"input_digest": digest, "outputs": output_hashes()},
            indent=4,
        )
        + "\n"
    )


def build_wasm():
    digest = input_digest()
    if manifest_matches(digest):
        return
    CACHE.mkdir(exist_ok=True)
    local_sdk = CACHE / "emsdk/upstream/emscripten"
    if (local_sdk / "emcc").exists():
        os.environ["PATH"] = str(local_sdk) + os.pathsep + os.environ["PATH"]
    if not shutil.which("emcc"):
        raise SystemExit("Activate Emscripten before freezing (see README.md).")
    build_vim(ROOT, CACHE)
    archive = CACHE / f"{VERSION}.tar.xz"
    if not archive.exists():
        with urlopen(f"https://www.zsh.org/pub/{archive.name}", timeout=60) as src:
            archive.write_bytes(src.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        archive.unlink()
        raise ValueError("Unexpected Zsh archive checksum")

    source = CACHE / VERSION
    if not source.exists():
        with tarfile.open(archive) as src:
            src.extractall(CACHE, filter="data")
    # The port drops ZLE: line editing and completion run in the browser.
    # Remove zutil's dependency on the completion module first.
    mdd = source / "Src/Modules/zutil.mdd"
    text = mdd.read_text()
    if 'moddeps="zsh/complete"' in text:
        mdd.write_text(
            re.sub(r'^moddeps="zsh/complete"\n', "", text, flags=re.MULTILINE)
        )
    zutil = source / "Src/Modules/zutil.c"
    text = zutil.read_text()
    patched = text.replace(
        "set_list_array(args[1], zstyle_list);",
        "setaparam(args[1], zlinklist2array(zstyle_list, 1));",
    )
    if patched != text:
        zutil.write_text(patched)
    if not (source / "Makefile").exists():
        host = subprocess.check_output(["sh", "config.guess"], cwd=source, text=True).strip()
        subprocess.run([
            "emconfigure", "./configure", f"--build={host}",
            "--host=wasm32-unknown-emscripten", "--disable-dynamic",
            "--without-tcsetpgrp", "--disable-dynamic-nss",
            f"CPPFLAGS=-I{ROOT / 'terminal'}", "CFLAGS=-Os",
            "ac_cv_search_tgetent=none required", "ac_cv_func_tgetent=yes",
            "ac_cv_func_setresuid=no", "ac_cv_func_setresgid=no",
        ], cwd=source, check=True)
    modules = source / "config.modules"
    if modules.exists():
        text = modules.read_text()
        unused = "zle|compctl|complete|complist|computil|zleparameter"
        text = re.sub(
            rf"^(name=zsh/(?:{unused}) .*?)link=static", r"\1link=no", text, flags=re.MULTILINE
        )
        text = re.sub(
            rf"^(name=zsh/(?:{unused}) .*?)load=yes", r"\1load=no", text, flags=re.MULTILINE
        )
        modules.write_text(text)
    # Register local commands as builtins: Wasm cannot fork/exec programs.
    builtin = source / "Src/builtin.c"
    with tarfile.open(archive) as src:
        original = src.extractfile(f"{VERSION}/Src/builtin.c").read().decode()
    modified = original.replace(
        "/* Builtins in the main executable */",
        (ROOT / "terminal/programs.c").read_text(),
    ).replace('    BIN_PREFIX("-", BINF_DASH),', '''    BUILTIN("vim", 0, bin_vim, 0, 1, 0, NULL, NULL),
    BUILTIN("factor", 0, bin_factor, 1, 1, 0, NULL, NULL),
    BUILTIN("mandelbrot", 0, bin_mandelbrot, 0, 1, 0, NULL, NULL),
    BIN_PREFIX("-", BINF_DASH),''')
    if builtin.read_text() != modified:
        builtin.write_text(modified)
    subprocess.run(["make", "prep"], cwd=source, check=True)
    subprocess.run(["emcc", "-Os", "-c", ROOT / "terminal/input.c",
                    "-o", source / "Src/browser.o"], check=True)
    subprocess.run([
        "make", "-C", "Src", "-j4", "bin", "EXEEXT=.js",
        "EXTRAZSHOBJS=browser.o",
        "EXTRA_LDFLAGS=-Os -Wl,--wrap=read -sASYNCIFY -sASYNCIFY_STACK_SIZE=131072 "
        "-sEXPORTED_RUNTIME_METHODS=FS,ENV -sMODULARIZE -sEXPORT_NAME=createZsh -sENVIRONMENT=worker "
        "-sEXIT_RUNTIME -sALLOW_MEMORY_GROWTH -sSTACK_SIZE=2097152",
    ], cwd=source, check=True)
    (STATIC / "wasm").mkdir(exist_ok=True)
    (STATIC / "licenses").mkdir(exist_ok=True)
    for name in ("zsh.js", "zsh.wasm"):
        shutil.copyfile(source / "Src" / name, STATIC / "wasm" / name)
    shutil.copyfile(source / "LICENCE", STATIC / "licenses/zsh-license.txt")
    write_manifest(digest)
