/*
 * Minimal compiler-rt builtins for wasm32:
 * - 128-bit integer helpers (__multi3, __udivti3, __umodti3, __divti3, __modti3,
 *   __ashlti3, __lshrti3, __ashrti3)
 * - IEEE-754 binary128 (long double / fp128) conversions, comparisons, and
 *   arithmetic used by musl's printf/strtod/libm.
 */
#include <stdint.h>

typedef unsigned __int128 u128;
typedef __int128 i128;

typedef union {
    long double f;
    u128 u;
    struct {
        uint64_t lo;
        uint64_t hi;
    } w;
} tf_bits;

typedef union {
    double f;
    uint64_t u;
} df_bits;

typedef union {
    float f;
    uint32_t u;
} sf_bits;

#define TF_SIGN_MASK ((u128)1 << 127)
#define TF_EXP_MASK  ((u128)0x7fff << 112)
#define TF_FRAC_MASK (((u128)1 << 112) - 1)
#define TF_IMP_BIT   ((u128)1 << 112)
#define TF_QNAN      (((u128)0x7fff8 << 108))
#define TF_INF       ((u128)0x7fff << 112)
#define TF_BIAS      16383

/* -------------------------------------------------------------------------- */
/* 128-bit integer helpers (implemented using 64-bit arithmetic only)         */
/* -------------------------------------------------------------------------- */

static u128 u128_from_hl(uint64_t hi, uint64_t lo) {
    return ((u128)hi << 64) | (u128)lo;
}

static uint64_t u128_lo(u128 x) { return (uint64_t)x; }
static uint64_t u128_hi(u128 x) { return (uint64_t)(x >> 64); }

u128 __ashlti3(u128 a, int b) {
    uint64_t lo = u128_lo(a), hi = u128_hi(a);
    b &= 127;
    if (b == 0) return a;
    if (b >= 64) return u128_from_hl(lo << (b - 64), 0);
    return u128_from_hl((hi << b) | (lo >> (64 - b)), lo << b);
}

u128 __lshrti3(u128 a, int b) {
    uint64_t lo = u128_lo(a), hi = u128_hi(a);
    b &= 127;
    if (b == 0) return a;
    if (b >= 64) return u128_from_hl(0, hi >> (b - 64));
    return u128_from_hl(hi >> b, (lo >> b) | (hi << (64 - b)));
}

i128 __ashrti3(i128 a, int b) {
    uint64_t lo = (uint64_t)a;
    int64_t hi = (int64_t)((u128)a >> 64);
    b &= 127;
    if (b == 0) return a;
    if (b >= 64) return (i128)u128_from_hl((uint64_t)(hi >> 63), (uint64_t)(hi >> (b - 64)));
    return (i128)u128_from_hl((uint64_t)(hi >> b), (lo >> b) | ((uint64_t)hi << (64 - b)));
}

static u128 mul64x64(uint64_t a, uint64_t b) {
    uint64_t a0 = (uint32_t)a, a1 = a >> 32;
    uint64_t b0 = (uint32_t)b, b1 = b >> 32;
    uint64_t p00 = a0 * b0;
    uint64_t p01 = a0 * b1;
    uint64_t p10 = a1 * b0;
    uint64_t p11 = a1 * b1;
    uint64_t mid = (p00 >> 32) + (uint32_t)p01 + (uint32_t)p10;
    uint64_t lo = (p00 & 0xffffffffULL) | (mid << 32);
    uint64_t hi = p11 + (p01 >> 32) + (p10 >> 32) + (mid >> 32);
    return u128_from_hl(hi, lo);
}

u128 __multi3(u128 a, u128 b) {
    uint64_t alo = u128_lo(a), ahi = u128_hi(a);
    uint64_t blo = u128_lo(b), bhi = u128_hi(b);
    u128 p = mul64x64(alo, blo);
    uint64_t hi = u128_hi(p) + alo * bhi + ahi * blo;
    return u128_from_hl(hi, u128_lo(p));
}

static int clz128(u128 x) {
    uint64_t hi = u128_hi(x);
    if (hi != 0) return __builtin_clzll(hi);
    uint64_t lo = u128_lo(x);
    if (lo != 0) return 64 + __builtin_clzll(lo);
    return 128;
}

