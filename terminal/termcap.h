// xterm handles display and line editing; Zsh does not need a termcap database.
static inline int tgetent(char *buf, const char *term) { return 0; }
static inline int tgetflag(const char *name) { return 0; }
static inline int tgetnum(const char *name) { return -1; }
static inline char *tgetstr(const char *name, char **area) { return 0; }
static inline char *tgoto(const char *cap, int col, int row) { return 0; }
static inline int tputs(const char *s, int n, int (*put)(int)) { return 0; }
