/* Built twice; -DNEW plants the differences the tests look for. */
#include "demo.h"

#include <stdlib.h>
#include <string.h>

#ifdef NEW
enum { is_new = 1 };
#else
enum { is_new = 0 };
int demo_removed(void) { return 0; }
#endif

struct demo_counter { long long total; int calls; };

int demo_same(int a, int b) { return (int)((unsigned)a * 31u + (unsigned)b); }

int demo_changed_result(int value) { return is_new && value == 7 ? 8 : value; }

size_t demo_overflow(char *dst, size_t dst_size, const char *src, size_t src_size) {
    size_t n = src_size < dst_size ? src_size : dst_size;
    memcpy(dst, src, n);
    return n;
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

const char *demo_version(void) { return is_new ? "2.0" : "1.0"; }

void demo_two_sizes(const char *source, char *dest, int isize, int maxOutputSize) {
    for (int i = 0; i < isize && i < maxOutputSize; i++) dest[i] = source[i];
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

int demo_counter_total(const demo_counter *counter) { return counter->total > 1000; }

void demo_counter_destroy(demo_counter *counter) { free(counter); }
