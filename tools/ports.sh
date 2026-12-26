#!/usr/bin/env bash
# ports.sh OUT SECONDS SEED LIBRARY...   Compares C libraries with their Rust ports, two at a time.
# $PORTS holds the C sources and lib/NAME_{c,rs,asan}.so.
set -u
root=$(dirname "$(dirname "$(realpath "$0")")")
p=${PORTS:?set PORTS to the folder holding the C sources and lib/}
out=$1 seconds=$2 seed=$3
shift 3

run() {
    local name=$1 header extra=()
    case $name in
        zlib) header=$p/zlib/zlib.h ;;
        bzip2) header=$p/bzip2/bzlib.h ;;
        zstd | szstd) header=$p/zstd/lib/zstd.h ;;
        brotli) header=$p/brotli/c/include/brotli/encode.h,$p/brotli/c/include/brotli/decode.h
            extra=(-I "$p/brotli/c/include") ;;
        expat) header=$p/expat/expat/lib/expat.h ;;
        giflib) header=$p/giflib/gif_lib.h
            mapfile -t samples < <(find "$p/giflib/pic" -name '*.gif' -size -8k)
            extra=(--samples "${samples[@]}") ;;
        yaml) header=$p/new/libyaml/include/yaml.h ;;
        png) header=$p/new/libpng/png.h
            mapfile -t samples < <(find "$p/new/libpng/contrib/pngsuite" -name '*.png' -size -2k | head -40)
            extra=(--samples "${samples[@]}") ;;
        *) echo "$name unknown"; return ;;
    esac
    [ -f "$p/lib/${name}_asan.so" ] && extra+=(--old-asan "$p/lib/${name}_asan.so")
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$root timeout 550 python3 -m behavediff.cli \
        "$header" "$p/lib/${name}_c.so" "$p/lib/${name}_rs.so" --seconds "$seconds" --seed "$seed" --jobs 3 \
        --out "$out/$name" "${extra[@]}" > "$out/$name.txt" 2>&1
    echo "$name exit $?"
}

mkdir -p "$out"
for name in "$@"; do
    run "$name" &
    while (($(jobs -rp | wc -l) >= 2)); do wait -n; done
done
wait
