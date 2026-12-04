#!/usr/bin/env bash
# Run one check from tests.tsv:  check.sh NAME TESTS.TSV BUILD_DIR
#
# tests.tsv columns (tab-separated): name, a, b, exit code, then any number
# of fixed strings that lynkeus's output must contain. A string starting
# with "!" must NOT appear. a and b are relative to BUILD_DIR.
# lynkeus's output goes to BUILD_DIR/tests/NAME.out, its HTML report to
# BUILD_DIR/reports/NAME/.
set -uo pipefail

name=$1 tsv=$2 build=$3
here=$(cd "$(dirname "$0")/.." && pwd)

line=$(awk -F'\t' -v n="$name" '$1 == n' "$tsv")
if [[ -z $line ]]; then
  echo "FAIL $name: not in $tsv"; exit 1
fi
IFS=$'\t' read -r -a f <<< "$line"
a=$build/${f[1]} b=$build/${f[2]} want_exit=${f[3]}
out=$build/tests/$name.out

rm -rf -- "${build:?}/reports/${name:?}"
# the command comes from $LYNKEUS (set by the Makefile), e.g. "uv run lynkeus"
read -r -a lynkeus <<< "${LYNKEUS:-uv run --quiet --project $here lynkeus}"
"${lynkeus[@]}" "$a" "$b" -o "$build/reports/$name" > "$out" 2>&1
got_exit=$?

fail=()
[[ $got_exit == "$want_exit" ]] || fail+=("exit code $got_exit, expected $want_exit")
for pat in "${f[@]:4}"; do
  [[ -z $pat ]] && continue
  if [[ $pat == !* ]]; then
    grep -qF -- "${pat:1}" "$out" && fail+=("unexpected: ${pat:1}")
  else
    grep -qF -- "$pat" "$out" || fail+=("missing: $pat")
  fi
done

if (( ${#fail[@]} )); then
  echo "FAIL $name (${f[1]} -> ${f[2]})"
  printf '     %s\n' "${fail[@]}"
  echo "     output: $out"
  exit 1
fi
echo "ok   $name"
