// B14.17B. Dedicated connected IPv4 loopback socket, one session per process.
#pragma once
#include "udp_timestamp.hpp"
#include <bcrypt.h>
#include <charconv>
#include <cstdio>
#include <string_view>

namespace echo17 {
using udp::Tick;
using View = std::string_view;
using Nonce = std::array<unsigned char, 16>;
using Packet = std::array<char, 32>;
constexpr UINT32 unsent = UINT32_MAX;
constexpr DWORD poison = 0xcccccccc;
static_assert(udp::attempts == 3 && udp::roster == 8 && udp::tx_space == 24);

struct Options {
    unsigned client{}, peer{}, count{};
};

inline bool decimal(View s, unsigned& x) {
    if (s.empty() || s.front() == '0') return false;
    const auto end = s.data() + s.size();
    auto r = std::from_chars(s.data(), end, x);
    return r.ec == std::errc{} && r.ptr == end;
}

inline bool arguments(int argc, const char* const* argv, Options& o) {
    return argc == 5 && View(argv[1]) == "--approved-loopback" &&
        decimal(argv[2], o.client) && o.client >= 49152 && o.client <= 65535 &&
        decimal(argv[3], o.peer) && o.peer >= 49152 && o.peer <= 65535 &&
        o.peer != o.client && decimal(argv[4], o.count) && o.count <= udp::roster;
}

inline bool decode(View s, Nonce& nonce) {
    if (s.size() != 33 || s.back() != '\n') return false;
    constexpr View digits = "0123456789abcdef";
    for (size_t i = 0; i < nonce.size(); ++i) {
        const auto a = digits.find(s[2*i]), b = digits.find(s[2*i+1]);
        if (a == View::npos || b == View::npos) return false;
        nonce[i] = static_cast<unsigned char>(a*16 + b);
    }
    return nonce != Nonce{};
}

inline Packet packet(const Nonce& nonce, UINT32 id) {
    Packet p{};
    const UINT32 inverse = ~id;
    std::memcpy(p.data(), "B1417B01", 8);
    std::memcpy(p.data()+8, nonce.data(), 16);
    std::memcpy(p.data()+24, &id, 4); // Win64 little endian
    std::memcpy(p.data()+28, &inverse, 4);
    return p;
}

inline UINT64 sentinel(UINT32 id, unsigned attempt) {
    const UINT64 byte = id == unsent ? 0xa5 : 0x40 + (id-1)*3 + attempt;
    return byte * 0x0101010101010101ULL;
}

inline bool reserved(UINT64 x) {
    if (x == sentinel(unsent, 1)) return true;
    for (UINT32 id = 1; id <= udp::roster; ++id)
        for (unsigned k = 1; k <= udp::attempts; ++k)
            if (x == sentinel(id, k)) return true;
    return false;
}

struct Row {
    const char* op;
    UINT32 id{};
    Tick before{}, after{}, deadline{};
    unsigned tries{};
    const char* status = "ok";
    int error{};
    DWORD bytes{}, control{}, flags{}, initial_bytes{};
    UINT64 initial{}, raw{};
    char sha256[65]{};

    bool digest(Packet p) {
        UCHAR hash[32]{};
        if (BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0,
                reinterpret_cast<PUCHAR>(p.data()), 32, hash, 32) != 0) return false;
        constexpr char digits[] = "0123456789abcdef";
        for (unsigned i = 0; i < 32; ++i) {
            sha256[2*i] = digits[hash[i] >> 4];
            sha256[2*i+1] = digits[hash[i] & 15];
        }
        return true;
    }
    bool print() const {
        return std::printf(
            "{\"op\":\"%s\",\"id\":%u,\"before\":%lld,\"after\":%lld,"
            "\"deadline\":%lld,\"tries\":%u,\"status\":\"%s\",\"error\":%d,"
            "\"bytes\":%lu,\"control\":%lu,\"flags\":%lu,\"initial_bytes\":%lu,"
            "\"initial\":%llu,\"raw\":%llu,\"sha256\":\"%s\"}\n",
            op,id,before,after,deadline,tries,status,error,bytes,control,flags,
            initial_bytes,initial,raw,sha256) > 0 && std::fflush(stdout) == 0;
    }
};

