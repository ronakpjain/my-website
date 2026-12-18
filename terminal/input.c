#include <errno.h>
#include <signal.h>
#include <sys/stat.h>
#include <unistd.h>

__attribute__((import_module("env"), import_name("browser_has_input")))
extern int browser_has_input(void);

__attribute__((import_module("env"), import_name("browser_wait_input")))
extern int browser_wait_input(void);

ssize_t __real_read(int fd, void *buffer, size_t size);

ssize_t __wrap_read(int fd, void *buffer, size_t size) {
    // Only the terminal blocks. A redirected fd 0 (for example
    // `while read line; do ...; done < file`) must read the file instead.
    if (fd == STDIN_FILENO && size) {
        struct stat info;
        if (fstat(fd, &info) == 0 && S_ISCHR(info.st_mode) && !browser_has_input()) {
            browser_wait_input();
        }
    }
    return __real_read(fd, buffer, size);
}
