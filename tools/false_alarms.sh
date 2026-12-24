#!/usr/bin/env bash
# false_alarms.sh OUT NAME VERSION HEADER [OPTION...]
# Compares $UPGRADES/lib/NAME-VERSION.so with OUT/NAME.so, the same version built by another compiler.
out=$1 name=$2 version=$3 header=$4
shift 4
root=${UPGRADES:?set UPGRADES to the folder holding NAME-VERSION sources and lib/}
mkdir -p "$out/$name"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(dirname "$(realpath "$0")")/.. timeout 80 python3 -m behavediff.cli \
    "$root/$name-$version/$header" "$root/lib/$name-$version.so" "$out/$name.so" \
    --jobs 3 --out "$out/$name" "$@" > "$out/$name.txt" 2>&1
echo "$name $version twice: exit $? $(grep -o 'Tested .* cases' "$out/$name.txt")"
