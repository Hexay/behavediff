#include <stddef.h>

typedef struct demo_counter demo_counter;

int demo_same(int a, int b);
int demo_changed_result(int value);
size_t demo_overflow(char *dst, size_t dst_size, const char *src, size_t src_size);
int demo_leftover(char *out, size_t out_size, size_t *actual_out_size);
int demo_needs_spare_byte(int *buffer, size_t buffer_count);
int demo_crash(const char *text, size_t text_size);
int demo_removed(void);
const char *demo_version(void);
void demo_two_sizes(const char *source, char *dest, int isize, int maxOutputSize);

typedef struct demo_parser { int state; void (*on_data)(int); } demo_parser;
void demo_parser_init(demo_parser *parser);
int demo_parser_feed(demo_parser *parser, const char *data, size_t data_size);

struct demo_options { size_t size; void (*log)(int); };
demo_counter *demo_counter_create_with(int start, const struct demo_options *options);
demo_counter *demo_counter_create(void);
demo_counter *demo_counter_create_from(int start);
void demo_counter_add(demo_counter *counter, int amount);
int demo_counter_compare(const demo_counter *counter, const demo_counter *other);
int demo_counter_total(const demo_counter *counter);
void demo_counter_destroy(demo_counter *counter);
