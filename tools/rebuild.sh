#!/usr/bin/env bash
# rebuild.sh OUT   Builds the old version of every library in $UPGRADES with gcc, for false_alarms.sh.
set -e
out=$1 root=${UPGRADES:?set UPGRADES to the folder holding NAME-VERSION sources and lib/}
mkdir -p "$out"

build() {
    local name=$1
    shift
    gcc -O2 -w -fPIC -shared "$@" -lm -o "$out/$name.so"
}

z=$root/zlib-v1.2.11 l=$root/lz4-v1.9.2/lib d=$root/libdeflate-v1.10 j=$root/jansson-v2.12
build zlib -DHAVE_UNISTD_H -DHAVE_STDARG_H "$z"/*.c
build cjson "$root/cjson-v1.7.15/cJSON.c"
build lz4 "$l"/*.c
build utf8proc "$root/utf8proc-v2.8.0/utf8proc.c"
build xxhash "$root/xxhash-v0.8.0/xxhash.c"
build jansson -DHAVE_CONFIG_H -I"$j/b/include" -I"$j/b/private_include" -I"$j/src" "$j"/src/*.c
build libdeflate -I"$d" "$d"/lib/*.c "$d"/lib/*/cpu_features.c
build httpparser "$root/httpparser-v2.7.1/http_parser.c"
build md4c "$root/md4c-release-0.4.6/src/md4c.c"
