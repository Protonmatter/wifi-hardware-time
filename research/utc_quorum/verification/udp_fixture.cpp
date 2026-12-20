// Separate executable. No Winsock library, no native adapter, no real clock.
#include "udp_timestamp.hpp"
#include <cstdio>
#include <cstdlib>

namespace {
using namespace udp;
void check(bool valid) {
    if (!valid) std::exit(1);
}
sockaddr_in endpoint(USHORT tag) {
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = tag;
    addr.sin_addr.s_addr = tag;
    return addr;
}

struct Fake final : Calls {
    Tick t = 100;
    int preparation{}, config{}, tx{}, rx{}, get{};
    DWORD sent = 12, received = 12, flags{}, size = 8;
    UINT64 raw = 120, epoch = 9;
    UINT32 id = 1, wanted = 1;
    unsigned polls{}, sends{};
    USHORT from = 2;
    WSACMSGHDR h{WSA_CMSG_LEN(8), SOL_SOCKET, SO_TIMESTAMP};
    DWORD length = WSA_CMSG_SPACE(8);
    bool extra{}, backwards{};

    Tick now() override { return t++; }
    int verify_peer(const sockaddr_in& peer) override {
        return same(peer, endpoint(from)) ? 0 : WSAENOTCONN;
    }
    int prepare(const sockaddr_in& local, const sockaddr_in& peer) override {
        check(same(local, endpoint(1)) && same(peer, endpoint(2)));
        return preparation;
    }
    int control(DWORD code, void* in, DWORD n, void* out, DWORD m, DWORD& bytes) override {
        if (code == SIO_TIMESTAMPING) {
            const auto& cfg = *static_cast<TIMESTAMPING_CONFIG*>(in);
            check(n == sizeof(cfg) && !m && !out && cfg.Flags == 3 &&
                  cfg.TxTimestampsBuffered == 2);
            return config;
        }
        check(code == SIO_GET_TX_TIMESTAMP && n == 4 && m == 8 &&
              *static_cast<UINT32*>(in) == wanted);
        ++polls;
        bytes = size;
        *static_cast<UINT64*>(out) = raw; // poisoned on failure
        if (backwards) t -= 2;
        return get;
    }
    int send(WSAMSG& msg, DWORD& bytes) override {
        check(!msg.name && !msg.dwFlags && msg.dwBufferCount == 1 &&
              msg.lpBuffers->len == 12 && msg.Control.len == WSA_CMSG_SPACE(4));
        const auto* header = WSA_CMSG_FIRSTHDR(&msg);
        check(header && header->cmsg_len == WSA_CMSG_LEN(4) &&
              header->cmsg_level == SOL_SOCKET && header->cmsg_type == SO_TIMESTAMP_ID);
        UINT32 word{};
        std::memcpy(&word, WSA_CMSG_DATA(header), 4);
        check(word == wanted && !std::memcmp(msg.lpBuffers->buf, &epoch, 8) &&
              !std::memcmp(msg.lpBuffers->buf + 8, &word, 4));
        ++sends;
        bytes = sent;
        return tx;
    }
    int receive(WSAMSG& msg, DWORD& bytes) override {
        check(msg.Control.len == rx_space && msg.lpBuffers->len == 12 &&
              !msg.namelen && !msg.name);
        std::memcpy(msg.lpBuffers->buf, &epoch, 8);
        std::memcpy(msg.lpBuffers->buf + 8, &id, 4);
        auto* pos = msg.Control.buf;
        if (extra) {
            WSACMSGHDR other{WSA_CMSG_LEN(4), SOL_SOCKET, 123};
            std::memcpy(pos, &other, sizeof(other));
            pos += WSA_CMSG_SPACE(4);
        }
        std::memcpy(pos, &h, sizeof(h));
        std::memcpy(pos + WSA_CMSG_LEN(0), &raw, sizeof(raw));
        std::memcpy(pos + WSA_CMSG_SPACE(8), &h, sizeof(h));
        msg.Control.len = length;
        msg.dwFlags = flags;
        bytes = received;
        return rx;
    }
};

struct Run {
    Fake f;
    Session s;
    explicit Run(UINT32 first = 1) : s(f, 9, first) { f.wanted = first; }
    Record start() { return s.open(endpoint(1), endpoint(2), 2); }
    Record submit(Tick deadline = 200) {
        check(!std::strcmp(start().status, "configured"));
        return s.submit(deadline);
    }
};

void emit(const char* name, Record r) {
    std::printf("%s %s %llu %u %lld %lld %d %lu %lu %lu %llu %u\n",
                name, r.status, r.key.generation, r.key.id, r.before, r.after,
                r.error, r.bytes, r.ancillary, r.flags, r.raw, r.tries);
}
template<typename Mutate> void receive(const char* name, Mutate mutate) {
    Run run;
    check(run.submit().key.id == 1);
    mutate(run.f);
    emit(name, run.s.receive());
}
template<typename Mutate> void poll(const char* name, Mutate mutate) {
    Run run;
    auto key = run.submit().key;
    mutate(run.f);
    emit(name, run.s.poll(key));
}
} // namespace

