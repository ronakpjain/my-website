import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile
from urllib.request import urlopen

MUSL_VERSION = "musl-1.2.5"
MUSL_URLS = (
    "https://deb.debian.org/debian/pool/main/m/musl/musl_1.2.5.orig.tar.gz",
    "https://musl.libc.org/releases/musl-1.2.5.tar.gz",
)
MUSL_SHA256 = "a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4"

WASM_FEATURES = (
    "-mbulk-memory",
    "-msimd128",
    "-matomics",
    "-mnontrapping-fptoint",
    "-msign-ext",
    "-mmutable-globals",
)

WASM_EH_FLAGS = (
    "-fwasm-exceptions",
    "-mllvm",
    "-wasm-enable-sjlj",
    "-mllvm",
    "-wasm-use-legacy-eh=false",
)


def _clang_supports_wasm32(clang_path):
    result = subprocess.run(
        [clang_path, "--target=wasm32", "-x", "c", "-c", "-o", os.devnull, "-"],
        input=b"int ok(void) { return 0; }\n",
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def find_toolchain():
    """Locate plain clang (with wasm32 target), wasm-ld, and llvm-ar/ranlib."""
    clang = os.environ.get("WASM_CC")
    if not clang:
        candidates = [
            shutil.which("clang"),
            "/opt/homebrew/opt/llvm/bin/clang",
            "/usr/local/opt/llvm/bin/clang",
        ]
        for candidate in candidates:
            if candidate and Path(candidate).is_file() and _clang_supports_wasm32(candidate):
                clang = candidate
                break
    if not clang:
        raise SystemExit(
            "Install LLVM clang with the wasm32 target before freezing (see README.md)."
        )

    clang_dir = Path(clang).resolve().parent
    wasm_ld = os.environ.get("WASM_LD")
    if not wasm_ld:
        ld_candidates = [
            shutil.which("wasm-ld"),
            str(clang_dir / "wasm-ld"),
            "/opt/homebrew/opt/lld/bin/wasm-ld",
            *sorted(str(p) for p in Path("/opt/homebrew/opt").glob("lld@*/bin/wasm-ld")),
            "/usr/local/opt/lld/bin/wasm-ld",
        ]
        for candidate in ld_candidates:
            if candidate and Path(candidate).is_file():
                wasm_ld = candidate
                break
    if not wasm_ld:
        raise SystemExit("Install LLD (wasm-ld) before freezing (see README.md).")

    ar = (
        os.environ.get("WASM_AR")
        or (str(clang_dir / "llvm-ar") if (clang_dir / "llvm-ar").is_file() else None)
        or shutil.which("llvm-ar")
        or shutil.which("ar")
    )
    ranlib = (
        os.environ.get("WASM_RANLIB")
        or (str(clang_dir / "llvm-ranlib") if (clang_dir / "llvm-ranlib").is_file() else None)
        or shutil.which("llvm-ranlib")
        or shutil.which("ranlib")
    )
    return {"clang": clang, "wasm_ld": wasm_ld, "ar": ar, "ranlib": ranlib}


def _download_musl(cache):
    archive = cache / f"{MUSL_VERSION}.tar.gz"
    if not archive.exists():
        last_error = None
        for url in MUSL_URLS:
            try:
                with urlopen(url, timeout=60) as src:
                    archive.write_bytes(src.read())
                break
            except Exception as exc:
                last_error = exc
        else:
            raise RuntimeError(f"Failed to download {MUSL_VERSION}: {last_error}")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != MUSL_SHA256:
        archive.unlink()
        raise ValueError("Unexpected musl archive checksum")
    return archive


def _sysroot_digest(root, tools):
    digest = hashlib.sha256()
    digest.update(MUSL_SHA256.encode())
    for key in sorted(tools):
        digest.update(f"{key}={tools[key]}\n".encode())
    digest.update((root / "terminal/libc.py").read_bytes())
    libc_dir = root / "terminal/libc"
    for path in sorted(p for p in libc_dir.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(libc_dir)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _write_wasm_cc(sysroot, tools):
    """Generate a compiler/linker driver that compiles and links against our musl sysroot."""
    wrapper = sysroot / "bin/wasm-cc"
    wrapper.parent.mkdir(parents=True, exist_ok=True)
    features = " ".join(WASM_FEATURES)
    eh = " ".join(WASM_EH_FLAGS)
    script = f"""#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path

CLANG = {tools["clang"]!r}
WASM_LD = {tools["wasm_ld"]!r}
SYSROOT = Path({str(sysroot)!r})
FEATURES = {features!r}.split()
EH = {eh!r}.split()

args = sys.argv[1:]
compile_only = any(a in ("-c", "-S", "-E", "-M", "-MM") for a in args)
if not args or any(a in ("--version", "-v", "-V", "-dumpversion") for a in args) and not any(
    a.endswith((".c", ".s", ".S", ".o", ".a")) for a in args
):
    raise SystemExit(subprocess.call([CLANG, "--target=wasm32", *args]))

common = [
    CLANG,
    "--target=wasm32",
    *FEATURES,
    *EH,
    "-nostdinc",
    "-isystem", str(SYSROOT / "include"),
    "-isystem", str(SYSROOT / "clang-include"),
    "-D__wasm__",
    "-D__wasm32__",
    "-Wno-unused-command-line-argument",
]

if compile_only:
    raise SystemExit(subprocess.call([*common, *args]))

# Split compile flags, source files, objects/archives, and linker flags.
sources = []
inputs = []
cflags = []
ldflags = []
output = "a.out"
i = 0
while i < len(args):
    arg = args[i]
    if arg == "-o" and i + 1 < len(args):
        output = args[i + 1]
        i += 2
    elif arg.startswith("-o") and len(arg) > 2:
        output = arg[2:]
        i += 1
    elif arg.startswith("-Wl,"):
        for tok in arg[4:].split(","):
            if tok:
                ldflags.append(tok)
        i += 1
    elif arg in ("-L", "-l"):
        if arg == "-L" and i + 1 < len(args):
            ldflags.extend(["-L", args[i + 1]])
        elif arg == "-l" and i + 1 < len(args):
            lib = args[i + 1]
            if lib not in ("c", "m", "rt", "dl", "pthread", "util", "crypt", "nsl", "iconv"):
                ldflags.extend(["-l", lib])
        i += 2
    elif arg.startswith("-L"):
        ldflags.append(arg)
        i += 1
    elif arg.startswith("-l"):
        lib = arg[2:]
        if lib not in ("c", "m", "rt", "dl", "pthread", "util", "crypt", "nsl", "iconv"):
            ldflags.append(arg)
        i += 1
    elif arg in ("-I", "-isystem", "-D", "-U", "-include", "-imacros", "-mllvm"):
        if i + 1 < len(args):
            cflags.extend([arg, args[i + 1]])
            i += 2
        else:
            cflags.append(arg)
            i += 1
    elif arg in ("-static", "-rdynamic", "-pthread", "-s", "-g", "-g0", "-g1", "-g2", "-g3"):
        if arg == "-s":
            ldflags.append("--strip-all")
        i += 1
    elif arg.startswith("-"):
        cflags.append(arg)
        i += 1
    elif arg.endswith((".c", ".s", ".S")):
        sources.append(arg)
        i += 1
    else:
        inputs.append(arg)
        i += 1

temp_objs = []
try:
    for idx, src in enumerate(sources):
        obj = f"{{output}}.tmp{{idx}}.o"
        rc = subprocess.call([*common, *cflags, "-c", src, "-o", obj])
        if rc != 0:
            raise SystemExit(rc)
        temp_objs.append(obj)
        inputs.append(obj)

    ld_cmd = [
        WASM_LD,
        "--no-entry",
        "--export-memory",
        "--export=_start",
        "--export=wasm_malloc",
        "--export=wasm_free",
        "--export-if-defined=__wasm_call_ctors",
        "--stack-first",
        "--gc-sections",
        "--allow-undefined",
        *ldflags,
        str(SYSROOT / "lib/crt.o"),
        *inputs,
        str(SYSROOT / "lib/libc.a"),
        str(SYSROOT / "lib/libbuiltins.a"),
        "-o", output,
    ]
    raise SystemExit(subprocess.call(ld_cmd))
finally:
    for obj in temp_objs:
        try:
            os.unlink(obj)
        except OSError:
            pass
"""
    wrapper.write_text(script)
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return wrapper


def build_sysroot(root, cache):
    """Build musl 1.2.5 libc.a + wasm32 runtime into cache/sysroot using plain clang."""
    tools = find_toolchain()
    sysroot = cache / "sysroot"
    stamp = sysroot / ".stamp"
    digest = _sysroot_digest(root, tools)
    if stamp.exists() and stamp.read_text().strip() == digest and (sysroot / "bin/wasm-cc").exists():
        return {"sysroot": sysroot, "wasm_cc": sysroot / "bin/wasm-cc", **tools}

    cache.mkdir(exist_ok=True)
    archive = _download_musl(cache)
    musl_dir = cache / MUSL_VERSION
    musl_stamp = musl_dir / ".musl-stamp"
    musl_key = f"{MUSL_SHA256}:{tools['clang']}:{tools['ar']}:{tools['ranlib']}"
    arch_overlay = root / "terminal/libc/arch/wasm32"
    arch_hash = hashlib.sha256(musl_key.encode())
    for src_file in sorted(p for p in arch_overlay.rglob("*") if p.is_file()):
        arch_hash.update(str(src_file.relative_to(arch_overlay)).encode())
        arch_hash.update(src_file.read_bytes())
    musl_digest = arch_hash.hexdigest()

    # Grab clang's freestanding builtin headers (stddef.h, stdarg.h, wasm_simd128.h, ...).
    resource_dir = Path(
        subprocess.check_output([tools["clang"], "-print-resource-dir"], text=True).strip()
    )
    (sysroot / "lib").mkdir(parents=True, exist_ok=True)
    if not (sysroot / "clang-include").exists():
        shutil.copytree(resource_dir / "include", sysroot / "clang-include")

    if not (musl_stamp.exists() and musl_stamp.read_text().strip() == musl_digest and (musl_dir / "lib/libc.a").exists()):
        if musl_dir.exists():
            shutil.rmtree(musl_dir)
        with tarfile.open(archive) as tar:
            tar.extractall(cache, filter="data")

        # Seed arch/wasm32 from riscv32 (same 32-bit LE, 64-bit time_t/off_t, fp128 ABI)
        # and overlay our wasm32-specific arch files.
        arch_dst = musl_dir / "arch/wasm32"
        shutil.copytree(musl_dir / "arch/riscv32/bits", arch_dst / "bits")
        (arch_dst / "kstat.h").write_text("")
        for src_file in arch_overlay.rglob("*"):
            if src_file.is_file():
                rel = src_file.relative_to(arch_overlay)
                dst_file = arch_dst / rel
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src_file, dst_file)

        # Remove generic C stubs that clash with our Wasm EH sjlj implementation.
        for obsolete in (
            musl_dir / "src/setjmp/setjmp.c",
            musl_dir / "src/setjmp/longjmp.c",
            musl_dir / "src/signal/sigsetjmp.c",
            musl_dir / "src/signal/siglongjmp.c",
            musl_dir / "src/signal/restore.c",
        ):
            obsolete.unlink(missing_ok=True)

        # Use native Wasm bulk-memory instructions for memcpy/memmove/memset.
        wasm_str = musl_dir / "src/string/wasm32"
        wasm_str.mkdir(parents=True, exist_ok=True)
        (wasm_str / "memcpy.c").write_text(
            "#include <stddef.h>\nvoid *memcpy(void *restrict d, const void *restrict s, size_t n) "
            "{ return __builtin_memcpy(d, s, n); }\n"
        )
        (wasm_str / "memmove.c").write_text(
            "#include <stddef.h>\nvoid *memmove(void *d, const void *s, size_t n) "
            "{ return __builtin_memmove(d, s, n); }\n"
        )
        (wasm_str / "memset.c").write_text(
            "#include <stddef.h>\nvoid *memset(void *d, int c, size_t n) "
            "{ return __builtin_memset(d, c, n); }\n"
        )

        # Write musl config.mak and build libc.a + headers.
        cc_flags = " ".join([
            "--target=wasm32",
            *WASM_FEATURES,
            *WASM_EH_FLAGS,
            "-Os",
            "-ffunction-sections",
            "-fdata-sections",
            "-fno-stack-protector",
            "-Wno-bitwise-op-parentheses",
            "-Wno-logical-op-parentheses",
            "-Wno-shift-op-parentheses",
            "-Wno-ignored-attributes",
            "-Wno-unknown-pragmas",
            "-Wno-dangling-else",
            "-Wno-string-plus-int",
            "-Wno-parentheses",
            "-Wno-incompatible-pointer-types",
            "-Wno-int-conversion",
        ])
        config_mak = f"""ARCH = wasm32
SUBARCH =
srcdir = .
prefix = {sysroot}
includedir = {sysroot}/include
libdir = {sysroot}/lib
MALLOC_DIR = oldmalloc
CC = {tools["clang"]} {cc_flags}
AR = {tools["ar"]}
RANLIB = {tools["ranlib"]}
CFLAGS_AUTO = -Os
CFLAGS_MEMOPS =
CFLAGS_NOSSP =
LIBCC =
"""
        (musl_dir / "config.mak").write_text(config_mak)

        jobs = str(os.cpu_count() or 4)
        subprocess.run(
            ["make", f"-j{jobs}", "lib/libc.a", "install-headers"],
            cwd=musl_dir,
            check=True,
        )
        musl_stamp.write_text(musl_digest + "\n")
    shutil.copyfile(musl_dir / "lib/libc.a", sysroot / "lib/libc.a")

    # Compile our Wasm EH sjlj, runtime startup/syscalls, and softfp builtins.
    obj_dir = sysroot / "obj"
    obj_dir.mkdir(exist_ok=True)
    base_cmd = [
        tools["clang"],
        "--target=wasm32",
        *WASM_FEATURES,
        *WASM_EH_FLAGS,
        "-Os",
        "-ffunction-sections",
        "-fdata-sections",
        "-nostdinc",
        "-isystem", str(sysroot / "include"),
        "-isystem", str(sysroot / "clang-include"),
    ]

    # runtime.c includes musl internal headers to initialize __wasm_main_thread.
    subprocess.run(
        [
            *base_cmd,
            f"-I{musl_dir / 'arch/wasm32'}",
            f"-I{musl_dir / 'arch/generic'}",
            f"-I{musl_dir / 'src/internal'}",
            f"-I{musl_dir / 'src/include'}",
            f"-I{musl_dir / 'obj/include'}",
            "-c", str(root / "terminal/libc/runtime.c"),
            "-o", str(sysroot / "lib/crt.o"),
        ],
        check=True,
    )
    subprocess.run(
        [*base_cmd, "-c", str(root / "terminal/libc/sjlj.c"), "-o", str(obj_dir / "sjlj_c.o")],
        check=True,
    )
    subprocess.run(
        [
            tools["clang"],
            "--target=wasm32",
            *WASM_FEATURES,
            "-mexception-handling",
            "-c", str(root / "terminal/libc/sjlj.s"),
            "-o", str(obj_dir / "sjlj_s.o"),
        ],
        check=True,
    )
    subprocess.run(
        [*base_cmd, "-c", str(root / "terminal/libc/softfp.c"), "-o", str(obj_dir / "softfp.o")],
        check=True,
    )

    # Fold sjlj into libc.a and package softfp into libbuiltins.a.
    subprocess.run(
        [tools["ar"], "rcs", str(sysroot / "lib/libc.a"), str(obj_dir / "sjlj_c.o"), str(obj_dir / "sjlj_s.o")],
        check=True,
    )
    subprocess.run(
        [tools["ar"], "rcs", str(sysroot / "lib/libbuiltins.a"), str(obj_dir / "softfp.o")],
        check=True,
    )

    wasm_cc = _write_wasm_cc(sysroot, tools)
    stamp.write_text(digest + "\n")
    return {"sysroot": sysroot, "wasm_cc": wasm_cc, **tools}
