#include <stdlib.h>
#include <sys/xattr.h>
#include <time.h>
#include <unistd.h>

// Runs before main so Vim starts with TERM and HOME set.
__attribute__((constructor)) static void browser_env(void) {
    setenv("TERM", "xterm", 1);
    setenv("HOME", "/home/you", 1);
}

// configure probes for a system termcap library even though Vim contains
// its own xterm description. Leave HAVE_TGETENT unset to select the latter.
int tgetent(char *buf, const char *term) {
    (void)buf;
    (void)term;
    return 0;
}

int __wrap_isatty(int fd) { return fd >= 0 && fd <= 2; }

// Extended attributes are not available in the browser filesystem.
ssize_t getxattr(const char *path, const char *name, void *value, size_t size) {
    (void)path;
    (void)name;
    (void)value;
    (void)size;
    return -1;
}
ssize_t listxattr(const char *path, char *list, size_t size) {
    (void)path;
    (void)list;
    (void)size;
    return -1;
}
int setxattr(const char *path, const char *name, const void *value, size_t size,
             int flags) {
    (void)path;
    (void)name;
    (void)value;
    (void)size;
    (void)flags;
    return -1;
}
int removexattr(const char *path, const char *name) {
    (void)path;
    (void)name;
    return -1;
}

// The page owns the window dimensions, not Vim.
void term_set_winsize(int height, int width) {
    (void)height;
    (void)width;
}

__attribute__((import_module("env"), import_name("browser_cols")))
extern int host_browser_cols(void);

__attribute__((import_module("env"), import_name("browser_rows")))
extern int host_browser_rows(void);

__attribute__((import_module("env"), import_name("browser_wait")))
extern int host_browser_wait(int ms);

int browser_cols(void) { return host_browser_cols(); }
int browser_rows(void) { return host_browser_rows(); }
int browser_wait(int ms) { return host_browser_wait(ms); }
