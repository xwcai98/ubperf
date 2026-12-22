// External calibration workload. Gate setup, transfer and verification
// separately.
#include <acl/acl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define C(x)                                                                   \
  do {                                                                         \
    int e = (x);                                                               \
    if (e) {                                                                   \
      fprintf(stderr, "%s: %d\n", #x, e);                                      \
      return 1;                                                                \
    }                                                                          \
  } while (0)
extern aclError launch_peer(void *, void *, uint64_t, aclrtStream);
int main(int argc, char **argv) {
  if (argc != 3 || strspn(argv[1], "01234567") != 1 ||
      strspn(argv[2], "01234567") != 1 || strlen(argv[1]) != 1 ||
      strlen(argv[2]) != 1)
    return 1;
  int s = atoi(argv[1]), d = atoi(argv[2]), peer = s != d;
  size_t n = 128UL << 20;
  unsigned char *a, *b;
  void *src = NULL, *dst = NULL;
  aclrtStream st;
  setbuf(stdout, NULL);
  C(aclInit(NULL));
  C(aclrtSetDevice(d));
  C(aclrtMalloc(&dst, n, ACL_MEM_MALLOC_NORMAL_ONLY_P2P));
  C(aclrtSetDevice(s));
  if (peer) {
    C(aclrtMalloc(&src, n, ACL_MEM_MALLOC_NORMAL_ONLY_P2P));
    C(aclrtDeviceEnablePeerAccess(d, 0));
  }
  C(aclrtCreateStream(&st));
  C(aclrtMallocHost((void **)&a, n));
  C(aclrtMallocHost((void **)&b, n));
  for (int count = 4; count <= 8; count += 4) {
    for (size_t j = 0; j < n; j++)
      a[j] = j ^ (j >> 9) ^ (j >> 19) ^ count;
    if (peer) {
      C(aclrtMemcpy(src, n, a, n, ACL_MEMCPY_HOST_TO_DEVICE));
    }
    C(aclrtSetDevice(d));
    C(aclrtMemset(dst, n, 165, n));
    C(aclrtSynchronizeDevice());
    C(aclrtSetDevice(s));
    printf("ready %zu\n", n * count);
    if (getchar() == EOF)
      return 2;
    for (int j = 0; j < count; j++) {
      if (peer) {
        C(launch_peer(src, dst, n, st));
      } else {
        C(aclrtMemcpy(dst, n, a, n, ACL_MEMCPY_HOST_TO_DEVICE));
      }
    }
    C(aclrtSynchronizeStream(st));
    puts("done");
    if (getchar() == EOF)
      return 2;
    C(aclrtSetDevice(d));
    C(aclrtMemcpy(b, n, dst, n, ACL_MEMCPY_DEVICE_TO_HOST));
    if (memcmp(b, a, n))
      return 3;
    C(aclrtSetDevice(s));
    puts("pass");
  }
  C(aclrtDestroyStream(st));
  C(aclrtFreeHost(a));
  C(aclrtFreeHost(b));
  if (peer) {
    C(aclrtDeviceDisablePeerAccess(d));
    C(aclrtFree(src));
  }
  C(aclrtSetDevice(d));
  C(aclrtFree(dst));
  C(aclFinalize());
  return 0;
}
