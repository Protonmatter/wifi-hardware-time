// B14.18B. The header and first word are evidence even on a failed call.
// Never use returned lengths as offsets into (or beyond) local storage.
#pragma once
#include "udp_timestamp.hpp"
#include <cstdio>

namespace receive18 {
static_assert(udp::rx_space == 96 && sizeof(WSACMSGHDR) == 16 &&
              WSA_CMSG_LEN(0) == 16 && WSA_CMSG_SPACE(8) == 24);
using Buffer = char[udp::rx_space];

inline UINT64 word(const Buffer& buf) {
    UINT64 value{};
    std::memcpy(&value, buf + WSA_CMSG_LEN(0), sizeof(value));
    return value;
}

inline UINT64 fill(Buffer& buf, UINT32 id) {
    std::memset(buf, static_cast<int>(0x80 + id), sizeof(buf));
    return word(buf);
}

inline bool record(UINT32 id, unsigned tries, DWORD returned,
                   UINT64 initial, const Buffer& buf) {
    WSACMSGHDR header{};
    std::memcpy(&header, buf, sizeof(header));
    const UINT64 raw = word(buf);
    unsigned changed = 0;
    for (UINT64 diff = initial ^ raw; diff; diff >>= 8)
        if (diff & 0xff) ++changed;
    return std::printf(
        "{\"op\":\"prefill\",\"id\":%u,\"tries\":%u,\"capacity\":%zu,"
        "\"control\":%lu,\"header_bytes\":%zu,\"length\":%zu,\"level\":%d,"
        "\"type\":%d,\"initial\":%llu,\"raw\":%llu,\"changed\":%u}\n",
        id, tries, sizeof(buf), returned, sizeof(header), header.cmsg_len,
        header.cmsg_level, header.cmsg_type, initial, raw, changed) > 0 &&
        std::fflush(stdout) == 0;
}
} // namespace receive18
