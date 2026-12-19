// B14.16B. Windows SDK message construction is shared by the two distinct builds.
#pragma once
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <mswsock.h>
#include <mstcpip.h>
#include <windows.h>
#include <array>
#include <cstdint>
#include <cstring>
#include <limits>

namespace udp {
static_assert(sizeof(UINT32) == 4 && sizeof(UINT64) == 8 && sizeof(void*) == 8);
using Tick = LONGLONG;
constexpr unsigned roster = 8;
constexpr unsigned attempts = 3;
constexpr DWORD rx_space = 96;
constexpr DWORD tx_space = WSA_CMSG_SPACE(sizeof(UINT32));

// The caller lends one fresh, exclusively owned, connected IPv4 UDP socket.
// Configuring the session is one-shot. No OS calls are made by this header.
struct Calls {
    virtual Tick now() = 0;
    virtual int prepare(const sockaddr_in& local, const sockaddr_in& peer) = 0;
    virtual int verify_peer(const sockaddr_in& peer) = 0;
    virtual int control(DWORD code, void* in, DWORD n, void* out, DWORD m,
                        DWORD& bytes) = 0;
    virtual int send(WSAMSG& msg, DWORD& bytes) = 0;
    virtual int receive(WSAMSG& msg, DWORD& bytes) = 0;
protected:
    ~Calls() = default;
};

inline bool same(const sockaddr_in& a, const sockaddr_in& b) {
    return a.sin_family == AF_INET && b.sin_family == AF_INET &&
           a.sin_port == b.sin_port && a.sin_addr.s_addr == b.sin_addr.s_addr;
}
struct Ticket {
    UINT64 generation{};
    UINT32 id{};
};
struct Record {
    const char* status;
    Ticket key{};
    Tick before{}, after{};
    int error{};
    DWORD bytes{}, ancillary{}, flags{};
    UINT64 raw{}; // opaque, never evidence of clock identity
    unsigned tries{};
};

// No unaligned header dereference. Validate the full chain, even after a hit.
inline const char* parse(const char* data, DWORD length, UINT64& result) {
    if (length > rx_space) return "oversize";
    bool seen = false;
    UINT64 candidate{};
    while (length) {
        WSACMSGHDR h{};
        if (length < sizeof(h)) return "header";
        std::memcpy(&h, data, sizeof(h));
        if (h.cmsg_len < WSA_CMSG_LEN(0) || h.cmsg_len > length) return "length";
        if (h.cmsg_type == SO_TIMESTAMP) {
            if (h.cmsg_level != SOL_SOCKET) return "level";
            if (h.cmsg_len != WSA_CMSG_LEN(sizeof(UINT64))) return "width";
            if (seen) return "duplicate";
            seen = true;
            std::memcpy(&candidate, data + WSA_CMSG_LEN(0), sizeof(candidate));
        }
        if (length == h.cmsg_len) break;
        const auto stride = WSA_CMSGHDR_ALIGN(h.cmsg_len);
        if (stride > length) return "padding";
        data += stride;
        length -= static_cast<DWORD>(stride);
    }
    if (!seen) return "absent";
    result = candidate;
    return candidate ? "raw" : "zero";
}

class Session final {
    struct Slot {
        Ticket key{};
        Tick deadline{};
        unsigned count{};
        bool sent{}, pending{}, seen{};
    };
    Calls& api;
    UINT64 generation;
    UINT64 next;
    std::array<Slot, roster> slots{};
    sockaddr_in peer{};
    unsigned used{}, reserved{}, capacity{}, reads{};
    unsigned send_calls{}, receive_calls{}, poll_calls{};
    Tick last{};
    bool started{}, ready{};

    bool bound(Record& r) {
        r.error = api.verify_peer(peer);
        if (!r.error) return true;
        ready = false;
        r.status = "peer";
        return false;
    }

    bool stamp(Tick& time) {
        time = api.now();
        if (time < last) {
            ready = false;
            return false;
        }
        last = time;
        return true;
    }
    Slot* find(Ticket key) {
        if (key.generation != generation || !key.id) return nullptr;
        for (unsigned i = 0; i < used; ++i)
            if (slots[i].key.id == key.id) return &slots[i];
        return nullptr;
    }

public:
    Session(Calls& calls, UINT64 epoch, UINT32 first = 1)
        : api(calls), generation(epoch), next(first) {}
    Session(const Session&) = delete;
    Session& operator=(const Session&) = delete;
    unsigned sent_count() const { return send_calls; }
    unsigned received_count() const { return receive_calls; }
    unsigned polled_count() const { return poll_calls; }

    Record open(const sockaddr_in& local, const sockaddr_in& remote, USHORT limit) {
        if (started || !generation || !next || !limit || limit > roster ||
            !local.sin_addr.s_addr || !remote.sin_addr.s_addr ||
            !local.sin_port || !remote.sin_port || local.sin_family != AF_INET ||
            remote.sin_family != AF_INET) return {"contract"};
        started = true;
        Record r{"clock", {generation, 0}};
        if (!stamp(r.before)) return r;
        r.error = api.prepare(local, remote);
        if (!stamp(r.after)) return r;
        if (r.error) { r.status = "prepare_error"; return r; }
        TIMESTAMPING_CONFIG cfg{};
        cfg.Flags = TIMESTAMPING_FLAG_RX | TIMESTAMPING_FLAG_TX;
        cfg.TxTimestampsBuffered = limit;
        if (!stamp(r.before)) return r;
        r.error = api.control(SIO_TIMESTAMPING, &cfg, sizeof(cfg), nullptr, 0, r.bytes);
        if (r.error) r.bytes = 0;
        if (!stamp(r.after)) return r;
        if (r.error || r.bytes) { r.status = "config_error"; return r; }
        capacity = limit;
        peer = remote;
        ready = true;
        r.status = "configured";
        return r;
    }

