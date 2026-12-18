#include <stdint.h>

struct wasm_jmp_buf {
    void *func_invocation_id;
    uint32_t label;
};

struct wasm_longjmp_args {
    void *env;
    int val;
};

static struct wasm_longjmp_args longjmp_payload;

extern void __wasm_throw_longjmp(void *payload);

void __wasm_setjmp(void *env, uint32_t label, void *func_invocation_id) {
    struct wasm_jmp_buf *jb = (struct wasm_jmp_buf *)env;
    jb->func_invocation_id = func_invocation_id;
    jb->label = label;
}

uint32_t __wasm_setjmp_test(void *env, void *func_invocation_id) {
    struct wasm_jmp_buf *jb = (struct wasm_jmp_buf *)env;
    if (jb->func_invocation_id == func_invocation_id) {
        return jb->label;
    }
    return 0;
}

void __wasm_longjmp(void *env, int val) {
    longjmp_payload.env = env;
    longjmp_payload.val = val ? val : 1;
    __wasm_throw_longjmp(&longjmp_payload);
    __builtin_unreachable();
}

void longjmp(void *env, int val) { __wasm_longjmp(env, val); }
void _longjmp(void *env, int val) { __wasm_longjmp(env, val); }
void siglongjmp(void *env, int val) { __wasm_longjmp(env, val); }
