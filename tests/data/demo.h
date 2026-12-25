#include <stddef.h>

typedef struct demo_counter demo_counter;

int demo_same(int a, int b);
int demo_changed_result(int value);
size_t demo_overflow(char *dst, size_t dst_size, const char *src, size_t src_size);
int demo_read_row(void *buf, unsigned row);
int demo_leftover(char *out, size_t out_size, size_t *actual_out_size);
int demo_needs_spare_byte(int *buffer, size_t buffer_count);
int demo_crash(const char *text, size_t text_size);
int demo_removed(void);
size_t demo_read_items(void *out, size_t size, size_t nitems);
int demo_snprintf(char *out, size_t out_size, const char *format, ...);
int demo_pack(const char *recipe, ...);
const char *demo_version(void);
void demo_two_sizes(const char *source, char *dest, int isize, int maxOutputSize);

typedef struct demo_events { unsigned flags; int (*word)(const char *text, unsigned size, void *user); void (*done)(void *user); } demo_events;
int demo_split(const char *text, size_t text_size, const demo_events *events, void *user);

typedef struct { unsigned long low, high; } demo_pair;
typedef struct { unsigned char digest[8]; } demo_digest;
demo_pair demo_make_pair(unsigned long value);
unsigned long demo_pair_low(demo_pair pair);
void demo_write_digest(demo_digest *digest, unsigned long value);
double demo_sum(const double *numbers, int count);
unsigned char *demo_upper(const unsigned char *text);

int demo_save_file(const char *path, const char *data, size_t data_size);
int demo_first_byte_file(const char *path);

typedef struct demo_log demo_log;
demo_log *demo_log_open(const char *path, const char *mode);
int demo_log_write(demo_log *log, const char *data, size_t data_size);
int demo_log_close(demo_log *log);

typedef struct demo_parser { int state; void (*on_data)(int); } demo_parser;
void demo_parser_init(demo_parser *parser);
int demo_parser_feed(demo_parser *parser, const char *data, size_t data_size);

struct demo_options { size_t size; void *(*allocate)(size_t); };
demo_counter *demo_counter_create_with(int start, const struct demo_options *options);
demo_counter *demo_counter_create(void);
demo_counter *demo_counter_create_from(int start);
void demo_counter_add(demo_counter *counter, int amount);
int demo_counter_compare(const demo_counter *counter, const demo_counter *other);
#define DEMO_OPTION_STEP 101
#define DEMO_OPTION_LIMIT 102
#define DEMO_OPTION_SCALE 0x67
int demo_counter_set(demo_counter *counter, int option, ...);
int demo_counter_get(demo_counter *counter, int option, ...);
int demo_counter_total(const demo_counter *counter);
void demo_counter_destroy(demo_counter *counter);
