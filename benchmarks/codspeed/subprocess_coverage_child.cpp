// Deterministic external CPU coverage witness; not a solver benchmark.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
int main(int argc, char** argv) {
    if (argc != 2) return 2;
    const auto n = std::strtoull(argv[1], nullptr, 10);
    std::uint64_t x = 0x123456789abcdefULL;
    for (std::uint64_t i = 0; i < n; ++i) {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
    }
    std::printf("%llu\n", static_cast<unsigned long long>(x));
}
