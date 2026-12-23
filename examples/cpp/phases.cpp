// A marker smoke test. Replace the sleeps with work and device synchronization.
#include <ubperf.h>

#include <chrono>
#include <cstdio>
#include <thread>

static int run_stage(const char *name) {
    ubperf::Scope phase(name);
    if (phase.error()) return 1;
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
    return 0;
}

int main() {
    if (run_stage("Read")) return 1;
    if (run_stage("Write")) return 1;
    std::puts("Completed Read and Write");
    return 0;
}