static u128 udivmod128(u128 n, u128 d, u128 *rem) {
    if (d == 0) __builtin_trap();
    if (n < d) {
        if (rem) *rem = n;
        return 0;
    }
    int shift = clz128(d) - clz128(n);
    d = __ashlti3(d, shift);
    u128 q = 0;
    for (int i = 0; i <= shift; i++) {
        q = __ashlti3(q, 1);
        if (n >= d) {
            n -= d;
            q |= 1;
        }
        d = __lshrti3(d, 1);
    }
    if (rem) *rem = n;
    return q;
}

u128 __udivti3(u128 n, u128 d) { return udivmod128(n, d, 0); }
u128 __umodti3(u128 n, u128 d) {
    u128 r = 0;
    udivmod128(n, d, &r);
    return r;
}

i128 __divti3(i128 a, i128 b) {
    int neg = (a < 0) ^ (b < 0);
    u128 ua = a < 0 ? -(u128)a : (u128)a;
    u128 ub = b < 0 ? -(u128)b : (u128)b;
    u128 q = udivmod128(ua, ub, 0);
    return neg ? -(i128)q : (i128)q;
}

i128 __modti3(i128 a, i128 b) {
    int neg = a < 0;
    u128 ua = a < 0 ? -(u128)a : (u128)a;
    u128 ub = b < 0 ? -(u128)b : (u128)b;
    u128 r = 0;
    udivmod128(ua, ub, &r);
    return neg ? -(i128)r : (i128)r;
}

/* -------------------------------------------------------------------------- */
/* IEEE-754 binary128 (fp128) helpers                                         */
/* -------------------------------------------------------------------------- */

static int tf_is_nan(u128 u) {
    uint64_t hi = u128_hi(u) & 0x7fffffffffffffffULL;
    uint64_t lo = u128_lo(u);
    return (hi > 0x7fff000000000000ULL) || (hi == 0x7fff000000000000ULL && lo != 0);
}

static long double tf_pack(u128 sign, int exp, u128 sig, int round_bit, int sticky) {
    /* sig has implicit bit at bit 112 when normalized, exp is unbiased + TF_BIAS */
    if (exp <= 0) {
        int shift = 1 - exp;
        if (shift > 114) {
            return (tf_bits){.u = sign}.f;
        }
        u128 lost = shift >= 128 ? sig : (sig & (__ashlti3(1, shift) - 1));
        sticky |= round_bit | (lost != 0);
        if (shift > 0) {
            round_bit = (int)(__lshrti3(sig, shift - 1) & 1);
            sig = __lshrti3(sig, shift);
        }
        exp = 0;
    }
    /* Round to nearest, ties to even */
    if (round_bit && (sticky || (sig & 1))) {
        sig += 1;
        if (exp == 0 && (sig & TF_IMP_BIT)) {
            exp = 1;
        } else if (sig == ((u128)1 << 113)) {
            sig = __lshrti3(sig, 1);
            exp += 1;
        }
    }
    if (exp >= 0x7fff) {
        return (tf_bits){.u = sign | TF_INF}.f;
    }
    u128 out = sign | __ashlti3((u128)exp, 112) | (sig & TF_FRAC_MASK);
    return (tf_bits){.u = out}.f;
}

static void tf_unpack(u128 u, u128 *sign, int *exp, u128 *sig) {
    *sign = u & TF_SIGN_MASK;
    int e = (int)(__lshrti3(u, 112) & 0x7fff);
    u128 f = u & TF_FRAC_MASK;
    if (e == 0) {
        if (f == 0) {
            *exp = 0;
            *sig = 0;
            return;
        }
        int lz = clz128(f) - 15; /* bit 112 is clz == 15 */
        *sig = __ashlti3(f, lz);
        *exp = 1 - lz;
    } else {
        *exp = e;
        *sig = f | TF_IMP_BIT;
    }
}

/* Conversions */
long double __extenddftf2(double a) {
    df_bits d = {.f = a};
    u128 sign = __ashlti3((u128)(d.u >> 63), 127);
    int exp = (int)((d.u >> 52) & 0x7ff);
    uint64_t frac = d.u & ((1ULL << 52) - 1);
    if (exp == 0x7ff) {
        if (frac == 0) return (tf_bits){.u = sign | TF_INF}.f;
        return (tf_bits){.u = sign | TF_QNAN | __ashlti3((u128)frac, 60)}.f;
    }
    if (exp == 0) {
        if (frac == 0) return (tf_bits){.u = sign}.f;
        int lz = __builtin_clzll(frac) - 11;
        frac <<= lz;
        exp = 1 - lz;
    }
    u128 out = sign | __ashlti3((u128)(exp - 1023 + TF_BIAS), 112) |
               __ashlti3((u128)(frac & ((1ULL << 52) - 1)), 60);
    return (tf_bits){.u = out}.f;
}

