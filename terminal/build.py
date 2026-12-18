import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path
from urllib.request import urlopen

from .libc import build_sysroot
from .vim import build_vim

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".wasm-build"
STATIC = ROOT / "static"
VERSION = "zsh-5.9.2"
SHA256 = "36fa734374b44783582cec09bcd67822e2f992c779ec1624ab5596df078d2f81"
OUTPUTS = (
    STATIC / "wasm/zsh.wasm",
    STATIC / "wasm/vim.wasm",
    STATIC / "licenses/zsh-license.txt",
    STATIC / "licenses/vim-license.txt",
)
MANIFEST = ROOT / "terminal/manifest.json"


def input_digest():
    """Hash only the sources that change the wasm outputs."""
    digest = hashlib.sha256()
    terminal_dir = ROOT / "terminal"
    sources = sorted(
        {
            path
            for pattern in ("*.c", "*.h", "*.h.in", "*.s", "*.py")
            for path in terminal_dir.rglob(pattern)
        }
    )
    for path in sources:
        digest.update(str(path.relative_to(terminal_dir)).encode())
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
    tools = build_sysroot(ROOT, CACHE)
    wasm_cc = str(tools["wasm_cc"])
    build_vim(ROOT, CACHE, tools)

    archive = CACHE / f"{VERSION}.tar.xz"
    if not archive.exists():
        with urlopen(f"https://www.zsh.org/pub/{archive.name}", timeout=60) as src:
            archive.write_bytes(src.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        archive.unlink()
        raise ValueError("Unexpected Zsh archive checksum")

    source = CACHE / VERSION
    tc_stamp = source / ".toolchain"
    if source.exists() and (not tc_stamp.exists() or tc_stamp.read_text().strip() != wasm_cc):
        shutil.rmtree(source)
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
        env = os.environ.copy()
        env["CC"] = wasm_cc
        env["AR"] = tools["ar"]
        env["RANLIB"] = tools["ranlib"]
        subprocess.run([
            "./configure",
            f"--build={host}",
            "--host=wasm32-unknown-linux",
            "--disable-dynamic",
            "--without-tcsetpgrp",
            "--disable-dynamic-nss",
            f"CPPFLAGS=-I{ROOT / 'terminal'}",
            "CFLAGS=-Os",
            "ac_cv_search_tgetent=none required",
            "ac_cv_func_tgetent=yes",
            "ac_cv_func_setresuid=no",
            "ac_cv_func_setresgid=no",
            "zsh_cv_func_dlsym_needs_underscore=no",
            "zsh_cv_sys_elf=no",
        ], cwd=source, env=env, check=True)
        tc_stamp.write_text(wasm_cc + "\n")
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
    subprocess.run([wasm_cc, "-Os", "-c", ROOT / "terminal/input.c",
                    "-o", source / "Src/browser.o"], check=True)
    jobs = str(os.cpu_count() or 4)
    subprocess.run([
        "make", "-C", "Src", f"-j{jobs}", "bin", "EXEEXT=.wasm",
        "EXTRAZSHOBJS=browser.o",
        (
            "EXTRA_LDFLAGS=-Os -Wl,--wrap=read -Wl,-z,stack-size=2097152 "
            "-Wl,--initial-memory=16777216 -Wl,--max-memory=268435456 -Wl,--strip-debug"
        ),
    ], cwd=source, check=True)
    (STATIC / "wasm").mkdir(exist_ok=True)
    (STATIC / "licenses").mkdir(exist_ok=True)
    shutil.copyfile(source / "Src/zsh.wasm", STATIC / "wasm/zsh.wasm")
    shutil.copyfile(source / "LICENCE", STATIC / "licenses/zsh-license.txt")
    write_manifest(digest)