// The backend supplies endpoint checks, waits, the original Calls bridge and
// an independent log sink. Only the standalone executable can own a socket.
template<class Backend>
class Trial final {
    Backend& io;
    const Tick hz;
    Tick last{}, deadline{}, previous{};
    unsigned sends{}, polls{}, reads{};
    bool output = true;
    bool finish(Row& r) {
        if (r.before < last || r.after < r.before) r.status = "clock";
        else if (r.deadline && r.after >= r.deadline) r.status = "late";
        output = output && io.log(r);
        last = r.after;
        return output && View(r.status) != "late" && View(r.status) != "clock";
    }
    template<class Fn>
    bool step(const char* op, Fn fn, bool& acquired) {
        Row r{op};
        r.before = io.now();
        r.error = fn();
        r.after = io.now();
        acquired = !r.error;
        if (!acquired) r.status = "error";
        return finish(r) && acquired;
    }
    bool start(Row& r, bool first = false) {
        r.before = io.now();
        if (r.before < last || (first && r.before > LLONG_MAX - hz)) {
            r.after = r.before;
            r.status = "clock";
            finish(r);
            return false;
        }
        if (first) deadline = r.before + hz * 750 / 1000;
        r.deadline = deadline;
        if (r.before < deadline) return true;
        r.after = r.before;
        finish(r);
        return false;
    }
    bool lookup(UINT32 id) {
        const bool control = id == unsent;
        for (unsigned k = 1; k <= udp::attempts; ++k) {
            if (k > 1) io.pause(k == 2 ? 1 : 4);
            Row r{control ? "unsent" : "tx", id};
            r.tries = k;
            r.bytes = r.initial_bytes = poison;
            r.raw = r.initial = sentinel(id, k);
            UINT32 key = id;
            if (!start(r, control)) return false;
            ++polls;
            r.error = io.calls().control(SIO_GET_TX_TIMESTAMP, &key, sizeof(key),
                                         &r.raw, sizeof(r.raw), r.bytes);
            r.after = io.now();
            // Preserve every post-call byte, including poisoned failure output.
            if (r.error == WSAEWOULDBLOCK)
                r.status = control ? "unavailable" : k == udp::attempts ? "missing" : "pending";
            else if (control && (r.error == WSAEINVAL || r.error == WSANO_DATA))
                r.status = "rejected";
            else if (r.error) r.status = "error";
            else if (r.bytes != sizeof(r.raw)) r.status = "width";
            else r.status = !r.raw ? "zero" : reserved(r.raw) ? "sentinel" : "opaque";
            if (!finish(r) || View(r.status) == "error" || View(r.status) == "width")
                return false;
            if (View(r.status) != "pending") return true;
        }
        return false;
    }

    bool submit(UINT32 id, Packet p) {
        if (previous) io.pause(201);
        if (io.verify()) return false;
        Row r{"send",id};
        if (!r.digest(p)) return false;
        WSABUF buf{32,p.data()};
        alignas(WSACMSGHDR) char c[udp::tx_space]{};
        WSACMSGHDR h{WSA_CMSG_LEN(sizeof(id)), SOL_SOCKET, SO_TIMESTAMP_ID};
        std::memcpy(c,&h,sizeof(h));
        std::memcpy(c+WSA_CMSG_LEN(0),&id,sizeof(id));
        WSAMSG msg{};
        msg.lpBuffers = &buf;
        msg.dwBufferCount = 1;
        msg.Control = {udp::tx_space,c};
        r.control = udp::tx_space;
        if (!start(r,true)) return false;
        if (id > 1 && r.before - previous < (hz+4)/5) {
            r.after = r.before;
            r.status = "cadence";
            finish(r);
            return false;
        }
        ++sends;
        r.error = io.calls().send(msg,r.bytes);
        previous = r.after = io.now();
        r.status = r.error ? "error" : r.bytes == p.size() ? "sent" : "partial";
        return finish(r) && View(r.status) == "sent";
    }

