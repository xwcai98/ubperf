#!/bin/sh
# Build the optional NPU reader on the target with its own driver headers.
set -eu
root=${ASCEND_DRIVER_PATH:-/usr/local/Ascend/driver}
lib=${DCMI_LIB_DIR:-/usr/local/dcmi}
cc -std=c11 -O2 -Wall -Wextra -fPIC -shared "$(dirname "$0")/dcmi.c" \
   -I"$root/include" -L"$lib" -ldcmi \
   -Wl,--disable-new-dtags,-rpath,"$lib:$root/lib64/driver:$root/lib64/common" \
   -o "${1:-ubperf_dcmi.so}"
