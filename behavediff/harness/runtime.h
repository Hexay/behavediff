/* Support code for generated harnesses. Side 0 is the old library, side 1 the new one.
 * A case is fully determined by its number, the seed and the pool file, so it can be replayed. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <setjmp.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

enum { SAME, DIFF, INVALID };
enum { IN_SLOT = 12, OUT_SLOT, SOURCE_SLOT, FILE_SLOT, EXTRA_SLOT, SLOTS };
#define SLOT_BYTES 65536
#define PICK(list) (list)[rnd() % (sizeof(list) / sizeof *(list))]

static void *lib[2];
static unsigned char *slot_end[2][SLOTS], master[SLOTS][SLOT_BYTES];
static sigjmp_buf escape, case_escape;
static volatile sig_atomic_t in_call, caught;
static volatile unsigned long calls, tick_calls;
static unsigned hangs;
static uint64_t rng, base_seed;
static int side;

static size_t cost, text_len;
static char text[16384], sig[160];
static int failed_before, c_failed, port_failed;

static unsigned char sink[2][SLOT_BYTES];
static size_t sink_len[2], source_len, source_at[2];

#include "inputs.h"

/* The buffer ends at a protected page, so reading or writing past it faults. */
static void *place(int s, int slot, size_t n) {
    unsigned char *p = slot_end[s][slot] - n;
    memcpy(p, master[slot], n);
    return p;
}

static void note(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(text + text_len, sizeof text - text_len, fmt, ap);
    va_end(ap);
    if (n > 0) text_len = text_len + n < sizeof text ? text_len + n : sizeof text - 1;
}

static void note_bytes(const char *name, const void *data, size_t n) {
    const unsigned char *p = data;
    note(" %s=[%zu]", name, n);
    for (size_t i = 0; i < n && i < 40; i++) note("%02x", p[i]);
}

#define note_reals(name, values, n) do { \
    note(" %s={", name); \
    for (size_t j = 0; j < (n) && j < 12; j++) note("%s%g", j ? ", " : "", (double)(values)[j]); \
    note((n) > 12 ? ", ... %zu in all}" : "}", (size_t)(n)); \
} while (0)

/* Names the first difference in a case; later ones usually follow from it. */
static void differ(const char *what) {
    if (!sig[0]) snprintf(sig, sizeof sig, "%s", what);
    note(" <<< %s:", what);
}

static const char *joined(const char *a, const char *b) {
    static char s[160];
    snprintf(s, sizeof s, "%s%s", a, b);
    return s;
}

static void emit_bytes(int s, const void *data, size_t n) {
    if (n > SLOT_BYTES - sink_len[s]) n = SLOT_BYTES - sink_len[s];
    memcpy(sink[s] + sink_len[s], data, n);
    sink_len[s] += n;
}

static int cb_read(void *object, unsigned char *to, int n) {
    size_t left = source_len - source_at[side];
    if (n < 0) return 0;
    if ((size_t)n > left) n = left;
    memcpy(to, master[SOURCE_SLOT] + source_at[side], n);
    source_at[side] += n;
    return n;
}

static int cb_write(void *object, const unsigned char *from, int n) {
    if (n > 0) emit_bytes(side, from, n);
    return n;
}

/* Events are kept as readable text in the same place as output written through callbacks. */
static int callback_answer;

static void event_begin(const char *name) { emit_bytes(side, ";", 1); emit_bytes(side, name, strlen(name)); }

static void event_int(long long value) {
    char s[32];
    emit_bytes(side, s, snprintf(s, sizeof s, " %lld", value));
}

static void event_text(const char *s, long long n) {
    if (!s) { emit_bytes(side, " NULL", 5); return; }
    emit_bytes(side, " '", 2);
    emit_bytes(side, s, n < 0 ? strlen(s) : (size_t)n);
    emit_bytes(side, "'", 1);
}

static void show_events(const char *who, const unsigned char *s, size_t from, size_t n) {
    note(" %s: ", who);
    for (size_t i = from; i < n && i < from + 90; i++) note("%c", s[i] < 32 || s[i] > 126 ? '.' : s[i]);
}

static int compare_events(const char *op) {
    size_t at = 0;
    while (at < sink_len[0] && at < sink_len[1] && sink[0][at] == sink[1][at]) at++;
    if (at == sink_len[0] && at == sink_len[1]) return 0;
    while (at && (at >= sink_len[0] || sink[0][at] != ';')) at--;
    differ(joined(op, " sends different events"));
    show_events("old", sink[0], at, sink_len[0]); show_events("new", sink[1], at, sink_len[1]);
    return 1;
}

static void compare_sinks(const char *op) {
    if (records_events) { compare_events(op); return; }
    if (writes_through_callback && (sink_len[0] != sink_len[1] || memcmp(sink[0], sink[1], sink_len[0]))) {
        differ(joined(op, " writes through the callback"));
        note_bytes("old", sink[0], sink_len[0]); note_bytes("new", sink[1], sink_len[1]);
    }
}

#include "files.h"
#include "varargs.h"

static void on_fault(int signal) {
    static int outside;
    if (!in_call) {
        if (++outside > 1000) _exit(99);
        siglongjmp(case_escape, 1);
    }
    caught = signal;
    hangs += signal == SIGALRM;
    in_call = 0;
    siglongjmp(escape, 1);
}

/* A call still running after a full tick counts as a hang. */
static void on_tick(int signal) {
    if (in_call && tick_calls == calls) on_fault(signal);
    tick_calls = calls;
}

/* The handlers use SA_NODEFER, so there is no signal mask to save, which would cost a system call each time. */
#define CALL(stmt) (caught = 0, sigsetjmp(escape, 0) == 0 ? (calls++, in_call = 1, (void)(stmt), in_call = 0, 1) : 0)

static void start_ticking(void) {
    const char *set = getenv("PORTCHECK_TICK_MS");
    long ms = set ? atol(set) : 200;
    struct timeval t = {ms / 1000, ms % 1000 * 1000};
    setitimer(ITIMER_REAL, &(struct itimerval){t, t}, 0);
}

static void setup(char **paths) {
    long page = sysconf(_SC_PAGESIZE);
    setup_files();
    setup_extra();
    for (int s = 0; s < 2; s++) {
        lib[s] = dlopen(paths[s], RTLD_NOW | RTLD_LOCAL | LOAD_FLAGS);
        if (!lib[s]) { fprintf(stderr, "%s\n", dlerror()); exit(2); }
        for (int i = 0; i < SLOTS; i++) {
            unsigned char *m = mmap(0, SLOT_BYTES + page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            mprotect(m + SLOT_BYTES, page, PROT_NONE);
            slot_end[s][i] = m + SLOT_BYTES;
        }
    }
    static char stack[1 << 16];
    sigaltstack(&(stack_t){.ss_sp = stack, .ss_size = sizeof stack}, 0);
    int signals[] = {SIGSEGV, SIGBUS, SIGABRT, SIGFPE, SIGILL};
    for (int i = 0; i < 5; i++)
        sigaction(signals[i], &(struct sigaction){.sa_handler = on_fault, .sa_flags = SA_NODEFER | SA_ONSTACK}, 0);
    sigaction(SIGALRM, &(struct sigaction){.sa_handler = on_tick, .sa_flags = SA_NODEFER | SA_ONSTACK | SA_RESTART}, 0);
}

#include "cases.h"
