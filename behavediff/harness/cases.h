/* Runs cases, shrinks the ones that differ and keeps the clearest example of each kind. */

#define KEEP 32
#define MAX_UPDATES 40
#define MAX_HANGS 40
#define WRECKED 98

struct op { const char *name; int (*run)(void); double share; };

struct finding { char sig[160], text[6000]; double rank; unsigned long id, hits; unsigned mask, updates; int before, c_failed, port_failed; };

/* Shared with the parent process, so a library that wrecks the test process does not take the results with it. */
static struct progress { unsigned long id, tally[3]; struct finding kept[KEEP]; } *progress;
#define kept progress->kept

static unsigned skip_mask;

static int run_case(int (*test)(void), unsigned long id, unsigned mask) {
    forget_files();
    forget_extra();
    choose_recipe(base_seed * 0x9E3779B97F4A7C15ULL ^ id * 0xA24BAED4963EE407ULL);
    used_count = 0;
    skip_mask = mask;
    step(0);
    callback_answer = rnd() % 2;
    text_len = cost = sink_len[0] = sink_len[1] = 0; text[0] = sig[0] = 0;
    failed_before = c_failed = port_failed = 0;
    /* The old library may return a pointer that cannot be read; comparing results then faults here. */
    if (sigsetjmp(case_escape, 0)) return INVALID;
    return test();
}

/* Lower is clearer: no failed calls first, then small inputs. */
static double rank(void) { return failed_before * 1e9 + (c_failed && port_failed) * 1e8 + cost; }

static void keep(int (*test)(void), unsigned long id, unsigned mask) {
    int slot = 0;
    while (slot < KEEP && kept[slot].hits && strcmp(kept[slot].sig, sig)) slot++;
    if (slot == KEEP) return;
    double r = rank();
    if (kept[slot].hits++ && (r >= kept[slot].rank || kept[slot].updates >= MAX_UPDATES)) return;
    char wanted[160];
    strcpy(wanted, sig);
    strcpy(kept[slot].sig, sig);
    kept[slot].updates++;
    for (int i = 0; i < MAX_STEPS && caught != SIGALRM; i++) {
        double was = r;
        if (run_case(test, id, mask | 1u << i) == DIFF && !strcmp(sig, wanted) && rank() <= was) { mask |= 1u << i; r = rank(); }
    }
    if (run_case(test, id, mask) != DIFF || strcmp(sig, wanted)) return;
    snprintf(kept[slot].text, sizeof kept[slot].text, "%s", text);
    kept[slot].rank = rank(); kept[slot].id = id; kept[slot].mask = mask;
    kept[slot].before = failed_before; kept[slot].c_failed = c_failed; kept[slot].port_failed = port_failed;
}

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

/* Side 0 is a C library that reports which code it runs. Saves everything that reached new code. */
static void explore(const char *prefix, const char *name, int (*test)(void), double seconds) {
    unsigned long id = 0;
    load_pool(input_path(prefix, "", "strings"));
    pool_out = 0;
    FILE *strings = fopen(input_path(prefix, name, "strings"), "wb");
    for (size_t i = 0; i < pool_count; i++) write_string(strings, pool[i].data, pool[i].len);
    FILE *recipes = fopen(input_path(prefix, name, "recipes"), "wb");
    for (double end = now() + seconds; now() < end; id++) {
        int result = run_case(test, id, 0);
        if (found_new_code() && result != INVALID) keep_recipe(recipes, strings);
    }
    size_t reached = 0;
    for (size_t i = 0; i < EDGES; i++) reached += edge_seen[i] != 0;
    printf("E\t%s\t%lu\t%zu\t%zu\n", name, id, corpus_count, reached);
}

/* One call the old library cannot take would waste a whole sequence, so such calls are left out. */
static int run_without_crashes(int (*test)(void), unsigned long id, unsigned *mask) {
    int result = run_case(test, id, *mask = 0);
    for (int tries = 0; tries < MAX_STEPS && result == INVALID && caught != SIGALRM; tries++) {
        if (current_step < 1 || current_step > MAX_STEPS) break;
        *mask |= 1u << (current_step - 1);
        result = run_case(test, id, *mask);
    }
    return result;
}

/* A bad call can damage the process so that every later case fails; a new process then carries on. */
static void run_until(int (*test)(void), double end) {
    unsigned failures = 0;
    while (now() < end && hangs < MAX_HANGS) {
        for (int i = 0; i < 64 && hangs < MAX_HANGS; i++) {
            unsigned long id = progress->id++;
            unsigned mask;
            int result = run_without_crashes(test, id, &mask);
            progress->tally[result]++;
            failures = result == INVALID ? failures + 1 : 0;
            if (failures == 100) { if (pool_out) fflush(pool_out); _exit(WRECKED); }
            if (result == DIFF) keep(test, id, mask);
        }
        struct rusage use;
        getrusage(RUSAGE_SELF, &use);
        if (use.ru_maxrss > 1500000) return;
    }
}

static int in_child(const char *name, int (*test)(void), double seconds, double end, const char *prefix, int exploring) {
    fflush(stdout);
    pid_t pid = fork();
    if (pid == 0) {
        setrlimit(RLIMIT_FSIZE, &(struct rlimit){FILE_LIMIT, FILE_LIMIT});
        setrlimit(RLIMIT_AS, &(struct rlimit){3UL << 30, 3UL << 30});
        freopen("/dev/null", "w", stderr);
        start_ticking();
        if (exploring) {
            explore(prefix, name, test, seconds);
        } else {
            load_inputs(prefix, name);
            run_until(test, end);
        }
        fflush(stdout);
        if (pool_out) fflush(pool_out);
        _exit(0);
    }
    int status;
    while (waitpid(pid, &status, 0) < 0) {}
    return status;
}

/* Runs one test in its own process, starting a new one whenever a library damages it beyond use. */
static void isolated(const char *name, int (*test)(void), double seconds, const char *prefix, int exploring) {
    progress = mmap(0, sizeof *progress, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    double end = now() + seconds;
    int deaths = 0, status;
    while ((status = in_child(name, test, seconds, end, prefix, exploring)) && !exploring && now() < end) {
        if (!(WIFEXITED(status) && WEXITSTATUS(status) == WRECKED) && ++deaths == 50) break;
    }
    if (exploring && status) printf("X\t%s\t%d\n", name, status);
    if (exploring) return;
    printf("T\t%s\t%lu\t%lu\t%lu\t%d\n", name, progress->id, progress->tally[INVALID], progress->tally[DIFF], deaths);
    for (int i = 0; i < KEEP && kept[i].hits; i++)
        printf("D\t%s\t%lu\t%u\t%lu\t%d\t%d\t%d\t%s\t%s\n", name, kept[i].id, kept[i].mask, kept[i].hits,
               kept[i].before, kept[i].c_failed, kept[i].port_failed, kept[i].sig, kept[i].text);
}
