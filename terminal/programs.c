#include <emscripten.h>

EM_ASYNC_JS(int, run_editor, (const char *filename), {
    return await Module.edit(filename ? UTF8ToString(filename) : null);
});

static int bin_vim(char *name, char **args, Options ops, int func) {
    return run_editor(*args ? unmeta(*args) : NULL);
}

static int bin_mandelbrot(char *name, char **args, Options ops, int func) {
    char *end;
    double zoom = *args ? strtod(*args, &end) : 1;
    if ((*args && *end) || !(zoom >= 1 && zoom <= 1000)) {
        zwarnnam(name, "zoom must be between 1 and 1000");
        return 1;
    }
    unsigned width = EM_ASM_INT({ return Math.max(1, Math.min(160, Module.cols - 1)); });
    unsigned height = EM_ASM_INT({ return Math.max(1, Math.min(60, Module.rows - 3)); });
    if (height > width * 0.38) height = ceil(width * 0.38);
    if (width > height * 2.8) width = ceil(height * 2.8);
    double step = 3.2 / (width * zoom);
    for (unsigned row = 0; row < height; row++) {
        double cy = (row + 0.5 - height / 2.0) * step * 2;
        int inside = 0;
        fputs("\033[34m", stdout);
        for (unsigned col = 0; col < width; col++) {
            double cx = -0.75 + (col + 0.5 - width / 2.0) * step;
            double x = 0, y = 0;
            unsigned i = 0;
            while (x*x + y*y <= 4 && i < 128) {
                double next = x*x - y*y + cx;
                y = 2*x*y + cy;
                x = next;
                i++;
            }
            if (inside != (i == 128)) {
                inside = !inside;
                fputs(inside ? "\033[38;2;250;179;135m" : "\033[34m", stdout);
            }
            putchar(inside ? '@' : " .:-=+*#%"[(i - 1) % 9]);
        }
        puts("\033[0m");
    }
    return 0;
}

static int bin_factor(char *name, char **args, Options ops, int func) {
    char *end;
    double value = strtod(*args, &end);
    if (*end || !(value >= 2 && value <= 4294967295.) || value != floor(value)) {
        zwarnnam(name, "expected an integer from 2 to 4294967295");
        return 1;
    }
    unsigned n = value;
    printf("%u = \033[36m", n);
    for (unsigned d = 2; d <= n / d; d++) {
        while (n % d == 0) {
            printf("%u × ", d);
            n /= d;
        }
    }
    printf("%u\033[0m\n", n);
    return 0;
}
