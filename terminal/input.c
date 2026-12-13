#include <emscripten.h>
#include <unistd.h>
#include <signal.h>
#include <errno.h>
#include <sys/stat.h>

// The browser has no POSIX process signals.
int sigsuspend(const sigset_t *mask) {
    errno = ENOSYS;
    return -1;
}

// Suspend the worker's Wasm stack until xterm submits a line.
EM_ASYNC_JS(int, next_line, (), {
    await Module.waitForInput();
    return 0;
});

ssize_t __real_read(int fd, void *buffer, size_t size);

ssize_t __wrap_read(int fd, void *buffer, size_t size) {
    // Only the terminal blocks. A redirected fd 0 (for example
    // `while read line; do ...; done < file`) must read the file instead.
    if (fd == STDIN_FILENO && size) {
        struct stat info;
        if (fstat(fd, &info) == 0 && S_ISCHR(info.st_mode) &&
            EM_ASM_INT({ return !Module.hasInput(); }))
            next_line();
    }
    return __real_read(fd, buffer, size);
}
