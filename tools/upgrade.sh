#!/usr/bin/env bash
# upgrade.sh OUT NAME OLD NEW HEADER [OPTION...]   Compares two versions built in $UPGRADES/lib.
out=$1 name=$2 old=$3 new=$4 header=$5
shift 5
root=${UPGRADES:?set UPGRADES to the folder holding NAME-VERSION sources and lib/}
mkdir -p "$out/$name"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(dirname "$(realpath "$0")")/.. timeout 80 python3 -m behavediff.cli \
    "$root/$name-$old/$header" "$root/lib/$name-$old.so" "$root/lib/$name-$new.so" \
    --old-asan "$root/lib/$name-${old}_asan.so" --jobs 3 --out "$out/$name" "$@" > "$out/$name.txt" 2>&1
echo "$name $old -> $new: exit $?"
