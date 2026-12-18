(() => {
    const encoder = new TextEncoder();
    const decoder = new TextDecoder();

    // Linux generic (32-bit, time64) syscall numbers matching musl arch/wasm32.
    const SYS = {
        getcwd: 17,
        dup: 23,
        dup3: 24,
        fcntl64: 25,
        ioctl: 29,
        mkdirat: 34,
        unlinkat: 35,
        symlinkat: 36,
        linkat: 37,
        statfs64: 43,
        fstatfs64: 44,
        truncate64: 45,
        ftruncate64: 46,
        faccessat: 48,
        chdir: 49,
        fchdir: 50,
        fchmod: 52,
        fchmodat: 53,
        fchownat: 54,
        fchown: 55,
        openat: 56,
        close: 57,
        pipe2: 59,
        getdents64: 61,
        llseek: 62,
        read: 63,
        write: 64,
        readv: 65,
        writev: 66,
        pread64: 67,
        pwrite64: 68,
        readlinkat: 78,
        fsync: 82,
        fdatasync: 83,
        times: 153,
        uname: 160,
        umask: 166,
        fadvise64_64: 223,
        renameat2: 276,
        getrandom: 278,
        statx: 291,
        clock_gettime64: 403,
        clock_getres_time64: 406,
        clock_nanosleep_time64: 407,
        utimensat_time64: 412,
        pselect6_time64: 413,
        ppoll_time64: 414,
    };

    const ERRNO = {
        EPERM: 1,
        ENOENT: 2,
        EINTR: 4,
        EIO: 5,
        EBADF: 9,
        EAGAIN: 11,
        ENOMEM: 12,
        EACCES: 13,
        EFAULT: 14,
        EEXIST: 17,
        ENOTDIR: 20,
        EISDIR: 21,
        EINVAL: 22,
        EMFILE: 24,
        ENOTTY: 25,
        ESPIPE: 29,
        EPIPE: 32,
        ERANGE: 34,
        ENAMETOOLONG: 36,
        ENOSYS: 38,
        ENOTEMPTY: 39,
        ELOOP: 40,
    };

    const O_ACCMODE = 3;
    const O_WRONLY = 1;
    const O_RDWR = 2;
    const O_CREAT = 0o100;
    const O_EXCL = 0o200;
    const O_TRUNC = 0o1000;
    const O_APPEND = 0o2000;
    const O_DIRECTORY = 0o200000;
    const O_NOFOLLOW = 0o400000;
    const O_CLOEXEC = 0o2000000;

    const AT_FDCWD = -100;
    const AT_SYMLINK_NOFOLLOW = 0x100;
    const AT_REMOVEDIR = 0x200;
    const AT_EMPTY_PATH = 0x1000;

    const F_DUPFD = 0;
    const F_GETFD = 1;
    const F_SETFD = 2;
    const F_GETFL = 3;
    const F_SETFL = 4;
    const F_DUPFD_CLOEXEC = 1030;

    const S_IFMT = 0o170000;
    const S_IFCHR = 0o020000;
    const S_IFDIR = 0o040000;
    const S_IFREG = 0o100000;
    const S_IFLNK = 0o120000;
    const S_IFIFO = 0o010000;

    const DT_CHR = 2;
    const DT_DIR = 4;
    const DT_REG = 8;
    const DT_LNK = 10;

    const TCGETS = 0x5401;
    const TCSETS = 0x5402;
    const TCSETSW = 0x5403;
    const TCSETSF = 0x5404;
    const TIOCGPGRP = 0x540f;
    const TIOCSPGRP = 0x5410;
    const TIOCGWINSZ = 0x5413;
    const TIOCSWINSZ = 0x5414;
    const FIONREAD = 0x541b;

    class WasmExit extends Error {
        constructor(code) {
            super(`Wasm exited with code ${code}`);
            this.code = code | 0;
        }
    }

    function nowSecNsec() {
        const ms = Date.now();
        const sec = Math.floor(ms / 1000);
        const nsec = Math.floor((ms - sec * 1000) * 1e6);
        return [BigInt(sec), nsec];
    }

    class VFS {
        constructor() {
            this.nextIno = 1;
            this.root = this._makeDir(null, 0o755);
            this.root.parent = this.root;
            this.mkdirTree("/tmp");
            this.mkdirTree("/dev");
            this.mkdirTree("/home/you");
            this._addDevice("/dev", "null", "null");
            this._addDevice("/dev", "zero", "zero");
            this._addDevice("/dev", "tty", "tty");
        }

        _makeDir(parent, perms = 0o755) {
            const [sec, nsec] = nowSecNsec();
            const node = {
                type: "dir",
                ino: this.nextIno++,
                mode: S_IFDIR | (perms & 0o7777),
                nlink: 2,
                atimeSec: sec,
                atimeNsec: nsec,
                mtimeSec: sec,
                mtimeNsec: nsec,
                ctimeSec: sec,
                ctimeNsec: nsec,
                parent: parent || null,
                children: new Map(),
            };
            if (!node.parent) node.parent = node;
            return node;
        }

        _makeFile(data, perms = 0o644) {
            const [sec, nsec] = nowSecNsec();
            return {
                type: "file",
                ino: this.nextIno++,
                mode: S_IFREG | (perms & 0o7777),
                nlink: 1,
                atimeSec: sec,
                atimeNsec: nsec,
                mtimeSec: sec,
                mtimeNsec: nsec,
                ctimeSec: sec,
                ctimeNsec: nsec,
                data: data instanceof Uint8Array ? data : encoder.encode(String(data)),
            };
        }

        _makeSymlink(target) {
            const [sec, nsec] = nowSecNsec();
            return {
                type: "symlink",
                ino: this.nextIno++,
                mode: S_IFLNK | 0o777,
                nlink: 1,
                atimeSec: sec,
                atimeNsec: nsec,
                mtimeSec: sec,
                mtimeNsec: nsec,
                ctimeSec: sec,
                ctimeNsec: nsec,
                target,
            };
        }

        _addDevice(dirPath, name, dev) {
            const dir = this.lookup(this.root, dirPath).node;
            const [sec, nsec] = nowSecNsec();
            dir.children.set(name, {
                type: "chr",
                dev,
                ino: this.nextIno++,
                mode: S_IFCHR | 0o666,
                nlink: 1,
                atimeSec: sec,
                atimeNsec: nsec,
                mtimeSec: sec,
                mtimeNsec: nsec,
                ctimeSec: sec,
                ctimeNsec: nsec,
            });
        }

        touch(node) {
            const [sec, nsec] = nowSecNsec();
            node.mtimeSec = sec;
            node.mtimeNsec = nsec;
            node.ctimeSec = sec;
            node.ctimeNsec = nsec;
        }

        pathOf(dirNode) {
            if (dirNode === this.root) return "/";
            const parts = [];
            let cur = dirNode;
            while (cur && cur !== this.root) {
                const parent = cur.parent;
                if (!parent || parent === cur) break;
                let found = null;
                for (const [name, child] of parent.children) {
                    if (child === cur) {
                        found = name;
                        break;
                    }
                }
                if (found === null) break;
                parts.push(found);
                cur = parent;
            }
            return "/" + parts.reverse().join("/");
        }

        lookup(baseDir, rawPath, { followLast = true, depth = 0 } = {}) {
            if (depth > 40) return { err: ERRNO.ELOOP };
            if (!rawPath) return { err: ERRNO.ENOENT };
            const trailingSlash = rawPath.length > 1 && rawPath.endsWith("/");
            let cur = rawPath.startsWith("/") ? this.root : baseDir;
            if (!cur || cur.type !== "dir") return { err: ERRNO.ENOTDIR };
            const segments = rawPath.split("/").filter((s) => s.length > 0);
            for (let i = 0; i < segments.length; i++) {
                const seg = segments[i];
                const isLast = i === segments.length - 1;
                if (cur.type !== "dir") return { err: ERRNO.ENOTDIR };
                if (seg === ".") continue;
                if (seg === "..") {
                    cur = cur.parent || this.root;
                    continue;
                }
                const next = cur.children.get(seg);
                if (!next) return { err: ERRNO.ENOENT };
                if (next.type === "symlink" && (!isLast || followLast || trailingSlash)) {
                    const resolved = this.lookup(cur, next.target, {
                        followLast: true,
                        depth: depth + 1,
                    });
                    if (resolved.err) return resolved;
                    cur = resolved.node;
                } else {
                    cur = next;
                }
            }
            if (trailingSlash && cur.type !== "dir") return { err: ERRNO.ENOTDIR };
            return { node: cur };
        }

        lookupParent(baseDir, rawPath) {
            if (!rawPath) return { err: ERRNO.ENOENT };
            let trimmed = rawPath;
            while (trimmed.length > 1 && trimmed.endsWith("/")) {
                trimmed = trimmed.slice(0, -1);
            }
            if (trimmed === "/") return { parent: this.root, name: "" };
            const idx = trimmed.lastIndexOf("/");
            const parentPath = idx < 0 ? "." : idx === 0 ? "/" : trimmed.slice(0, idx);
            const name = idx < 0 ? trimmed : trimmed.slice(idx + 1);
            const res = this.lookup(baseDir, parentPath, { followLast: true });
            if (res.err) return res;
            if (res.node.type !== "dir") return { err: ERRNO.ENOTDIR };
            return { parent: res.node, name };
        }

        mkdirTree(path, perms = 0o755) {
            let cur = this.root;
            for (const seg of path.split("/").filter(Boolean)) {
                let next = cur.children.get(seg);
                if (!next) {
                    next = this._makeDir(cur, perms);
                    cur.children.set(seg, next);
                    cur.nlink++;
                } else if (next.type !== "dir") {
                    throw new Error(`Not a directory: ${path}`);
                }
                cur = next;
            }
            return cur;
        }

        writeFile(path, content, perms = 0o644) {
            const idx = path.lastIndexOf("/");
            const dirPath = idx <= 0 ? "/" : path.slice(0, idx);
            const name = idx < 0 ? path : path.slice(idx + 1);
            const dir = this.mkdirTree(dirPath);
            const bytes = content instanceof Uint8Array ? content : encoder.encode(String(content));
            const existing = dir.children.get(name);
            if (existing && existing.type === "file") {
                existing.data = bytes;
                this.touch(existing);
            } else {
                dir.children.set(name, this._makeFile(bytes, perms));
            }
            this.touch(dir);
        }

        readFile(path) {
            const res = this.lookup(this.root, path);
            if (res.err || res.node.type !== "file") {
                throw new Error(`Cannot read file: ${path}`);
            }
            return res.node.data;
        }

        readdir(path, baseDir = this.root) {
            const res = this.lookup(baseDir, path);
            if (res.err || res.node.type !== "dir") {
                throw new Error(`Not a directory: ${path}`);
            }
            return [".", "..", ...Array.from(res.node.children.keys()).sort()];
        }

        stat(path, baseDir = this.root) {
            const res = this.lookup(baseDir, path);
            if (res.err) throw new Error(`ENOENT: ${path}`);
            return { mode: res.node.mode, size: res.node.type === "file" ? res.node.data.length : 0 };
        }

        isDir(mode) {
            return (mode & S_IFMT) === S_IFDIR;
        }
    }

    async function runWasm(source, options = {}) {
        const vfs = options.vfs || new VFS();
        const cwdLookup = vfs.lookup(vfs.root, options.cwd || "/home/you");
        let cwdNode = cwdLookup.node && cwdLookup.node.type === "dir" ? cwdLookup.node : vfs.root;
        let umaskVal = 0o022;
        const argv = options.argv || ["wasm"];
        const envObj = options.env || {};
        const stdinFn = options.stdin || (() => null);
        const stdoutFn = options.stdout || (() => {});
        const stderrFn = options.stderr || (() => {});
        const getSize = options.getSize || (() => ({ cols: 80, rows: 24 }));

        const fds = new Map();
        const makeStdDesc = (stream) => ({
            kind: "tty",
            stream,
            flags: stream === "stdin" ? 0 : O_WRONLY,
            refcount: 1,
        });
        fds.set(0, { desc: makeStdDesc("stdin"), cloexec: false });
        fds.set(1, { desc: makeStdDesc("stdout"), cloexec: false });
        fds.set(2, { desc: makeStdDesc("stderr"), cloexec: false });

        function allocFd(desc, minFd = 0, cloexec = false) {
            let fd = minFd;
            while (fds.has(fd)) fd++;
            fds.set(fd, { desc, cloexec });
            return fd;
        }

        function getDirBase(dirfd) {
            if (dirfd === AT_FDCWD) return cwdNode;
            const entry = fds.get(dirfd);
            if (!entry || entry.desc.kind !== "node" || entry.desc.node.type !== "dir") {
                return null;
            }
            return entry.desc.node;
        }

        let memory = null;
        let exportsObj = null;

        const memU8 = () => new Uint8Array(memory.buffer);
        const memDV = () => new DataView(memory.buffer);

        function readCString(ptr) {
            if (!ptr) return "";
            const u8 = memU8();
            let end = ptr;
            while (u8[end] !== 0) end++;
            return decoder.decode(u8.subarray(ptr, end));
        }

        function writeCString(str) {
            const bytes = encoder.encode(str);
            const ptr = exportsObj.wasm_malloc(bytes.length + 1);
            const u8 = memU8();
            u8.set(bytes, ptr);
            u8[ptr + bytes.length] = 0;
            return ptr;
        }

        function writeStatx(ptr, node, isTty = false) {
            const u8 = memU8();
            const dv = memDV();
            u8.fill(0, ptr, ptr + 256);
            dv.setUint32(ptr + 0, 0x7ff, true); // stx_mask
            dv.setUint32(ptr + 4, 4096, true); // stx_blksize
            if (isTty) {
                dv.setUint32(ptr + 16, 1, true);
                dv.setUint32(ptr + 20, 1000, true);
                dv.setUint32(ptr + 24, 1000, true);
                dv.setUint16(ptr + 28, S_IFCHR | 0o666, true);
                dv.setBigUint64(ptr + 32, 1n, true);
                const [sec, nsec] = nowSecNsec();
                for (const off of [64, 80, 96, 112]) {
                    dv.setBigInt64(ptr + off, sec, true);
                    dv.setUint32(ptr + off + 8, nsec, true);
                }
                return;
            }
            const size =
                node.type === "file"
                    ? node.data.length
                    : node.type === "symlink"
                      ? encoder.encode(node.target).length
                      : 0;
            dv.setUint32(ptr + 16, node.nlink || 1, true);
            dv.setUint32(ptr + 20, 1000, true);
            dv.setUint32(ptr + 24, 1000, true);
            dv.setUint16(ptr + 28, node.mode & 0xffff, true);
            dv.setBigUint64(ptr + 32, BigInt(node.ino), true);
            dv.setBigUint64(ptr + 40, BigInt(size), true);
            dv.setBigUint64(ptr + 48, BigInt(Math.ceil(size / 512)), true);
            dv.setBigInt64(ptr + 64, node.atimeSec, true);
            dv.setUint32(ptr + 72, node.atimeNsec, true);
            dv.setBigInt64(ptr + 80, node.ctimeSec, true);
            dv.setUint32(ptr + 88, node.ctimeNsec, true);
            dv.setBigInt64(ptr + 96, node.ctimeSec, true);
            dv.setUint32(ptr + 104, node.ctimeNsec, true);
            dv.setBigInt64(ptr + 112, node.mtimeSec, true);
            dv.setUint32(ptr + 120, node.mtimeNsec, true);
            dv.setUint32(ptr + 136, 1, true); // stx_dev_major
            dv.setUint32(ptr + 140, 1, true); // stx_dev_minor
        }

        function writeBytesToDesc(desc, bytes) {
            if (desc.kind === "tty") {
                const fn = desc.stream === "stderr" ? stderrFn : stdoutFn;
                for (let i = 0; i < bytes.length; i++) fn(bytes[i]);
                return bytes.length;
            }
            if (desc.kind === "pipe") {
                for (let i = 0; i < bytes.length; i++) desc.pipe.buf.push(bytes[i]);
                return bytes.length;
            }
            const node = desc.node;
            if (node.type === "chr") {
                if (node.dev === "tty") {
                    for (let i = 0; i < bytes.length; i++) stdoutFn(bytes[i]);
                }
                return bytes.length;
            }
            if (node.type !== "file") return -ERRNO.EISDIR;
            const pos = desc.flags & O_APPEND ? node.data.length : desc.offset;
            const end = pos + bytes.length;
            if (end > node.data.length) {
                const grown = new Uint8Array(end);
                grown.set(node.data);
                node.data = grown;
            }
            node.data.set(bytes, pos);
            desc.offset = end;
            vfs.touch(node);
            return bytes.length;
        }

        function readBytesFromDesc(desc, dstPtr, count, explicitOffset = null) {
            const u8 = memU8();
            if (desc.kind === "tty") {
                let n = 0;
                while (n < count) {
                    const byte = stdinFn();
                    if (byte == null) break;
                    u8[dstPtr + n++] = byte & 0xff;
                    if (byte === 10) break;
                }
                return n;
            }
            if (desc.kind === "pipe") {
                const n = Math.min(count, desc.pipe.buf.length);
                for (let i = 0; i < n; i++) u8[dstPtr + i] = desc.pipe.buf.shift();
                return n;
            }
            const node = desc.node;
            if (node.type === "chr") {
                if (node.dev === "null") return 0;
                if (node.dev === "zero") {
                    u8.fill(0, dstPtr, dstPtr + count);
                    return count;
                }
                let n = 0;
                while (n < count) {
                    const byte = stdinFn();
                    if (byte == null) break;
                    u8[dstPtr + n++] = byte & 0xff;
                    if (byte === 10) break;
                }
                return n;
            }
            if (node.type !== "file") return -ERRNO.EISDIR;
            const pos = explicitOffset !== null ? explicitOffset : desc.offset;
            if (pos >= node.data.length) return 0;
            const n = Math.min(count, node.data.length - pos);
            u8.set(node.data.subarray(pos, pos + n), dstPtr);
            if (explicitOffset === null) desc.offset = pos + n;
            return n;
        }

        function handleSyscall(n, a, b, c, d, e, f) {
            switch (n) {
                case SYS.getcwd: {
                    const str = vfs.pathOf(cwdNode);
                    const bytes = encoder.encode(str);
                    if (bytes.length + 1 > b) return -ERRNO.ERANGE;
                    const u8 = memU8();
                    u8.set(bytes, a);
                    u8[a + bytes.length] = 0;
                    return bytes.length + 1;
                }
                case SYS.chdir: {
                    const path = readCString(a);
                    const res = vfs.lookup(cwdNode, path);
                    if (res.err) return -res.err;
                    if (res.node.type !== "dir") return -ERRNO.ENOTDIR;
                    cwdNode = res.node;
                    return 0;
                }
                case SYS.fchdir: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    if (entry.desc.kind !== "node" || entry.desc.node.type !== "dir") {
                        return -ERRNO.ENOTDIR;
                    }
                    cwdNode = entry.desc.node;
                    return 0;
                }
                case SYS.openat: {
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const path = readCString(b);
                    const flags = c;
                    const mode = d;
                    const follow = (flags & O_NOFOLLOW) === 0;
                    let res = vfs.lookup(base, path, { followLast: follow });
                    if (res.err) {
                        if (res.err === ERRNO.ENOENT && (flags & O_CREAT)) {
                            const parentRes = vfs.lookupParent(base, path);
                            if (parentRes.err) return -parentRes.err;
                            if (!parentRes.name || parentRes.name === "." || parentRes.name === "..") {
                                return -ERRNO.EISDIR;
                            }
                            const node = vfs._makeFile(new Uint8Array(0), mode & ~umaskVal);
                            parentRes.parent.children.set(parentRes.name, node);
                            vfs.touch(parentRes.parent);
                            res = { node };
                        } else {
                            return -res.err;
                        }
                    } else {
                        if ((flags & O_CREAT) && (flags & O_EXCL)) return -ERRNO.EEXIST;
                        if (res.node.type === "symlink" && !follow) return -ERRNO.ELOOP;
                        if ((flags & O_DIRECTORY) && res.node.type !== "dir") return -ERRNO.ENOTDIR;
                        if (res.node.type === "dir" && ((flags & O_ACCMODE) !== 0 || (flags & O_TRUNC))) {
                            return -ERRNO.EISDIR;
                        }
                        if ((flags & O_TRUNC) && res.node.type === "file") {
                            res.node.data = new Uint8Array(0);
                            vfs.touch(res.node);
                        }
                    }
                    const desc = {
                        kind: "node",
                        node: res.node,
                        offset: 0,
                        flags,
                        refcount: 1,
                        dirIndex: 0,
                    };
                    return allocFd(desc, 0, Boolean(flags & O_CLOEXEC));
                }
                case SYS.close: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    fds.delete(a);
                    entry.desc.refcount--;
                    return 0;
                }
                case SYS.dup: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    entry.desc.refcount++;
                    return allocFd(entry.desc, 0, false);
                }
                case SYS.dup3: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    if (a === b) return -ERRNO.EINVAL;
                    if (fds.has(b)) {
                        fds.get(b).desc.refcount--;
                        fds.delete(b);
                    }
                    entry.desc.refcount++;
                    fds.set(b, { desc: entry.desc, cloexec: Boolean(c & O_CLOEXEC) });
                    return b;
                }
                case SYS.fcntl64: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    switch (b) {
                        case F_DUPFD:
                        case F_DUPFD_CLOEXEC:
                            entry.desc.refcount++;
                            return allocFd(entry.desc, c, b === F_DUPFD_CLOEXEC);
                        case F_GETFD:
                            return entry.cloexec ? 1 : 0;
                        case F_SETFD:
                            entry.cloexec = Boolean(c & 1);
                            return 0;
                        case F_GETFL:
                            return entry.desc.flags;
                        case F_SETFL:
                            entry.desc.flags = (entry.desc.flags & O_ACCMODE) | (c & ~O_ACCMODE);
                            return 0;
                        default:
                            return 0;
                    }
                }
                case SYS.read: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    return readBytesFromDesc(entry.desc, b, c >>> 0);
                }
                case SYS.pread64: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const off = Number((BigInt(e >>> 0) << 32n) | BigInt(d >>> 0));
                    return readBytesFromDesc(entry.desc, b, c >>> 0, off);
                }
                case SYS.write: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const slice = memU8().subarray(b, b + (c >>> 0));
                    return writeBytesToDesc(entry.desc, slice);
                }
                case SYS.pwrite64: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const off = Number((BigInt(e >>> 0) << 32n) | BigInt(d >>> 0));
                    const saved = entry.desc.offset;
                    entry.desc.offset = off;
                    const ret = writeBytesToDesc(entry.desc, memU8().subarray(b, b + (c >>> 0)));
                    entry.desc.offset = saved;
                    return ret;
                }
                case SYS.readv: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const dv = memDV();
                    let total = 0;
                    for (let i = 0; i < c; i++) {
                        const base = dv.getUint32(b + i * 8, true);
                        const len = dv.getUint32(b + i * 8 + 4, true);
                        if (!len) continue;
                        const r = readBytesFromDesc(entry.desc, base, len);
                        if (r < 0) return total > 0 ? total : r;
                        total += r;
                        if (r < len) break;
                    }
                    return total;
                }
                case SYS.writev: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const dv = memDV();
                    let total = 0;
                    for (let i = 0; i < c; i++) {
                        const base = dv.getUint32(b + i * 8, true);
                        const len = dv.getUint32(b + i * 8 + 4, true);
                        if (!len) continue;
                        const r = writeBytesToDesc(entry.desc, memU8().subarray(base, base + len));
                        if (r < 0) return total > 0 ? total : r;
                        total += r;
                    }
                    return total;
                }
                case SYS.llseek: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const desc = entry.desc;
                    if (desc.kind !== "node" || (desc.node.type !== "file" && desc.node.type !== "dir")) {
                        return -ERRNO.ESPIPE;
                    }
                    const off = Number((BigInt(b) << 32n) | BigInt(c >>> 0));
                    const size = desc.node.type === "file" ? desc.node.data.length : 0;
                    let next;
                    if (e === 0) next = off;
                    else if (e === 1) next = desc.offset + off;
                    else if (e === 2) next = size + off;
                    else return -ERRNO.EINVAL;
                    if (next < 0) return -ERRNO.EINVAL;
                    desc.offset = next;
                    if (desc.node.type === "dir" && next === 0) desc.dirIndex = 0;
                    memDV().setBigInt64(d, BigInt(next), true);
                    return 0;
                }
                case SYS.statx: {
                    const path = readCString(b);
                    const flags = c;
                    if ((flags & AT_EMPTY_PATH) && path === "") {
                        const entry = fds.get(a);
                        if (!entry) return -ERRNO.EBADF;
                        if (entry.desc.kind === "tty") {
                            writeStatx(e, null, true);
                            return 0;
                        }
                        if (entry.desc.kind === "pipe") {
                            writeStatx(e, {
                                type: "chr",
                                ino: 2,
                                mode: S_IFIFO | 0o600,
                                nlink: 1,
                                atimeSec: 0n,
                                atimeNsec: 0,
                                mtimeSec: 0n,
                                mtimeNsec: 0,
                                ctimeSec: 0n,
                                ctimeNsec: 0,
                            });
                            return 0;
                        }
                        writeStatx(e, entry.desc.node, false);
                        return 0;
                    }
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const res = vfs.lookup(base, path, {
                        followLast: (flags & AT_SYMLINK_NOFOLLOW) === 0,
                    });
                    if (res.err) return -res.err;
                    writeStatx(e, res.node, false);
                    return 0;
                }
                case SYS.getdents64: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const desc = entry.desc;
                    if (desc.kind !== "node" || desc.node.type !== "dir") return -ERRNO.ENOTDIR;
                    const entries = [
                        [".", desc.node],
                        ["..", desc.node.parent || desc.node],
                        ...Array.from(desc.node.children.entries()),
                    ];
                    const u8 = memU8();
                    const dv = memDV();
                    let written = 0;
                    while (desc.dirIndex < entries.length) {
                        const [name, child] = entries[desc.dirIndex];
                        const nameBytes = encoder.encode(name);
                        const reclen = (19 + nameBytes.length + 1 + 7) & ~7;
                        if (written + reclen > (c >>> 0)) {
                            if (written === 0) return -ERRNO.EINVAL;
                            break;
                        }
                        const pos = b + written;
                        dv.setBigUint64(pos, BigInt(child.ino), true);
                        dv.setBigInt64(pos + 8, BigInt(desc.dirIndex + 1), true);
                        dv.setUint16(pos + 16, reclen, true);
                        const dtype =
                            child.type === "dir"
                                ? DT_DIR
                                : child.type === "symlink"
                                  ? DT_LNK
                                  : child.type === "chr"
                                    ? DT_CHR
                                    : DT_REG;
                        u8[pos + 18] = dtype;
                        u8.set(nameBytes, pos + 19);
                        u8.fill(0, pos + 19 + nameBytes.length, pos + reclen);
                        written += reclen;
                        desc.dirIndex++;
                    }
                    return written;
                }
                case SYS.mkdirat: {
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const path = readCString(b);
                    const parentRes = vfs.lookupParent(base, path);
                    if (parentRes.err) return -parentRes.err;
                    if (!parentRes.name || parentRes.parent.children.has(parentRes.name)) {
                        return -ERRNO.EEXIST;
                    }
                    const dir = vfs._makeDir(parentRes.parent, c & ~umaskVal);
                    parentRes.parent.children.set(parentRes.name, dir);
                    parentRes.parent.nlink++;
                    vfs.touch(parentRes.parent);
                    return 0;
                }
                case SYS.unlinkat: {
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const path = readCString(b);
                    const parentRes = vfs.lookupParent(base, path);
                    if (parentRes.err) return -parentRes.err;
                    if (!parentRes.name || parentRes.name === "." || parentRes.name === "..") {
                        return -ERRNO.EINVAL;
                    }
                    const target = parentRes.parent.children.get(parentRes.name);
                    if (!target) return -ERRNO.ENOENT;
                    if (c & AT_REMOVEDIR) {
                        if (target.type !== "dir") return -ERRNO.ENOTDIR;
                        if (target.children.size > 0) return -ERRNO.ENOTEMPTY;
                        parentRes.parent.nlink--;
                    } else if (target.type === "dir") {
                        return -ERRNO.EISDIR;
                    }
                    parentRes.parent.children.delete(parentRes.name);
                    target.nlink--;
                    vfs.touch(parentRes.parent);
                    return 0;
                }
                case SYS.renameat2: {
                    const oldBase = getDirBase(a);
                    const newBase = getDirBase(c);
                    if (!oldBase || !newBase) return -ERRNO.EBADF;
                    const oldP = vfs.lookupParent(oldBase, readCString(b));
                    if (oldP.err) return -oldP.err;
                    const newP = vfs.lookupParent(newBase, readCString(d));
                    if (newP.err) return -newP.err;
                    const node = oldP.parent.children.get(oldP.name);
                    if (!node) return -ERRNO.ENOENT;
                    const existing = newP.parent.children.get(newP.name);
                    if (existing && existing.type === "dir" && existing.children.size > 0) {
                        return -ERRNO.ENOTEMPTY;
                    }
                    oldP.parent.children.delete(oldP.name);
                    newP.parent.children.set(newP.name, node);
                    if (node.type === "dir") node.parent = newP.parent;
                    vfs.touch(oldP.parent);
                    vfs.touch(newP.parent);
                    return 0;
                }
                case SYS.symlinkat: {
                    const target = readCString(a);
                    const base = getDirBase(b);
                    if (!base) return -ERRNO.EBADF;
                    const parentRes = vfs.lookupParent(base, readCString(c));
                    if (parentRes.err) return -parentRes.err;
                    if (parentRes.parent.children.has(parentRes.name)) return -ERRNO.EEXIST;
                    parentRes.parent.children.set(parentRes.name, vfs._makeSymlink(target));
                    vfs.touch(parentRes.parent);
                    return 0;
                }
                case SYS.linkat: {
                    const oldBase = getDirBase(a);
                    const newBase = getDirBase(c);
                    if (!oldBase || !newBase) return -ERRNO.EBADF;
                    const res = vfs.lookup(oldBase, readCString(b), { followLast: false });
                    if (res.err) return -res.err;
                    if (res.node.type === "dir") return -ERRNO.EPERM;
                    const newP = vfs.lookupParent(newBase, readCString(d));
                    if (newP.err) return -newP.err;
                    if (newP.parent.children.has(newP.name)) return -ERRNO.EEXIST;
                    newP.parent.children.set(newP.name, res.node);
                    res.node.nlink++;
                    return 0;
                }
                case SYS.readlinkat: {
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const res = vfs.lookup(base, readCString(b), { followLast: false });
                    if (res.err) return -res.err;
                    if (res.node.type !== "symlink") return -ERRNO.EINVAL;
                    const bytes = encoder.encode(res.node.target);
                    const len = Math.min(bytes.length, d >>> 0);
                    memU8().set(bytes.subarray(0, len), c);
                    return len;
                }
                case SYS.faccessat: {
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const res = vfs.lookup(base, readCString(b));
                    return res.err ? -res.err : 0;
                }
                case SYS.truncate64: {
                    const res = vfs.lookup(cwdNode, readCString(a));
                    if (res.err) return -res.err;
                    if (res.node.type !== "file") return -ERRNO.EISDIR;
                    const len = Number((BigInt(d >>> 0) << 32n) | BigInt(c >>> 0));
                    const next = new Uint8Array(len);
                    next.set(res.node.data.subarray(0, Math.min(len, res.node.data.length)));
                    res.node.data = next;
                    vfs.touch(res.node);
                    return 0;
                }
                case SYS.ftruncate64: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    if (entry.desc.kind !== "node" || entry.desc.node.type !== "file") {
                        return -ERRNO.EINVAL;
                    }
                    const len = Number((BigInt(d >>> 0) << 32n) | BigInt(c >>> 0));
                    const node = entry.desc.node;
                    const next = new Uint8Array(len);
                    next.set(node.data.subarray(0, Math.min(len, node.data.length)));
                    node.data = next;
                    vfs.touch(node);
                    return 0;
                }
                case SYS.fchmod: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    if (entry.desc.kind === "node") {
                        entry.desc.node.mode = (entry.desc.node.mode & S_IFMT) | (b & 0o7777);
                    }
                    return 0;
                }
                case SYS.fchmodat: {
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const res = vfs.lookup(base, readCString(b));
                    if (res.err) return -res.err;
                    res.node.mode = (res.node.mode & S_IFMT) | (c & 0o7777);
                    return 0;
                }
                case SYS.fchown:
                case SYS.fchownat:
                case SYS.fsync:
                case SYS.fdatasync:
                case SYS.fadvise64_64:
                    return 0;
                case SYS.utimensat_time64: {
                    const base = getDirBase(a);
                    if (!base) return -ERRNO.EBADF;
                    const path = b ? readCString(b) : "";
                    const node = path ? vfs.lookup(base, path).node : fds.get(a)?.desc?.node;
                    if (!node) return -ERRNO.ENOENT;
                    vfs.touch(node);
                    return 0;
                }
                case SYS.pipe2: {
                    const pipe = { buf: [] };
                    const rfd = allocFd(
                        { kind: "pipe", pipe, flags: 0, refcount: 1 },
                        0,
                        Boolean(b & O_CLOEXEC),
                    );
                    const wfd = allocFd(
                        { kind: "pipe", pipe, flags: O_WRONLY, refcount: 1 },
                        0,
                        Boolean(b & O_CLOEXEC),
                    );
                    const dv = memDV();
                    dv.setInt32(a, rfd, true);
                    dv.setInt32(a + 4, wfd, true);
                    return 0;
                }
                case SYS.ioctl: {
                    const entry = fds.get(a);
                    if (!entry) return -ERRNO.EBADF;
                    const isTty =
                        entry.desc.kind === "tty" ||
                        (entry.desc.kind === "node" &&
                            entry.desc.node.type === "chr" &&
                            entry.desc.node.dev === "tty");
                    if (!isTty) return -ERRNO.ENOTTY;
                    const req = b >>> 0;
                    if (req === TIOCGWINSZ) {
                        const { cols, rows } = getSize();
                        const dv = memDV();
                        dv.setUint16(c, rows, true);
                        dv.setUint16(c + 2, cols, true);
                        dv.setUint16(c + 4, 0, true);
                        dv.setUint16(c + 6, 0, true);
                        return 0;
                    }
                    if (req === TCGETS) {
                        memU8().fill(0, c, c + 36);
                        return 0;
                    }
                    if (req === TCSETS || req === TCSETSW || req === TCSETSF || req === TIOCSWINSZ || req === TIOCSPGRP) {
                        return 0;
                    }
                    if (req === TIOCGPGRP) {
                        memDV().setInt32(c, 1, true);
                        return 0;
                    }
                    if (req === FIONREAD) {
                        memDV().setInt32(c, 0, true);
                        return 0;
                    }
                    return -ERRNO.ENOTTY;
                }
                case SYS.umask: {
                    const prev = umaskVal;
                    umaskVal = a & 0o777;
                    return prev;
                }
                case SYS.uname: {
                    const u8 = memU8();
                    u8.fill(0, a, a + 65 * 6);
                    const fields = ["WebAssembly", "Olympus", "1.0", "wasm32", "wasm32", ""];
                    for (let i = 0; i < fields.length; i++) {
                        u8.set(encoder.encode(fields[i]), a + i * 65);
                    }
                    return 0;
                }
                case SYS.clock_gettime64: {
                    const dv = memDV();
                    if (a === 1 || a === 4 || a === 6) {
                        // CLOCK_MONOTONIC
                        const ms = performance.now();
                        const sec = Math.floor(ms / 1000);
                        const nsec = Math.floor((ms - sec * 1000) * 1e6);
                        dv.setBigInt64(b, BigInt(sec), true);
                        dv.setInt32(b + 8, nsec, true);
                        dv.setInt32(b + 12, 0, true);
                    } else {
                        const [sec, nsec] = nowSecNsec();
                        dv.setBigInt64(b, sec, true);
                        dv.setInt32(b + 8, nsec, true);
                        dv.setInt32(b + 12, 0, true);
                    }
                    return 0;
                }
                case SYS.clock_getres_time64: {
                    if (b) {
                        const dv = memDV();
                        dv.setBigInt64(b, 0n, true);
                        dv.setInt32(b + 8, 1000000, true);
                        dv.setInt32(b + 12, 0, true);
                    }
                    return 0;
                }
                case SYS.clock_nanosleep_time64:
                    return 0;
                case SYS.times: {
                    if (a) memU8().fill(0, a, a + 16);
                    return Math.floor(performance.now() / 10) | 0;
                }
                case SYS.getrandom: {
                    const u8 = memU8();
                    const slice = u8.subarray(a, a + (b >>> 0));
                    if (typeof crypto !== "undefined" && crypto.getRandomValues) {
                        crypto.getRandomValues(slice);
                    } else {
                        for (let i = 0; i < slice.length; i++) slice[i] = (Math.random() * 256) | 0;
                    }
                    return slice.length;
                }
                case SYS.ppoll_time64:
                case SYS.pselect6_time64:
                    return 0;
                case SYS.statfs64:
                case SYS.fstatfs64: {
                    const ptr = n === SYS.statfs64 ? c : c;
                    memU8().fill(0, ptr, ptr + 120);
                    return 0;
                }
                default:
                    return -ERRNO.ENOSYS;
            }
        }

        const extraImports = options.imports || {};
        const suspendingSet = new Set(options.suspending || []);
        const envImports = {
            syscall: handleSyscall,
            proc_exit(code) {
                throw new WasmExit(code);
            },
            get_startup(argcPtr, argvPtr, envpPtr) {
                const dv = memDV();
                const argvArray = exportsObj.wasm_malloc((argv.length + 1) * 4);
                for (let i = 0; i < argv.length; i++) {
                    const strPtr = writeCString(argv[i]);
                    memDV().setUint32(argvArray + i * 4, strPtr, true);
                }
                memDV().setUint32(argvArray + argv.length * 4, 0, true);

                const envPairs = Object.entries(envObj).map(([k, v]) => `${k}=${v}`);
                const envpArray = exportsObj.wasm_malloc((envPairs.length + 1) * 4);
                for (let i = 0; i < envPairs.length; i++) {
                    const strPtr = writeCString(envPairs[i]);
                    memDV().setUint32(envpArray + i * 4, strPtr, true);
                }
                memDV().setUint32(envpArray + envPairs.length * 4, 0, true);

                memDV().setInt32(argcPtr, argv.length, true);
                memDV().setUint32(argvPtr, argvArray, true);
                memDV().setUint32(envpPtr, envpArray, true);
            },
        };

        const proc = {
            vfs,
            get cwd() {
                return vfs.pathOf(cwdNode);
            },
            get cwdNode() {
                return cwdNode;
            },
            setCwd(path) {
                const res = vfs.lookup(vfs.root, path);
                if (res.node && res.node.type === "dir") cwdNode = res.node;
            },
            readCString,
        };

        for (const [name, fn] of Object.entries(extraImports)) {
            const bound = (...args) => fn(proc, ...args);
            envImports[name] = suspendingSet.has(name)
                ? new WebAssembly.Suspending(bound)
                : bound;
        }

        const mod =
            source instanceof WebAssembly.Module
                ? source
                : await WebAssembly.compile(source);
        const instance = await WebAssembly.instantiate(mod, { env: envImports });
        exportsObj = instance.exports;
        memory = exportsObj.memory;

        if (options.onReady) options.onReady(proc);

        const start =
            typeof WebAssembly.promising === "function"
                ? WebAssembly.promising(exportsObj._start)
                : async () => exportsObj._start();

        try {
            await start();
            return 0;
        } catch (err) {
            if (err instanceof WasmExit) return err.code;
            throw err;
        }
    }

    const api = { VFS, runWasm, WasmExit };
    if (typeof globalThis !== "undefined") globalThis.WasmRuntime = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
