/* Where test data comes from: random values, a pool of byte strings, and recipes for whole cases.
 * A recipe holds one seed per step. Recipes and strings that reached new C code are kept and varied. */

#define MAX_STEPS 14
#define STEPS (MAX_STEPS + 2)
#define POOL_MAX 4096
#define POOL_BYTES 8188
#define CORPUS_MAX 16384
#define EDGES 65536
#define USED_MAX 32

struct recipe { struct { uint64_t seed, pool_limit; } step[STEPS]; };

static struct { uint32_t len; unsigned char data[POOL_BYTES]; } pool[POOL_MAX];
static size_t pool_count, pool_limit;
static FILE *pool_out;

static struct recipe corpus[CORPUS_MAX], recipe;
static unsigned current_step;
static size_t corpus_count;

/* Strings made up during the current case, so they can join the pool if the case proves useful. */
static unsigned char used_data[USED_MAX][POOL_BYTES];
static size_t used_len[USED_MAX], used_count;

static uint32_t edge_hits[EDGES], touched[EDGES], touched_count;
static unsigned char edge_seen[EDGES];

static uint64_t rnd(void) {
    rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
    return (rng * 0x2545F4914F6CDD1DULL) >> 16;
}

static uint64_t rnd_int(void) {
    switch (rnd() % 8) {
    case 0: return (uint64_t)0 - rnd() % 4;
    case 1: return (1ULL << (rnd() % 64)) + rnd() % 3 - 1;
    case 2: return rnd() << 20 ^ rnd();
    case 3: return rnd() % 300;
    case 4: return constants[rnd() % (sizeof constants / sizeof *constants)];
    default: return rnd() % 16;
    }
}

/* Mostly near the data: seeking far ahead while writing would fill the gap with zeros. */
static long long rnd_offset(void) { return rnd() % 32 ? (long long)(rnd() % 9000) - (rnd() % 4 ? 0 : 4500) : (long long)rnd_int(); }

static double rnd_real(void) {
    static const double odd[] = {0, -0.0, 1, -1, 0.1, 1e308, -1e308, 5e-324, 1e16, 123456789.125, 2147483648.0};
    return rnd() % 2 ? odd[rnd() % 11] : (double)(int64_t)rnd_int() / (1 + rnd() % 1000);
}

static size_t at_most(uint64_t n, size_t limit) { return n < limit ? n : limit; }

static uint64_t pick_enum(const long long *values, size_t n) { return values[rnd() % n]; }

static size_t rnd_len(void) {
    switch (rnd() % 4) {
    case 0: return rnd() % 4;
    case 1: return rnd() % 4000;
    default: return rnd() % 64;
    }
}

static void start_rng(uint64_t seed) {
    rng = seed * 0xD6E8FEB86659FD93ULL | 1;
    for (int i = 0; i < 4; i++) rnd();
}

/* Every step draws from its own stream, so leaving one out does not change the others. */
static void step(unsigned n) {
    current_step = n;
    start_rng(recipe.step[n].seed);
    pool_limit = recipe.step[n].pool_limit;
}

static void fresh_step(unsigned n) {
    recipe.step[n].seed = rnd();
    recipe.step[n].pool_limit = pool_count;
}

/* Chooses the case with number `key`: usually a variation of a kept recipe, otherwise all new. */
static void choose_recipe(uint64_t key) {
    start_rng(key);
    if (!corpus_count || rnd() % 5 == 0) {
        for (unsigned n = 0; n < STEPS; n++) fresh_step(n);
        return;
    }
    size_t recent = corpus_count < 64 ? corpus_count : 64;
    recipe = corpus[rnd() % 2 ? rnd() % corpus_count : corpus_count - 1 - rnd() % recent];
    for (unsigned changes = 1 + rnd() % 3; changes--;) {
        unsigned n = rnd() % STEPS;
        if (n && n <= MAX_STEPS && rnd() % 3 == 0) {
            recipe.step[n] = corpus[rnd() % corpus_count].step[1 + rnd() % MAX_STEPS];
        } else if (n && n <= MAX_STEPS && rnd() % 3 == 0) {
            memmove(&recipe.step[n + 1], &recipe.step[n], (MAX_STEPS - n) * sizeof recipe.step[0]);
            fresh_step(n);
        } else {
            fresh_step(n);
        }
    }
}

static void fill_random(int slot, size_t n) {
    static const char marks[] = "*_`~#>-+=|!&;:,./\\\"'()[]{}<>%@^$?0123456789 \n\n";
    unsigned style = rnd() % 4;
    for (size_t i = 0; i < n; i++)
        master[slot][i] = style == 0 ? rnd() : style == 1 ? "ab\n\t \r"[rnd() % 6]
            : style == 2 ? (rnd() % 2 ? marks[rnd() % (sizeof marks - 1)] : 'a' + rnd() % 26) : (i ? master[slot][i - 1] : rnd());
}