double __trunctfdf2(long double a) {
    tf_bits t = {.f = a};
    uint64_t sign = (uint64_t)(__lshrti3(t.u, 127)) << 63;
    int exp = (int)(__lshrti3(t.u, 112) & 0x7fff);
    u128 frac = t.u & TF_FRAC_MASK;
    if (exp == 0x7fff) {
        if (frac == 0) return (df_bits){.u = sign | (0x7ffULL << 52)}.f;
        uint64_t q = (uint64_t)__lshrti3(frac, 60) | (1ULL << 51);
        return (df_bits){.u = sign | (0x7ffULL << 52) | q}.f;
    }
    if (exp == 0) return (df_bits){.u = sign}.f;
    int dexp = exp - TF_BIAS + 1023;
    u128 sig = frac | TF_IMP_BIT; /* 113 bits */
    int shift = 60;
    if (dexp <= 0) {
        shift += 1 - dexp;
        dexp = 0;
        if (shift > 114) return (df_bits){.u = sign}.f;
    }
    uint64_t dsig = shift >= 128 ? 0 : (uint64_t)__lshrti3(sig, shift);
    int rb = (shift > 0 && shift <= 128) ? (int)(__lshrti3(sig, shift - 1) & 1) : 0;
    int st = (shift > 1) ? ((sig & (__ashlti3(1, shift - 1) - 1)) != 0) : 0;
    if (rb && (st || (dsig & 1))) {
        dsig += 1;
        if (dexp == 0 && (dsig & (1ULL << 52))) {
            dexp = 1;
        } else if (dsig == (1ULL << 53)) {
            dsig >>= 1;
            dexp += 1;
        }
    }
    if (dexp >= 0x7ff) return (df_bits){.u = sign | (0x7ffULL << 52)}.f;
    return (df_bits){.u = sign | ((uint64_t)dexp << 52) | (dsig & ((1ULL << 52) - 1))}.f;
}

long double __extendsftf2(float a) { return __extenddftf2((double)a); }
float __trunctfsf2(long double a) { return (float)__trunctfdf2(a); }

long double __floatunditf(uint64_t a) {
    if (a == 0) return (tf_bits){.u = 0}.f;
    int lz = __builtin_clzll(a);
    int exp = TF_BIAS + (63 - lz);
    u128 frac = __ashlti3((u128)a, 112 - (63 - lz)) & TF_FRAC_MASK;
    return (tf_bits){.u = __ashlti3((u128)exp, 112) | frac}.f;
}

long double __floatditf(int64_t a) {
    if (a == 0) return (tf_bits){.u = 0}.f;
    u128 sign = a < 0 ? TF_SIGN_MASK : 0;
    uint64_t ua = a < 0 ? -(uint64_t)a : (uint64_t)a;
    tf_bits r = {.f = __floatunditf(ua)};
    r.u |= sign;
    return r.f;
}

long double __floatsitf(int32_t a) { return __floatditf((int64_t)a); }
long double __floatunsitf(uint32_t a) { return __floatunditf((uint64_t)a); }

uint64_t __fixunstfdi(long double a) {
    tf_bits t = {.f = a};
    if (t.u & TF_SIGN_MASK) return 0;
    int exp = (int)(__lshrti3(t.u, 112) & 0x7fff) - TF_BIAS;
    if (exp < 0) return 0;
    if (exp >= 64) return UINT64_MAX;
    u128 sig = (t.u & TF_FRAC_MASK) | TF_IMP_BIT;
    return (uint64_t)__lshrti3(sig, 112 - exp);
}

int64_t __fixtfdi(long double a) {
    tf_bits t = {.f = a};
    int neg = (t.u & TF_SIGN_MASK) != 0;
    t.u &= ~TF_SIGN_MASK;
    int exp = (int)(__lshrti3(t.u, 112) & 0x7fff) - TF_BIAS;
    if (exp < 0) return 0;
    if (exp >= 63) return neg ? INT64_MIN : INT64_MAX;
    u128 sig = (t.u & TF_FRAC_MASK) | TF_IMP_BIT;
    uint64_t v = (uint64_t)__lshrti3(sig, 112 - exp);
    return neg ? -(int64_t)v : (int64_t)v;
}