int main(int argc, char**) {
    if (argc != 1) return 2;
    Run open, setup, config, invalid;
    emit("open", open.start());
    emit("reopen", open.start());
    emit("capacity", invalid.s.open(endpoint(1), endpoint(2), 0));
    setup.f.preparation = WSAEOPNOTSUPP;
    emit("prepare", setup.start());
    config.f.config = WSAEINVAL;
    emit("config", config.start());
    emit("failed_open", config.s.submit(200));
    Run reversal;
    reversal.start();
    emit("send_reversal", reversal.s.submit(200, 105));
    check(!reversal.f.sends && !reversal.s.sent_count());
    emit("reversal_closed", reversal.s.submit(200));

    Run echo;
    echo.start();
    auto sent = echo.s.submit(200, 104);
    emit("echo_send", sent);
    echo.f.raw = 105;
    emit("echo_tx", echo.s.poll(sent.key));
    echo.f.raw = 106;
    emit("echo_rx", echo.s.receive());
    check(echo.s.sent_count() == 1 && echo.s.received_count() == 1 &&
          echo.s.polled_count() == 1);
    receive("rx", [](Fake&){});
    receive("rx_chain", [](Fake& f){ f.extra = true; f.length = 48; });
    receive("rx_empty", [](Fake& f){ f.rx = WSAEWOULDBLOCK; });
    receive("rx_failure", [](Fake& f){ f.rx = WSAEMSGSIZE; });
    receive("rx_short", [](Fake& f){ f.received = 11; });
    receive("rx_empty_payload", [](Fake& f){ f.received = 0; });
    receive("rx_truncated", [](Fake& f){ f.flags = MSG_TRUNC; });
    receive("rx_ctrunc", [](Fake& f){ f.flags = MSG_CTRUNC; });
    receive("rx_partial", [](Fake& f){ f.flags = MSG_PARTIAL; });
    receive("rx_broadcast", [](Fake& f){ f.flags = MSG_BCAST; });
    receive("rx_source", [](Fake& f){ f.from++; });
    receive("rx_generation", [](Fake& f){ ++f.epoch; });
    receive("rx_id", [](Fake& f){ ++f.id; });
    receive("rx_zero", [](Fake& f){ f.raw = 0; });
    receive("rx_high", [](Fake& f){ f.raw = UINT64_MAX; });
    receive("rx_level", [](Fake& f){ f.h.cmsg_level = 0; });
    receive("rx_type", [](Fake& f){ f.h.cmsg_type = SO_TIMESTAMP_ID; });
    receive("rx_missing", [](Fake& f){ f.length = 0; });
    receive("rx_overflow", [](Fake& f){ f.length = UINT32_MAX; });
    receive("rx_header", [](Fake& f){ f.length = sizeof(WSACMSGHDR) - 1; });
    receive("rx_len_zero", [](Fake& f){ f.h.cmsg_len = 0; });
    receive("rx_len_wrap", [](Fake& f){ f.h.cmsg_len = SIZE_MAX; });
    receive("rx_len_short", [](Fake& f){ f.h.cmsg_len = WSA_CMSG_LEN(4); });
    receive("rx_duplicate", [](Fake& f){ f.length = 48; });
    receive("rx_tail", [](Fake& f){ ++f.length; });
    receive("rx_padding", [](Fake& f){ f.length = 21; f.extra = true; });
    Run duplicate;
    duplicate.submit();
    duplicate.s.receive();
    emit("rx_replay", duplicate.s.receive());
    for (unsigned i = 2; i < roster * attempts; ++i) duplicate.s.receive();
    emit("rx_limit", duplicate.s.receive());

    Run failure, partial, burn, pressure, high(UINT32_MAX), retired;
    failure.f.tx = WSAENOBUFS;
    emit("send_error", failure.submit());
    check(failure.s.sent_count() == 1);
    emit("send_failed_echo", failure.s.receive());
    failure.f.tx = 0;
    failure.f.wanted = 2;
    emit("after_error", failure.s.submit(200));
    partial.f.sent = 9;
    emit("send_short", partial.submit());
    emit("send_expired", burn.submit(104));
    check(!burn.f.sends);
    emit("send_late", retired.submit(105));
    emit("send_max", high.submit());
    emit("send_wrap", high.s.submit(200));

    const auto first = pressure.submit().key;
    pressure.f.wanted = 2;
    const auto second = pressure.s.submit(200).key;
    emit("buffer", pressure.s.submit(200));
    check(pressure.f.sends == 2);
    emit("second", pressure.s.poll(second));
    pressure.f.wanted = 1;
    emit("first", pressure.s.poll(first));
    emit("repeat", pressure.s.poll(first));
    for (UINT32 i = 3; i <= roster; ++i) {
        pressure.f.wanted = i;
        auto key = pressure.s.submit(200).key;
        check(key.id == i && pressure.s.poll(key).raw == 120);
    }
    emit("roster", pressure.s.submit(200));

    poll("tx_short", [](Fake& f){ f.size = 7; });
    poll("tx_long", [](Fake& f){ f.size = 9; });
    poll("tx_error", [](Fake& f){ f.get = WSAEINVAL; });
    poll("tx_zero", [](Fake& f){ f.raw = 0; });
    poll("tx_high", [](Fake& f){ f.raw = UINT64_MAX; });
    poll("tx_reverse", [](Fake& f){ f.backwards = true; });
    poll("tx_reset", [](Fake& f){ f.t = 10; });
    poll("tx_before", [](Fake& f){ f.t = 198; });
    poll("tx_equal", [](Fake& f){ f.t = 199; });
    poll("tx_after", [](Fake& f){ f.t = 200; });
    Run timeout;
    auto expired = timeout.submit(107).key;
    timeout.f.get = WSAEWOULDBLOCK;
    emit("tx_late_pending", timeout.s.poll(expired));
    emit("tx_late_repoll", timeout.s.poll(expired));

    Run retry;
    auto key = retry.submit().key;
    emit("tx_stale", retry.s.poll({8, 1}));
    emit("tx_unknown", retry.s.poll({9, 2}));
    check(!retry.f.polls);
    retry.f.get = WSAEWOULDBLOCK;
    emit("pending", retry.s.poll(key));
    retry.f.get = 0;
    emit("recovered", retry.s.poll(key));
    Run lost;
    key = lost.submit().key;
    lost.f.get = WSAEWOULDBLOCK;
    for (unsigned i = 1; i < attempts; ++i) lost.s.poll(key);
    emit("missing", lost.s.poll(key));
    lost.f.get = 0;
    emit("after_timeout", lost.s.poll(key));
    check(lost.f.polls == attempts && lost.s.polled_count() == attempts);
    lost.f.wanted = 2;
    emit("next_id", lost.s.submit(200));
    emit("possible_overflow", lost.s.submit(200));
    return 0;
}
