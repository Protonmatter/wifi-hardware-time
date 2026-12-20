// B14.19B. Log fixed local storage separately from the returned length.
#pragma once
#include "receive18.hpp"

namespace option19 {
static_assert(TIMESTAMPING_FLAG_RX == 1 && TIMESTAMPING_FLAG_TX == 2);
constexpr ULONG mode = OPTION19_MODE;
static_assert(mode <= 3);
constexpr bool tx = (mode & TIMESTAMPING_FLAG_TX) != 0;
using receive18::Buffer;

inline void hex(const Buffer& value, char (&out)[2*udp::rx_space+1]) {
    constexpr char digits[] = "0123456789abcdef";
    for (size_t k = 0; k < sizeof(value); ++k) {
        const auto b = static_cast<unsigned char>(value[k]);
        out[2*k] = digits[b >> 4];
        out[2*k+1] = digits[b & 15];
    }
    out[2*sizeof(value)] = '\0';
}

inline bool record(UINT32 id, unsigned tries, const WSAMSG& msg,
                   const Buffer& initial, const Buffer& buf) {
    char before[2*sizeof(buf)+1]{}, after[2*sizeof(buf)+1]{};
    hex(initial, before);
    hex(buf, after);
    return std::printf(
        "{\"op\":\"storage\",\"id\":%u,\"tries\":%u,\"control\":%lu,"
        "\"flags\":%lu,\"before\":\"%s\",\"after\":\"%s\"}\n",
        id, tries, msg.Control.len, msg.dwFlags, before, after) > 0 &&
        std::fflush(stdout) == 0;
}
} // namespace option19