int32_t __fixtfsi(long double a) {
    int64_t v = __fixtfdi(a);
    if (v > INT32_MAX) return INT32_MAX;
    if (v < INT32_MIN) return INT32_MIN;
    return (int32_t)v;
}

uint32_t __fixunstfsi(long double a) {
    uint64_t v = __fixunstfdi(a);
    return v > UINT32_MAX ? UINT32_MAX : (uint32_t)v;
}

/* Comparisons */
int __unordtf2(long double a, long double b) {
    tf_bits ta = {.f = a}, tb = {.f = b};
    return tf_is_nan(ta.u) || tf_is_nan(tb.u);
}

static int tf_cmp(long double a, long double b, int nan_ret) {
    tf_bits ta = {.f = a}, tb = {.f = b};
    if (tf_is_nan(ta.u) || tf_is_nan(tb.u)) return nan_ret;
    u128 abs_a = ta.u & ~TF_SIGN_MASK;
    u128 abs_b = tb.u & ~TF_SIGN_MASK;
    if ((abs_a | abs_b) == 0) return 0;
    if (ta.u == tb.u) return 0;
    int sa = (ta.u & TF_SIGN_MASK) != 0;
    int sb = (tb.u & TF_SIGN_MASK) != 0;
    if (sa != sb) return sa ? -1 : 1;
    return (abs_a < abs_b) ? (sa ? 1 : -1) : (sa ? -1 : 1);
}

int __eqtf2(long double a, long double b) { return tf_cmp(a, b, 1); }
int __netf2(long double a, long double b) { return tf_cmp(a, b, 1); }
int __lttf2(long double a, long double b) { return tf_cmp(a, b, 1); }
int __letf2(long double a, long double b) { return tf_cmp(a, b, 1); }
int __gttf2(long double a, long double b) { return tf_cmp(a, b, -1); }
int __getf2(long double a, long double b) { return tf_cmp(a, b, -1); }

/* Addition / Subtraction */
long double __addtf3(long double a, long double b) {
    tf_bits ta = {.f = a}, tb = {.f = b};
    if (tf_is_nan(ta.u)) return a;
    if (tf_is_nan(tb.u)) return b;

    u128 sa, sb, siga, sigb;
    int ea, eb;
    tf_unpack(ta.u, &sa, &ea, &siga);
    tf_unpack(tb.u, &sb, &eb, &sigb);

    if (ea == 0x7fff) {
        if (eb == 0x7fff && sa != sb) return (tf_bits){.u = TF_QNAN}.f;
        return a;
    }
    if (eb == 0x7fff) return b;
    if (siga == 0 && sigb == 0) return (tf_bits){.u = (sa & sb)}.f;
    if (siga == 0) return b;
    if (sigb == 0) return a;

    /* Ensure |a| >= |b| */
    if (ea < eb || (ea == eb && siga < sigb)) {
        u128 ts = sa; sa = sb; sb = ts;
        int te = ea; ea = eb; eb = te;
        u128 tg = siga; siga = sigb; sigb = tg;
    }

    int diff = ea - eb;
    /* Work with 3 extra guard/round/sticky bits (bit 115 is implicit 1) */
    siga = __ashlti3(siga, 3);
    int sticky = 0;
    if (diff == 0) {
        sigb = __ashlti3(sigb, 3);
    } else if (diff < 118) {
        int rshift = diff - 3;
        if (rshift <= 0) {
            sigb = __ashlti3(sigb, -rshift);
        } else {
            u128 lost = sigb & (__ashlti3(1, rshift) - 1);
            sticky = (lost != 0);
            sigb = __lshrti3(sigb, rshift);
        }
    } else {
        sticky = 1;
        sigb = 0;
    }

    u128 res;
    int rexp = ea;
    if (sa == sb) {
        res = siga + sigb;
        if (res & ((u128)1 << 116)) {
            sticky |= (int)(res & 1);
            res = __lshrti3(res, 1);
            rexp += 1;
        }
    } else {
        res = siga - sigb - (u128)sticky;
        if (res == 0) return (tf_bits){.u = 0}.f;
        int lz = clz128(res) - 12; /* bit 115 is clz == 12 */
        if (lz > 0) {
            res = __ashlti3(res, lz);
            rexp -= lz;
        }
    }
    int rb = (int)((res >> 2) & 1);
    sticky |= (int)((res & 3) != 0);
    return tf_pack(sa, rexp, __lshrti3(res, 3), rb, sticky);
}