    Record submit(Tick deadline, Tick not_before = 0) {
        if (!ready) return {"closed"};
        if (next > UINT32_MAX) return {"id_exhausted"};
        if (used == roster) return {"roster_full"};
        if (reserved == capacity) return {"pressure"};
        Slot& slot = slots[used++];
        slot.key = {generation, static_cast<UINT32>(next++)};
        slot.deadline = deadline;
        Record r{"clock", slot.key};
        // Echo protocol is exactly 12 opaque bytes, little endian on Win64.
        char payload[12]{};
        std::memcpy(payload, &generation, 8);
        std::memcpy(payload + 8, &slot.key.id, 4);
        WSABUF buffer{sizeof(payload), payload};
        alignas(WSACMSGHDR) char control[tx_space]{};
        WSAMSG msg{};
        msg.lpBuffers = &buffer;
        msg.dwBufferCount = 1;
        msg.Control = {tx_space, control};
        WSACMSGHDR h{};
        h.cmsg_level = SOL_SOCKET;
        h.cmsg_type = SO_TIMESTAMP_ID;
        h.cmsg_len = WSA_CMSG_LEN(sizeof(UINT32));
        std::memcpy(control, &h, sizeof(h));
        std::memcpy(control + WSA_CMSG_LEN(0), &slot.key.id, sizeof(UINT32));
        r.ancillary = tx_space;
        if (!bound(r) || !stamp(r.before)) return r;
        if (r.before < not_before) {
            ready = false;
            return r;
        }
        if (r.before >= deadline) { r.status = "expired"; return r; }
        ++reserved; // Even ambiguous outcomes can occupy the kernel buffer later.
        ++send_calls;
        r.error = api.send(msg, r.bytes);
        if (r.error) r.bytes = 0;
        if (!stamp(r.after)) return r;
        if (r.error) r.status = "send_error";
        else if (r.bytes != sizeof(payload)) r.status = "partial";
        else {
            slot.sent = true;
            slot.pending = r.after < deadline;
            r.status = slot.pending ? "sent" : "late_send";
        }
        return r;
    }

    // One nonblocking call per step, so other IDs may complete in any order.
    Record poll(Ticket key) {
        if (!ready) return {"closed", key};
        auto* s = find(key);
        if (!s || !s->pending) return {"inactive", key};
        Record r{"clock", key};
        s->pending = false;
        if (!stamp(r.before)) return r;
        if (r.before >= s->deadline) { r.status = "expired"; return r; }
        UINT64 value{};
        r.tries = ++s->count;
        ++poll_calls;
        r.error = api.control(SIO_GET_TX_TIMESTAMP, &key.id, sizeof(key.id),
                              &value, sizeof(value), r.bytes);
        if (r.error) r.bytes = 0;
        if (!stamp(r.after)) return r;
        if (!r.error && r.bytes == sizeof(value)) {
            r.raw = value;
            --reserved;
        }
        if (r.after >= s->deadline) r.status = "late";
        else if (r.error == WSAEWOULDBLOCK) {
            s->pending = r.tries < attempts;
            r.status = s->pending ? "pending" : "missing";
        } else if (r.error) r.status = "poll_error";
        else if (r.bytes != sizeof(value)) r.status = "width";
        else r.status = value ? "raw" : "zero";
        return r;
    }

    Record receive() {
        if (!ready) return {"closed"};
        if (reads == roster * attempts) return {"read_limit"};
        ++reads;
        Record r{"clock", {generation, 0}};
        char payload[12]{};
        WSABUF buffer{sizeof(payload), payload};
        alignas(WSACMSGHDR) char control[rx_space]{};
        WSAMSG msg{};
        // WSAMSG.name and namelen are for unconnected sockets only.
        msg.lpBuffers = &buffer;
        msg.dwBufferCount = 1;
        msg.Control = {rx_space, control};
        if (!bound(r) || !stamp(r.before)) return r;
        ++receive_calls;
        r.error = api.receive(msg, r.bytes);
        if (r.error) r.bytes = 0;
        if (!stamp(r.after)) return r;
        if (r.error) {
            r.status = r.error == WSAEWOULDBLOCK ? "empty" : "receive_error";
            return r;
        }
        r.ancillary = msg.Control.len;
        r.flags = msg.dwFlags;
        if (msg.dwFlags & (MSG_TRUNC | MSG_CTRUNC | MSG_PARTIAL)) r.status = "truncated";
        else if (r.bytes != sizeof(payload)) r.status = "payload";
        else if (msg.dwFlags & (MSG_BCAST | MSG_MCAST)) r.status = "non_unicast";
        else {
            Ticket echo{};
            std::memcpy(&echo.generation, payload, 8);
            std::memcpy(&echo.id, payload + 8, 4);
            auto* s = find(echo);
            if (!s || !s->sent) r.status = "unowned";
            else if (s->seen) r.status = "replay";
            else {
                s->seen = true;
                r.key = echo;
                r.status = parse(control, r.ancillary, r.raw);
            }
        }
        return r;
    }
};
} // namespace udp
