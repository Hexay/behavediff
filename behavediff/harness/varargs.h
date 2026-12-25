/* Arguments for functions declared with "...". Whole numbers and pointers travel in other registers than reals do,
 * so eight of each are passed and the function takes those it expects. */

#define EXTRA 8
#define KEYED 4
#define ROOM 4096
#define EXTRA_AT 0x200000000000

static long long extra[EXTRA], last_key;
static double reals[EXTRA];
static unsigned char *extra_room[EXTRA], extra_start[EXTRA][ROOM], extra_after[EXTRA][ROOM];
static int is_pointer[EXTRA], extra_used, reals_used, has_last_key;

/* Both libraries get the same addresses, the same in every run, in case one is taken for a number. */
static void setup_extra(void) {
    long page = sysconf(_SC_PAGESIZE), size = page > ROOM ? page : ROOM;
    for (int i = 0; i < EXTRA; i++) {
        unsigned char *m = mmap((char *)EXTRA_AT + i * 2 * size, 2 * size, PROT_READ | PROT_WRITE,
                                MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
        if (m == MAP_FAILED) { perror("room for variable arguments"); exit(2); }
        mprotect(m + size, size, PROT_NONE);
        extra_room[i] = m + size - ROOM;
    }
}

static void forget_extra(void) { extra_used = has_last_key = 0; }

static void clear_extra(int used, int floats) {
    memset(extra, 0, sizeof extra); memset(reals, 0, sizeof reals); memset(is_pointer, 0, sizeof is_pointer);
    extra_used = used; reals_used = floats;
}

/* A text, then zeros. */
static void point_extra(int i, size_t longest) {
    size_t n = at_most(fill_cstr(EXTRA_SLOT, at_most(rnd_len(), longest)), longest);
    memcpy(extra_start[i], master[EXTRA_SLOT], n);
    memset(extra_start[i] + n, 0, ROOM - n);
    extra[i] = (long long)(intptr_t)extra_room[i];
    is_pointer[i] = 1; cost += n;
}

/* Often the key of an earlier call, so that what was set is also read back. */
static long long pick_key(const long long *keys, size_t n) {
    if (!has_last_key || rnd() % 3) last_key = n && rnd() % 8 ? (long long)pick_enum(keys, n) : (long long)rnd_int();
    has_last_key = 1;
    return last_key;
}

static void make_extra(int gets) {
    clear_extra(KEYED, 1);
    for (int i = 0; i < KEYED; i++) {
        if (gets || rnd() % 3 == 0) point_extra(i, ROOM - 1); else extra[i] = rnd_int();
    }
    reals[0] = rnd_real();
    for (int i = 1; i < EXTRA; i++) reals[i] = reals[0];
}

/* Writes a random format to master[slot], with arguments to match, and returns its size. */
static size_t make_format(int slot) {
    static const char *const whole[] = {"%d", "%u", "%x", "%c", "%5d", "%-8d|", "%03o", "%+i", "%hhd", "%#X", "%.0d"};
    static const char *const wide[] = {"%ld", "%llu", "%lx", "%zu"};
    static const char *const real[] = {"%f", "%g", "%.3e", "%.17g", "%10.2f", "%G"};
    static const char *const words[] = {"%s", "%s", "%.3s", "%10s", "%-6s|"};
    static const char plain[] = "ab z09\n\t\"\\{}[],:;";
    char *out = (char *)master[slot];
    size_t n = 0;
    int numbers = 0, floats = 0;
    clear_extra(0, 0);
    for (unsigned parts = rnd() % 7; parts--;) {
        switch (rnd() % 7) {
        case 0: for (unsigned k = 1 + rnd() % 8; k--;) out[n++] = plain[rnd() % (sizeof plain - 1)]; break;
        case 1: n += sprintf(out + n, "%%%%"); break;
        case 2: if (floats < EXTRA) { reals[floats++] = rnd_real(); n += sprintf(out + n, "%s", PICK(real)); } break;
        case 3: if (numbers < EXTRA) { extra[numbers++] = rnd_int(); n += sprintf(out + n, "%s", PICK(wide)); } break;
        case 4: if (numbers < EXTRA) { extra[numbers++] = rnd_int(); n += sprintf(out + n, "%s", PICK(whole)); } break;
        case 5: if (numbers + 1 < EXTRA) { extra[numbers++] = rnd() % 40; extra[numbers++] = rnd_int(); n += sprintf(out + n, "%%*d"); } break;
        default: if (numbers < EXTRA) { point_extra(numbers++, ROOM - 1); n += sprintf(out + n, "%s", PICK(words)); }
        }
    }
    out[n] = 0;
    extra_used = numbers; reals_used = floats;
    return n + 1;
}

static void note_extra(void) {
    note(" (");
    for (int i = 0; i < extra_used; i++) {
        if (!is_pointer[i]) { note("%s%lld", i ? ", " : "", extra[i]); continue; }
        size_t n = strlen((char *)extra_start[i]);
        note(i ? ", ->[%zu]" : "->[%zu]", n);
        for (size_t k = 0; k < n && k < 16; k++) note("%02x", extra_start[i][k]);
    }
    for (int i = 0; i < reals_used; i++) note(i ? ", %g" : " | real %g", reals[i]);
    note(")");
}

static void place_extra(void) {
    for (int i = 0; i < EXTRA; i++) {
        if (!is_pointer[i]) continue;
        if (side) memcpy(extra_after[i], extra_room[i], ROOM);
        memcpy(extra_room[i], extra_start[i], ROOM);
    }
}

static int is_address(uint64_t v) { return v >> 32 && !(v >> 47); }

/* Where both wrote an address, the addresses themselves mean nothing. */
static void compare_extra(const char *op) {
    for (int i = 0; i < EXTRA && !sig[0]; i++) {
        if (!is_pointer[i] || !memcmp(extra_after[i], extra_room[i], ROOM)) continue;
        for (size_t at = 0; at < ROOM; at += 8) {
            uint64_t was, is;
            memcpy(&was, extra_after[i] + at, 8); memcpy(&is, extra_room[i] + at, 8);
            if (was == is || (is_address(was) && is_address(is))) continue;
            differ(joined(op, " writes through its variable arguments"));
            note(" argument %d, byte %zu:", i + 1, at); note_bytes("old", &was, 8); note_bytes("new", &is, 8);
            break;
        }
    }
}
