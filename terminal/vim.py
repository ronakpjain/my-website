import hashlib
import os
import re
import shutil
import subprocess
import tarfile
from urllib.request import urlopen

VERSION = "vim-9.1.1000"
URL = "https://codeload.github.com/vim/vim/tar.gz/refs/tags/v9.1.1000"
SHA256 = "c8ccd457bba5563513ab3e2088ad10d62b982682af9a9278686b48202b8c7697"


def build_vim(root, cache, tools):
    archive = cache / f"{VERSION}.tar.gz"
    if not archive.exists():
        with urlopen(URL, timeout=60) as response:
            archive.write_bytes(response.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        archive.unlink()
        raise ValueError("Unexpected Vim source checksum")
    source_root = cache / VERSION
    src = source_root / "src"
    wasm_cc = str(tools["wasm_cc"])
    tc_stamp = src / ".toolchain"
    if source_root.exists() and (not tc_stamp.exists() or tc_stamp.read_text().strip() != wasm_cc):
        shutil.rmtree(source_root)
    if not src.exists():
        with tarfile.open(archive) as tar:
            tar.extractall(cache, filter="data")
    bridge = src / "browser.o"
    subprocess.run([wasm_cc, "-Os", "-c", root / "terminal/vim.c", "-o", bridge], check=True)
    if not (src / "auto/config.mk").exists():
        env = os.environ.copy()
        env["CC"] = wasm_cc
        env["AR"] = tools["ar"]
        env["RANLIB"] = tools["ranlib"]
        subprocess.run([
            "./configure",
            "--host=wasm32-unknown-linux",
            "--build=unknown-unknown-unix",
            "--with-features=normal",
            "--disable-gui",
            "--without-x",
            "--disable-nls",
            "--disable-darwin",
            "--disable-channel",
            "--disable-terminal",
            "--disable-netbeans",
            "--disable-libsodium",
            "--disable-gpm",
            "--disable-selinux",
            "--disable-acl",
            "--disable-canberra",
            "--disable-xsmp",
            "vim_cv_uname_output=WebAssembly",
            "vim_cv_toupper_broken=no",
            "vim_cv_tty_group=world",
            "vim_cv_getcwd_broken=no",
            "vim_cv_stat_ignores_slash=no",
            "vim_cv_memmove_handles_overlap=yes",
            "ac_cv_sizeof_int=4",
            "ac_cv_func_tgetent=no",
            "vim_cv_terminfo=no",
            "CFLAGS=-Os",
            f"LIBS={bridge}",
            "ac_cv_func_timer_create=no",
            "vim_cv_timer_create=no",
            "vim_cv_timer_create_with_lrt=no",
            "vim_cv_timer_create_works=no",
        ], cwd=src, env=env, check=True)
        tc_stamp.write_text(wasm_cc + "\n")
    # Enable Vim's native mode-dependent cursor sequences and alternate screen
    # in the normal build; both are optional feature.h flags.
    features = src / "feature.h"
    text = features.read_text()
    for define in ("#define CURSOR_SHAPE", "#define FEAT_XTERM_SAVE"):
        if not re.search(rf"^{define}\s*$", text, re.MULTILINE):
            text = f"{define}\n" + text
    features.write_text(text)
    # Replace blocking terminal waits and window-size ioctls with the xterm bridge.
    unix = src / "os_unix.c"
    code = unix.read_text()
    if "browser_wait" not in code:
        wait = "RealWaitForChar(int fd, long msec, int *check_for_gpm UNUSED, int *interrupted)\n{"
        size = "mch_get_shellsize(void)\n{"
        assert wait in code and size in code
        code = code.replace(wait, wait + """
    extern int browser_wait(int);
    int event = browser_wait(msec);
    if (event == 2) {
        do_resize = TRUE;
        if (interrupted) *interrupted = TRUE;
        return 0;
    }
    return event;
""").replace(size, size + """
    extern int browser_cols(void), browser_rows(void);
    Columns = browser_cols();
    Rows = browser_rows();
    return OK;
""")
        unix.write_text(code)
    # Do not clash with the Unix tgoto prototype generated in auto/osdef.h.
    term = src / "term.c"
    if "tgoto(" in term.read_text():
        term.write_text(term.read_text().replace("tgoto(", "browser_cursor("))
    for name in ("version.c", "version.h"):
        version = src / name
        original = version.read_text()
        modified = (
            original.replace("VIM - Vi IMproved", "VIM - Modified for WebAssembly")
            # Pin the build stamp so repeated freezes produce the same binary.
            .replace("__DATE__", '"WebAssembly"')
            .replace("__TIME__", '""')
        )
        if modified != original:
            version.write_text(modified)
    # Relink when patch sources change; feature.h itself triggers recompiles.
    stamp = src / ".browser-build"
    digest = hashlib.sha256(
        (root / "terminal/vim.c").read_bytes()
        + (root / "terminal/vim.py").read_bytes()
        + features.read_bytes()
        + unix.read_bytes()
    ).hexdigest()
    previous = stamp.read_text() if stamp.exists() else None
    if previous != digest:
        stamp.write_text(digest)
        (src / "vim.wasm").unlink(missing_ok=True)
    jobs = str(os.cpu_count() or 4)
    subprocess.run([
        "make", f"-j{jobs}", "vim.wasm", "VIMTARGET=vim.wasm", "LINK_AS_NEEDED=yes",
        f"CC={wasm_cc}",
        (
            "LDFLAGS=-Os -Wl,--wrap=isatty -Wl,-z,stack-size=4194304 "
            "-Wl,--initial-memory=16777216 -Wl,--max-memory=268435456 -Wl,--strip-debug"
        ),
    ], cwd=src, check=True)
    (root / "static/wasm").mkdir(exist_ok=True)
    (root / "static/licenses").mkdir(exist_ok=True)
    shutil.copyfile(src / "vim.wasm", root / "static/wasm/vim.wasm")
    shutil.copyfile(src.parent / "runtime/doc/uganda.txt",
                    root / "static/licenses/vim-license.txt")
