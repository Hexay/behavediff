/* Each side has its own folder holding its own copy of a file called "file", so paths look the same to both. */

#include <fcntl.h>
#include <sys/stat.h>
#include <sys/syscall.h>

#define FILE_LIMIT (32 << 20)

static const char *const folder[2] = {"/tmp/old", "/tmp/new"};
static int file_ready, first_fd;
static FILE *streams[2][STEPS + 1];
static size_t stream_count[2];

static void setup_files(void) {
    if (!uses_files) return;
    for (int s = 0; s < 2; s++) mkdir(folder[s], 0700);
    signal(SIGXFSZ, SIG_IGN);
}

/* Closes whatever the last case left open. */
static void forget_files(void) {
    if (!file_ready) return;
    for (int s = 0; s < 2; s++) {
        for (size_t i = 0; i < stream_count[s]; i++) fclose(streams[s][i]);
        stream_count[s] = 0;
    }
    syscall(SYS_close_range, first_fd, ~0U, 0);
    file_ready = 0;
}

static void enter_folder(void) {
    if (uses_files) chdir(folder[side]);
}

/* The first call in a case that needs the file creates it; later calls find what earlier ones left. */
static void ready_file(void) {
    if (file_ready) return;
    if (!first_fd) { first_fd = open("/dev/null", O_RDONLY); close(first_fd); }
    file_ready = 1;
    int missing = rnd() % 16 == 0;
    size_t n = fill(FILE_SLOT, rnd_len());
    cost += n * 16;
    if (missing) note(" (no file)"); else note_bytes("file", master[FILE_SLOT], n);
    for (int s = 0; s < 2; s++) {
        chdir(folder[s]);
        unlink("file");
        if (missing) continue;
        int fd = open("file", O_WRONLY | O_CREAT | O_TRUNC, 0600);
        write(fd, master[FILE_SLOT], n);
        close(fd);
    }
}

static FILE *open_stream(void) {
    FILE *f = fopen("file", "r+b");
    if (f && stream_count[side] < STEPS + 1) streams[side][stream_count[side]++] = f;
    return f;
}

static const char *pick_mode(void) {
    static const char *const modes[] = {"rb", "r", "wb", "w", "ab", "rb", "wb", "r+b", "w+b", "wb9", "wb1", "wT", ""};
    const char *mode = PICK(modes);
    note(" mode=\"%s\"", mode);
    return mode;
}

static long long read_file(int s, unsigned char *to) {
    struct stat info;
    chdir(folder[s]);
    int fd = open("file", O_RDONLY);
    if (fd < 0) return -1;
    if (read(fd, to, SLOT_BYTES) < 0) {}
    fstat(fd, &info);
    close(fd);
    return info.st_size;
}

static void compare_files(const char *op) {
    static unsigned char data[2][SLOT_BYTES];
    if (!file_ready || sig[0]) return;
    long long size[2];
    for (int s = 0; s < 2; s++) {
        for (size_t i = 0; i < stream_count[s]; i++) fflush(streams[s][i]);
        size[s] = read_file(s, data[s]);
    }
    size_t shown = size[0] < 0 ? 0 : at_most(size[0], SLOT_BYTES);
    if (size[0] == size[1] && !memcmp(data[0], data[1], shown)) { remember(data[0], shown); return; }
    differ(joined(op, " leaves a different file"));
    for (int s = 0; s < 2; s++) {
        if (size[s] < 0) note(s ? " new=(no file)" : " old=(no file)");
        else note_bytes(s ? "new" : "old", data[s], at_most(size[s], SLOT_BYTES));
    }
}
