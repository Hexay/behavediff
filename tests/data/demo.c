/* Built twice; -DNEW plants the differences the tests look for. */
#include "demo.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef NEW
enum { is_new = 1 };
#else
enum { is_new = 0 };
int demo_removed(void) { return 0; }
#endif

struct demo_counter { long long total; int calls, step, limit; double scale; };

int demo_same(int a, int b) { return (int)((unsigned)a * 31u + (unsigned)b); }

int demo_changed_result(int value) { return is_new && value == 7 ? 8 : value; }

size_t demo_overflow(char *dst, size_t dst_size, const char *src, size_t src_size) {
    size_t n = src_size < dst_size ? src_size : dst_size;
    memcpy(dst, src, n);
    return n;
}

/* Fills one row of 16 bytes; the new version does so from the end, which matters only if `row` is taken for a size. */
int demo_read_row(void *buf, unsigned row) {
    volatile unsigned char *out = buf;
    if (row > 9) return -1;
    for (int i = 0; i < 16; i++) out[is_new ? 15 - i : i] = row;
    return 0;
}

/* The new version scribbles after the bytes it reports. */
int demo_leftover(char *out, size_t out_size, size_t *actual_out_size) {
    *actual_out_size = out_size / 2;
    memset(out, 1, is_new ? out_size : out_size / 2);
    return 0;
}

/* Both versions write one element too many, but on different inputs. */
int demo_needs_spare_byte(int *buffer, size_t buffer_count) {
    int odd = buffer_count ? buffer[0] & 1 : 0;
    if (odd == is_new) ((volatile int *)buffer)[buffer_count] = 0;
    return 0;
}

int demo_crash(const char *text, size_t text_size) {
    if (!text_size) return 0;
    return is_new && text_size > 1000 ? *(volatile int *)8 : text[0] != 0;
}

/* The new version cuts the text one byte early. */
int demo_snprintf(char *out, size_t out_size, const char *format, ...) {
    va_list more;
    va_start(more, format);
    int n = vsnprintf(out, out_size, format, more);
    va_end(more);
    if (is_new && out_size > 1 && n >= (int)out_size) out[out_size - 2] = 0;
    return n;
}

size_t demo_read_items(void *out, size_t size, size_t nitems) {
    for (size_t i = 0; i < size * nitems; i++) ((volatile unsigned char *)out)[i] = i;
    return nitems;
}

int demo_pack(const char *recipe, ...) { return recipe != NULL; }

const char *demo_version(void) { return is_new ? "2.0" : "1.0"; }

void demo_two_sizes(const char *source, char *dest, int isize, int maxOutputSize) {
    for (int i = 0; i < isize && i < maxOutputSize; i++) dest[i] = source[i];
}

/* The new version drops words of one letter and forgets to say it is done. */
int demo_split(const char *text, size_t text_size, const demo_events *events, void *user) {
    for (size_t at = 0, end; at < text_size; at = end + 1) {
        for (end = at; end < text_size && text[end] != ' '; end++) {}
        if (end - at > is_new && events->word && events->word(text + at, end - at, user)) return 1;
    }
    if (!is_new && events->done) events->done(user);
    return 0;
}

demo_pair demo_make_pair(unsigned long value) { return (demo_pair){value, is_new && value > 100 ? 1 : 0}; }

unsigned long demo_pair_low(demo_pair pair) { return pair.low; }

void demo_write_digest(demo_digest *digest, unsigned long value) {
    for (int i = 0; i < 8; i++) digest->digest[is_new ? i : 7 - i] = value >> 8 * i;
}

double demo_sum(const double *numbers, int count) {
    double sum = 0;
    for (int i = 0; i < count - (is_new && count > 50); i++) sum += numbers[i];
    return sum;
}

unsigned char *demo_upper(const unsigned char *text) {
    unsigned char *copy = text ? (unsigned char *)strdup((const char *)text) : NULL;
    for (unsigned char *c = copy; c && *c; c++)
        if (*c >= 'a' && *c <= (is_new ? 'y' : 'z')) *c -= 32;
    return copy;
}

/* The new version loses the last byte of long data. */
int demo_save_file(const char *path, const char *data, size_t data_size) {
    FILE *f = fopen(path, "wb");
    if (!f) return -1;
    fwrite(data, 1, data_size - (is_new && data_size > 20), f);
    return fclose(f);
}

int demo_first_byte_file(const char *path) {
    FILE *f = fopen(path, "rb");
    int byte = f ? fgetc(f) : -2;
    if (f) fclose(f);
    return byte;
}

struct demo_log { FILE *file; int writes; };

demo_log *demo_log_open(const char *path, const char *mode) {
    demo_log *log = calloc(1, sizeof *log);
    if (log && !(log->file = fopen(path, mode))) { free(log); log = NULL; }
    return log;
}

int demo_log_write(demo_log *log, const char *data, size_t data_size) {
    log->writes++;
    return fwrite(data, 1, data_size, log->file) == data_size ? 0 : -1;
}

/* The new version adds a line at the end when there were two writes. */
int demo_log_close(demo_log *log) {
    if (is_new && log->writes == 2) fputs("\n", log->file);
    fclose(log->file);
    free(log);
    return 0;
}

void demo_parser_init(demo_parser *parser) { memset(parser, 0, sizeof *parser); }

/* The new version loses its place after an empty chunk. */
int demo_parser_feed(demo_parser *parser, const char *data, size_t data_size) {
    parser->state = is_new && !data_size ? -1 : parser->state + (data_size ? data[0] & 1 : 0);
    return 0;
}

demo_counter *demo_counter_create(void) { return calloc(1, sizeof(demo_counter)); }

demo_counter *demo_counter_create_from(int start) {
    demo_counter *counter = demo_counter_create();
    if (counter) counter->total = start;
    return counter;
}

/* The new version needs options, which the header does not say. */
demo_counter *demo_counter_create_with(int start, const struct demo_options *options) {
    if (is_new && *(const volatile size_t *)&options->size == 0) return NULL;
    return demo_counter_create_from(start);
}

/* The new version forgets the third addition. */
void demo_counter_add(demo_counter *counter, int amount) {
    if (!is_new || ++counter->calls != 3) counter->total += amount;
}

/* The new version has the order backwards. */
int demo_counter_compare(const demo_counter *counter, const demo_counter *other) {
    if (!other || counter->total == other->total) return 0;
    return (counter->total < other->total) == is_new;
}

/* The new version negates a scale that replaces a negative one. */
int demo_counter_set(demo_counter *counter, int option, ...) {
    va_list more;
    va_start(more, option);
    int known = 1;
    if (option == DEMO_OPTION_STEP) counter->step = va_arg(more, int);
    else if (option == DEMO_OPTION_LIMIT) counter->limit = *va_arg(more, const int *);
    else if (option == DEMO_OPTION_SCALE) counter->scale = va_arg(more, double) * (is_new && counter->scale < 0 ? -1 : 1);
    else known = 0;
    va_end(more);
    return known;
}

int demo_counter_get(demo_counter *counter, int option, ...) {
    va_list more;
    va_start(more, option);
    int known = 1;
    if (option == DEMO_OPTION_STEP) *va_arg(more, int *) = counter->step;
    else if (option == DEMO_OPTION_LIMIT) *va_arg(more, int *) = counter->limit;
    else if (option == DEMO_OPTION_SCALE) *va_arg(more, double *) = counter->scale;
    else known = 0;
    va_end(more);
    return known;
}

int demo_counter_total(const demo_counter *counter) { return counter->total > 1000; }

void demo_counter_destroy(demo_counter *counter) { free(counter); }
