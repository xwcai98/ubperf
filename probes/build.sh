#!/bin/sh
# A5 optional calibration workload. Source CANN set_env.sh before building.
set -eu
p=${1:?pass the CANN aarch64-linux directory}
dir=$(dirname "$0")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -O2 -I"$p/include" -c "$dir/main.c" -o "$tmp/main.o"
"$p/bin/bisheng" -O2 --npu-arch=dav-3510 -I"$p/asc" -I"$p/include" -I"$p/asc/include" \
  -I"$p/asc/include/basic_api" -I"$p/asc/include/highlevel_api" -c "$dir/copy.asc" -o "$tmp/aiv.o"
c++ -Wl,--allow-shlib-undefined "$tmp/main.o" "$tmp/aiv.o" -L"$p/lib64" \
  -lascendc_runtime -lruntime -lprofapi -lplatform -lascendcl -lacl_rt -lc_sec \
  -lascendalog -lmmpa -lunified_dlog -ldl -o ubperf-probe
