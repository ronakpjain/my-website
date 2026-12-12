#include <emscripten.h>
#include <stdlib.h>
#include <unistd.h>

// Runs before main, after Emscripten has built environ. Module.ENV assignments
// in preRun are too late: Vim would start with no TERM and empty t_* strings.
__attribute__((constructor)) static void browser_env(void) {
    setenv("TERM", "xterm", 1);
    setenv("HOME", "/home/you", 1);
}

// configure probes for a system termcap library even though Vim contains
// its own xterm description. Leave HAVE_TGETENT unset to select the latter.
int tgetent(char *buf, const char *term) { return 0; }

int __wrap_isatty(int fd) { return fd >= 0 && fd <= 2; }
// The page owns the window dimensions, not Vim.
void term_set_winsize(int height, int width) {}
EM_JS(int, browser_cols, (), { return Module.cols; });
EM_JS(int, browser_rows, (), { return Module.rows; });

EM_ASYNC_JS(int, browser_wait, (int ms), {
    return await Module.waitForKeys(ms);
});
