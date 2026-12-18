extern unsigned char __wasm_main_thread[];

static inline uintptr_t __get_tp(void)
{
	return (uintptr_t)__wasm_main_thread;
}

#define MC_PC __gregs[0]