    bool receive(UINT32 id, const Packet& expected) {
        for (unsigned k = 1; k <= udp::attempts; ++k) {
            Row w{"wait",id};
            w.tries = k;
            if (!start(w)) return false;
            const int ms = static_cast<int>((deadline - w.before)*1000/hz);
            w.error = io.wait(ms,w.flags);
            w.after = io.now();
            w.status = w.error ? "error" : w.flags == POLLRDNORM ? "ready" : "timeout";
            if (!finish(w) || View(w.status) != "ready" || io.verify()) return false;
            Row r{"rx",id};
            r.tries = k;
            Packet p{};
            WSABUF buf{32,p.data()};
            alignas(WSACMSGHDR) char c[udp::rx_space]{};
            WSAMSG msg{};
            msg.lpBuffers = &buf;
            msg.dwBufferCount = 1;
            msg.Control = {udp::rx_space,c};
            if (!start(r)) return false;
            ++reads;
            r.error = io.calls().receive(msg,r.bytes);
            r.after = io.now();
            if (r.error) r.status = r.error == WSAEWOULDBLOCK ? "empty" : "error";
            else {
                r.control = msg.Control.len;
                r.flags = msg.dwFlags;
                if (r.flags || r.bytes != p.size()) r.status = "shape";
                else if (!r.digest(p) || p != expected) r.status = "unowned";
                else r.status = udp::parse(c,r.control,r.raw);
            }
            if (!finish(r)) return false;
            const View status(r.status);
            if (status != "empty")
                return status == "raw" || status == "zero" || status == "absent";
        }
        return false;
    }
    int exchange(const Options& options, const Nonce& nonce) {
        bool ok{};
        if (!step("bind",[&]{return io.bind_pair();},ok) ||
            !step("prepare",[&]{return io.prepare();},ok)) return 2;
        TIMESTAMPING_CONFIG cfg{};
        cfg.Flags = TIMESTAMPING_FLAG_RX | TIMESTAMPING_FLAG_TX;
        cfg.TxTimestampsBuffered = udp::roster;
        Row r{"configure"};
        r.before = io.now();
        r.error = io.calls().control(SIO_TIMESTAMPING,&cfg,sizeof(cfg),nullptr,0,r.bytes);
        r.after = io.now();
        if (r.error || r.bytes) r.status = "error";
        if (!finish(r) || r.error || r.bytes) return 2;
        bool complete = lookup(unsent);
        for (UINT32 id = 1; complete && id <= options.count; ++id) {
            const auto payload = packet(nonce,id);
            complete = submit(id,payload) && lookup(id) && receive(id,payload);
        }
        return step("verify",[&]{return io.verify();},ok) && complete ? 3 : 1;
    }
public:
    Trial(Backend& backend, Tick frequency) : io(backend), hz(frequency) {}
    Trial(const Trial&) = delete;
    Trial& operator=(const Trial&) = delete;
    int execute(const Options& options, const Nonce& nonce) {
        if (hz < 1000 || hz > 10000000000LL || nonce == Nonce{} ||
            !options.count || options.count > udp::roster || sends || polls) return 2;
        if (io.print && (std::printf(
            "{\"op\":\"begin\",\"frequency\":%lld,\"count\":%u,\"client_port\":%u,"
            "\"peer_port\":%u,\"injected\":%s}\n", hz,options.count,options.client,
            options.peer,Backend::injected ? "true" : "false") < 0 || std::fflush(stdout)))
            return 2;
        bool started{}, opened{}, ok{};
        int result = 2;
        if (step("startup",[&]{return io.startup();},started) &&
            step("socket",[&]{return io.open();},opened)) result = exchange(options,nonce);
        if (opened && !step("close",[&]{return io.close();},ok)) result = 1;
        if (started && !step("cleanup",[&]{return io.cleanup();},ok)) result = 1;
        if (!output || (io.print && (std::printf(
            "{\"op\":\"end\",\"send_calls\":%u,\"poll_calls\":%u,"
            "\"receive_calls\":%u,\"exit\":%d}\n",sends,polls,reads,result) < 0 ||
            std::fflush(stdout)))) return 1;
        return result;
    }
};
} // namespace echo17
