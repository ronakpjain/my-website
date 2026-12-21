#define _GNU_SOURCE
#include <errno.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

#include "libc.h"
#include "pthread_impl.h"

extern unsigned char __heap_base;
extern char **__environ;
extern char *__progname;
extern char *__progname_full;

__attribute__((__weak__)) extern int __main_argc_argv(int argc, char **argv);
__attribute__((__weak__)) extern int __main_void(void);
__attribute__((__weak__)) extern void __wasm_call_ctors(void);

/* Main thread control block referenced by arch/wasm32/pthread_arch.h. */
__attribute__((aligned(16)))
unsigned char __wasm_main_thread[sizeof(struct pthread) + 64];

/* Host imports provided by static/js/wasm-runtime.js. */
__attribute__((import_module("env"), import_name("syscall")))
extern long host_syscall(long n, long a, long b, long c, long d, long e, long f);

__attribute__((import_module("env"), import_name("proc_exit")))
extern void host_proc_exit(int code);

__attribute__((import_module("env"), import_name("get_startup")))
extern void host_get_startup(int *argc_out, char ***argv_out, char ***envp_out);

/* -------------------------------------------------------------------------- */
/* Linear memory backing for SYS_brk and anonymous SYS_mmap2                  */
/* -------------------------------------------------------------------------- */

#define WASM_PAGE_SIZE 65536u

static uintptr_t mem_brk = 0;
static uintptr_t mem_limit = 0;
static int brk_frozen = 0;

static void mem_init(void) {
    if (mem_brk != 0u) return;
    mem_brk = ((uintptr_t)&__heap_base + 4095u) & ~(uintptr_t)4095u;
    mem_limit = (uintptr_t)__builtin_wasm_memory_size(0) * WASM_PAGE_SIZE;
}

static int mem_ensure(uintptr_t end) {
    if (end <= mem_limit) return 0;
    const uintptr_t diff = end - mem_limit;
    const size_t pages = (size_t)((diff + WASM_PAGE_SIZE - 1u) / WASM_PAGE_SIZE);
    if (__builtin_wasm_memory_grow(0, pages) == (size_t)-1) {
        return -1;
    }
    mem_limit = (uintptr_t)__builtin_wasm_memory_size(0) * WASM_PAGE_SIZE;
    return 0;
}

static long sys_brk(uintptr_t req) {
    mem_init();
    if (req == 0u || brk_frozen || req < mem_brk) {
        return (long)mem_brk;
    }
    const uintptr_t aligned = (req + 15u) & ~(uintptr_t)15u;
    if (aligned < req || mem_ensure(aligned) != 0) {
        return (long)mem_brk;
    }
    mem_brk = aligned;
    return (long)mem_brk;
}

static long sys_mmap2(uintptr_t addr, size_t len, long prot, long flags, long fd, long pgoff) {
    (void)prot;
    (void)fd;
    (void)pgoff;
    if (len == 0u) return -EINVAL;
    if (!(flags & MAP_ANONYMOUS)) return -ENOSYS;
    if ((flags & MAP_FIXED) && addr != 0u) {
        memset((void *)addr, 0, len);
        return (long)addr;
    }
    mem_init();
    const uintptr_t start = (mem_brk + 4095u) & ~(uintptr_t)4095u;
    const size_t aligned_len = (len + 4095u) & ~(size_t)4095u;
    if (aligned_len < len || start + aligned_len < start) return -ENOMEM;
    if (mem_ensure(start + aligned_len) != 0) return -ENOMEM;
    mem_brk = start + aligned_len;
    brk_frozen = 1;
    memset((void *)start, 0, aligned_len);
    return (long)start;
}

/* -------------------------------------------------------------------------- */
/* Syscall dispatch                                                           */
/* -------------------------------------------------------------------------- */

long __wasm_syscall(long n, long a, long b, long c, long d, long e, long f) {
    switch (n) {
        case SYS_brk:
            return sys_brk((uintptr_t)a);
        case SYS_mmap2:
            return sys_mmap2((uintptr_t)a, (size_t)b, c, d, e, f);
        case SYS_munmap:
            return 0;
        case SYS_mremap:
            return -ENOMEM;
        case SYS_madvise:
        case SYS_mprotect:
            return 0;
        case SYS_exit:
        case SYS_exit_group:
            host_proc_exit((int)a);
            __builtin_trap();
        case SYS_set_tid_address:
        case SYS_gettid:
        case SYS_getpid:
        case SYS_getppid:
        case SYS_getpgid:
        case SYS_getsid:
            return 1;
        case SYS_getuid:
        case SYS_geteuid:
        case SYS_getgid:
        case SYS_getegid:
            return 1000;
        case SYS_setuid:
        case SYS_setgid:
        case SYS_setreuid:
        case SYS_setregid:
        case SYS_setpgid:
        case SYS_setsid:
        case SYS_rt_sigaction:
        case SYS_rt_sigprocmask:
        case SYS_sigaltstack:
        case SYS_set_robust_list:
        case SYS_tkill:
        case SYS_tgkill:
        case SYS_kill:
            return 0;
        case SYS_rt_sigpending:
            if (a != 0 && b > 0) memset((void *)a, 0, (size_t)b);
            return 0;
        case SYS_setitimer:
            if (c != 0) memset((void *)c, 0, 32);
            return 0;
        case SYS_getitimer:
            if (b != 0) memset((void *)b, 0, 32);
            return 0;
        case SYS_rt_sigsuspend:
            return -ENOSYS;
        case SYS_prlimit64: {
            if (d != 0) {
                uint64_t *old_lim = (uint64_t *)d;
                old_lim[0] = (uint64_t)-1;
                old_lim[1] = (uint64_t)-1;
            }
            return 0;
        }
        default:
            return host_syscall(n, a, b, c, d, e, f);
    }
}

/* Export malloc/free so the JS host can write argv/envp into Wasm memory. */
__attribute__((export_name("wasm_malloc")))
void *wasm_malloc(size_t n) {
    return malloc(n);
}

__attribute__((export_name("wasm_free")))
void wasm_free(void *p) {
    free(p);
}

/* -------------------------------------------------------------------------- */
/* Process entry point                                                        */
/* -------------------------------------------------------------------------- */

__attribute__((export_name("_start")))
void _start(void) {
    struct pthread *self = (struct pthread *)__wasm_main_thread;
    memset(self, 0, sizeof(*self));
    self->self = self;
    self->tid = 1;
    self->locale = &libc.global_locale;
    libc.page_size = 4096;

    int argc = 0;
    char **argv = NULL;
    char **envp = NULL;
    host_get_startup(&argc, &argv, &envp);

    static char *empty_list[1] = {NULL};
    static char default_prog[] = "wasm";
    static char *default_argv[2] = {default_prog, NULL};

    if (!argv || argc <= 0) {
        argc = 1;
        argv = default_argv;
    }
    if (!envp) {
        envp = empty_list;
    }

    __environ = envp;
    __progname_full = argv[0] ? argv[0] : default_prog;
    const char *slash = strrchr(__progname_full, '/');
    __progname = slash ? (char *)(slash + 1) : __progname_full;

    if (__wasm_call_ctors) {
        __wasm_call_ctors();
    }

    int rc = 0;
    if (&__main_argc_argv) {
        rc = __main_argc_argv(argc, argv);
    } else if (&__main_void) {
        rc = __main_void();
    }
    exit(rc);
}