long double __subtf3(long double a, long double b) {
    tf_bits tb = {.f = b};
    tb.u ^= TF_SIGN_MASK;
    return __addtf3(a, tb.f);
}

/* Multiplication: 113x113 -> 226-bit product */
static void mul128x128(u128 a, u128 b, u128 *hi_out, u128 *lo_out) {
    uint64_t a0 = u128_lo(a), a1 = u128_hi(a);
    uint64_t b0 = u128_lo(b), b1 = u128_hi(b);
    u128 p00 = mul64x64(a0, b0);
    u128 p01 = mul64x64(a0, b1);
    u128 p10 = mul64x64(a1, b0);
    u128 p11 = mul64x64(a1, b1);

    u128 mid = (u128)u128_hi(p00) + (u128)u128_lo(p01) + (u128)u128_lo(p10);
    *lo_out = u128_from_hl(u128_lo(mid), u128_lo(p00));
    *hi_out = p11 + (u128)u128_hi(p01) + (u128)u128_hi(p10) + (u128)u128_hi(mid);
}

long double __multf3(long double a, long double b) {
    tf_bits ta = {.f = a}, tb = {.f = b};
    if (tf_is_nan(ta.u)) return a;
    if (tf_is_nan(tb.u)) return b;

    u128 sa, sb, siga, sigb;
    int ea, eb;
    tf_unpack(ta.u, &sa, &ea, &siga);
    tf_unpack(tb.u, &sb, &eb, &sigb);
    u128 sign = sa ^ sb;

    if (ea == 0x7fff || eb == 0x7fff) {
        if (siga == 0 || sigb == 0) return (tf_bits){.u = TF_QNAN}.f;
        return (tf_bits){.u = sign | TF_INF}.f;
    }
    if (siga == 0 || sigb == 0) return (tf_bits){.u = sign}.f;

    u128 hi, lo;
    mul128x128(siga, sigb, &hi, &lo);
    /* Product is in [2^224, 2^226). Bit 224 is bit 96 of hi. */
    int rexp = ea + eb - TF_BIAS;
    int shift = 112;
    if (hi & ((u128)1 << 97)) {
        rexp += 1;
        shift = 113;
    }
    /* Extract 113-bit significand starting at bit `shift` of (hi:lo) */
    u128 sig = __ashlti3(hi, 128 - shift) | __lshrti3(lo, shift);
    int rb = (int)(__lshrti3(lo, shift - 1) & 1);
    int sticky = (lo & (__ashlti3(1, shift - 1) - 1)) != 0;
    return tf_pack(sign, rexp, sig, rb, sticky);
}

/* Division: restoring bit-by-bit 115-bit quotient */
long double __divtf3(long double a, long double b) {
    tf_bits ta = {.f = a}, tb = {.f = b};
    if (tf_is_nan(ta.u)) return a;
    if (tf_is_nan(tb.u)) return b;

    u128 sa, sb, siga, sigb;
    int ea, eb;
    tf_unpack(ta.u, &sa, &ea, &siga);
    tf_unpack(tb.u, &sb, &eb, &sigb);
    u128 sign = sa ^ sb;

    if (ea == 0x7fff) {
        if (eb == 0x7fff) return (tf_bits){.u = TF_QNAN}.f;
        return (tf_bits){.u = sign | TF_INF}.f;
    }
    if (eb == 0x7fff) return (tf_bits){.u = sign}.f;
    if (sigb == 0) {
        if (siga == 0) return (tf_bits){.u = TF_QNAN}.f;
        return (tf_bits){.u = sign | TF_INF}.f;
    }
    if (siga == 0) return (tf_bits){.u = sign}.f;

    int rexp = ea - eb + TF_BIAS;
    if (siga < sigb) {
        siga = __ashlti3(siga, 1);
        rexp -= 1;
    }
    u128 q = 0;
    for (int i = 0; i < 114; i++) {
        q = __ashlti3(q, 1);
        if (siga >= sigb) {
            siga -= sigb;
            q |= 1;
        }
        siga = __ashlti3(siga, 1);
    }
    int rb = (int)(q & 1);
    int sticky = (siga != 0);
    return tf_pack(sign, rexp, __lshrti3(q, 1), rb, sticky);
}