/* Applies one small edit and returns the new length. */
static size_t alter(unsigned char *p, size_t n) {
    size_t at = n ? rnd() % n : 0, len = 1 + rnd() % (rnd() % 4 ? 8 : 64);
    if (!n) return 0;
    if (len > n - at) len = n - at;
    switch (rnd() % 6) {
    case 0: p[at] = rnd(); return n;
    case 1: p[at] ^= 1 << rnd() % 8; return n;
    case 2: memmove(p + at, p + at + len, n - at - len); return n - len;
    case 3: memmove(p + at, p + rnd() % (n - len + 1), len); return n;
    case 4: return at;
    default: {
        unsigned from = rnd() % pool_limit;
        if (!pool[from].len) return n;
        size_t start = rnd() % pool[from].len, extra = 1 + rnd() % 64;
        if (extra > pool[from].len - start) extra = pool[from].len - start;
        if (n + extra > POOL_BYTES) return n;
        memmove(p + at + extra, p + at, n - at);
        memcpy(p + at, pool[from].data + start, extra);
        return n + extra;
    }
    }
}

/* Returns the size used: usually a pooled string, often altered, otherwise `n` random bytes. */
static size_t fill(int slot, size_t n) {
    if (!pool_limit || rnd() % 4 == 0) {
        fill_random(slot, n);
    } else {
        unsigned pick = rnd() % pool_limit, edits = rnd() % 4;
        n = pool[pick].len;
        memcpy(master[slot], pool[pick].data, n);
        if (!edits) return n;
        while (edits--) n = alter(master[slot], n);
    }
    if (used_count < USED_MAX && n && n <= POOL_BYTES) {
        memcpy(used_data[used_count], master[slot], n);
        used_len[used_count++] = n;
    }
    return n;
}

static size_t fill_cstr(int slot, size_t n) {
    if (rnd() % 2) n = fill(slot, n);
    else fill_random(slot, n);
    for (size_t i = 0; i < n; i++)
        if (!master[slot][i]) master[slot][i] = 1;
    master[slot][n] = 0;
    return n + 1;
}

static void write_string(FILE *f, const void *data, uint32_t len) {
    fwrite(&len, sizeof len, 1, f);
    fwrite(data, 1, len, f);
}

static void remember(const void *data, size_t n) {
    if (pool_out && n >= 4 && n <= POOL_BYTES && rnd() % 64 == 0) write_string(pool_out, data, n);
}

static void load_pool(const char *path) {
    FILE *f = fopen(path, "rb");
    uint32_t len;
    while (f && pool_count < POOL_MAX && fread(&len, sizeof len, 1, f) == 1 && len <= POOL_BYTES) {
        pool[pool_count].len = len;
        if (fread(pool[pool_count].data, 1, len, f) != len) break;
        pool_count++;
    }
    if (f) fclose(f);
}

static const char *input_path(const char *prefix, const char *test, const char *kind) {
    static char path[4096];
    snprintf(path, sizeof path, "%s%s%s.%s", prefix, *test ? "." : "", test, kind);
    return path;
}

/* Uses what exploring this test produced, or the shared pool if it was not explored. */
static void load_inputs(const char *prefix, const char *test) {
    load_pool(input_path(prefix, test, "strings"));
    if (!pool_count) load_pool(input_path(prefix, "", "strings"));
    FILE *f = fopen(input_path(prefix, test, "recipes"), "rb");
    if (f) corpus_count = fread(corpus, sizeof *corpus, CORPUS_MAX, f);
    if (f) fclose(f);
}

#ifdef EXPLORE
/* Called by a C library built with -fsanitize-coverage=trace-pc-guard. */
void __sanitizer_cov_trace_pc_guard_init(uint32_t *start, uint32_t *stop) {
    static uint32_t next;
    for (uint32_t *g = start; g < stop; g++)
        if (!*g) *g = ++next % EDGES;
}

void __sanitizer_cov_trace_pc_guard(uint32_t *guard) {
    if (!edge_hits[*guard]++) touched[touched_count++] = *guard;
}
#endif

/* True when the last case ran a piece of code for the first time, or far more often than before. */
static int found_new_code(void) {
    int found = 0;
    for (uint32_t i = 0; i < touched_count; i++) {
        uint32_t edge = touched[i], hits = edge_hits[edge];
        unsigned char level = hits < 4 ? 1 << (hits - 1) : hits < 8 ? 8 : hits < 16 ? 16 : hits < 32 ? 32 : hits < 128 ? 64 : 128;
        if (!(edge_seen[edge] & level)) { edge_seen[edge] |= level; found = 1; }
        edge_hits[edge] = 0;
    }
    touched_count = 0;
    return found;
}

static void keep_recipe(FILE *recipes, FILE *strings) {
    if (corpus_count == CORPUS_MAX) return;
    corpus[corpus_count++] = recipe;
    fwrite(&recipe, sizeof recipe, 1, recipes);
    for (size_t i = 0; i < used_count && pool_count < POOL_MAX; i++) {
        pool[pool_count].len = used_len[i];
        memcpy(pool[pool_count++].data, used_data[i], used_len[i]);
        write_string(strings, used_data[i], used_len[i]);
    }
    fflush(recipes);
    fflush(strings);
}
