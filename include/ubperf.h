#ifndef UBPERF_H
#define UBPERF_H

#include <errno.h>
#include <limits.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>

/* Linux, one marker stream per process. Override before including this header. */
#ifndef UBPERF_TIMEOUT_MS
#define UBPERF_TIMEOUT_MS 60000
#endif
#if UBPERF_TIMEOUT_MS <= 0 || UBPERF_TIMEOUT_MS > INT_MAX
#error "UBPERF_TIMEOUT_MS must be a positive poll timeout"
#endif

static inline int ubperf_enabled(void) {
    return getenv("UBPERF_PHASE_FD") != NULL;
}

static inline int ubperf_marker(const char *name) {
    const char *value = getenv("UBPERF_PHASE_FD");
    if (!value) return 0;
    char *end;
    errno = 0;
    long fd = strtol(value, &end, 10);
    if (errno || end == value || *end || fd < 3 || fd > INT_MAX) {
        errno = EBADF;
        return -1;
    }

    char packet[256];
    size_t size = 1;
    packet[0] = name ? 'B' : 'E';
    if (name) {
        size_t n = strlen(name);
        if (!n || n >= sizeof(packet)) {
            errno = EINVAL;
            return -1;
        }
        memcpy(packet + 1, name, n);
        size += n;
    }

    /* Never let a late reply acknowledge a different phase. */
    ssize_t sent = send((int)fd, packet, size, MSG_NOSIGNAL | MSG_DONTWAIT);
    int error = sent < 0 ? errno : EPROTO;
    if (sent == (ssize_t)size) {
        struct pollfd event = {(int)fd, POLLIN, 0};
        int ready = poll(&event, 1, UBPERF_TIMEOUT_MS);
        if (ready > 0) {
            char ack;
            ssize_t received = recv((int)fd, &ack, 1, MSG_DONTWAIT);
            if (received == 1 && ack == 'K') return 0;
            error = received < 0 ? errno : (received == 0 ? ECONNRESET : EPROTO);
        } else {
            error = ready == 0 ? ETIMEDOUT : errno;
        }
    }
    shutdown((int)fd, SHUT_RDWR);
    errno = error;
    return -1;
}

static inline int ubperf_begin(const char *name) {
    if (!name) {
        errno = EINVAL;
        return -1;
    }
    return ubperf_marker(name);
}

static inline int ubperf_end(void) {
    return ubperf_marker(NULL);
}

#ifdef __cplusplus
namespace ubperf {
class Scope {
    bool active_ = false;
    int error_ = 0;

public:
    explicit Scope(const char *name) noexcept {
        const int saved = errno;
        if (ubperf_enabled()) {
            active_ = ubperf_begin(name) == 0;
            if (!active_) {
                error_ = errno;
                perror("ubperf_begin");
            }
        }
        errno = saved;
    }
    Scope(const Scope &) = delete;
    Scope &operator=(const Scope &) = delete;

    bool active() const noexcept { return active_; }
    int error() const noexcept { return error_; }

    /* Optional early close. Returns an errno value, or zero on success. */
    int finish() noexcept {
        const int saved = errno;
        if (active_) {
            active_ = false;
            if (ubperf_end() != 0) {
                error_ = errno;
                perror("ubperf_end");
            }
        }
        errno = saved;
        return error_;
    }

    ~Scope() noexcept { finish(); }
};
}  // namespace ubperf
#endif
#endif
