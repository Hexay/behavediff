#!/usr/bin/env bash
# false_alarms_all.sh OUT [OPTION...]   Runs false_alarms.sh on the small libraries that rebuild.sh put in OUT, three at a time.
out=$1
shift
xargs -P 3 -L 1 bash -c 'bash "$0" "$1" "$2" "$3" "$4" "${@:5}" < /dev/null' "$(dirname "$0")/false_alarms.sh" "$out" <<LIST
zlib v1.2.11 zlib.h $*
jansson v2.12 b/include/jansson.h $*
cjson v1.7.15 cJSON.h $*
lz4 v1.9.2 lib/lz4.h $*
utf8proc v2.8.0 utf8proc.h $*
xxhash v0.8.0 xxhash.h $*
libdeflate v1.10 libdeflate.h $*
httpparser v2.7.1 http_parser.h $*
md4c release-0.4.6 src/md4c.h $*
LIST
