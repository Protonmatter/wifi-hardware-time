// Generated SDK-shape inputs only. This executable does not link Winsock.
#include "echo17.hpp"
#include <vector>

namespace echo17_fixture {
using namespace echo17;
enum class Case {
    normal, untouched, collision, partial, width, poisoned, missing, delayed,
    unknown, fatal, config, peer, short_send, before, late_wait, late_rx, late_tx,
    timeout, flags, wrong_id, replay, stale, malformed, duplicate, empty, zero, absent,
    short_rx, cadence, late_send, cleanup, broken_log, max_count
};
struct Fake final : udp::Calls {
    static constexpr bool injected = true;
    bool print = false, valid = true;
    Case scenario;
    Tick t = 1000000;
    Packet payload{};
    UINT32 sent{};
    unsigned tries{}, received{}, closed{}, cleaned{};
    std::vector<Row> rows;
    explicit Fake(Case c) : scenario(c) {}
    Tick now() override { const auto result = t; t += 100; return result; }
    bool log(const Row& r) {
        rows.push_back(r);
        if (scenario == Case::broken_log && View(r.op) == "send") return false;
        return !print || r.print();
    }
    void pause(unsigned ms) { if (scenario != Case::cadence) t += ms*10000LL; }
    int startup() { return 0; }
    int open() { return 0; }
    int close() { ++closed; return 0; }
    int cleanup() { ++cleaned; return scenario == Case::cleanup ? WSAEINVAL : 0; }
    int bind_pair() { return 0; }
    int verify() { return scenario == Case::peer ? WSAENOTCONN : 0; }
    int prepare() { return 0; }
    udp::Calls& calls() { return *this; }
    int prepare(const sockaddr_in&,const sockaddr_in&) override { return 0; }
    int verify_peer(const sockaddr_in&) override { return verify(); }
    int wait(int ms, DWORD& flags) {
        valid &= ms >= 0 && ms <= 750;
        flags = scenario == Case::timeout ? 0 : POLLRDNORM;
        if (scenario == Case::late_wait) t += 7500000;
        return 0;
    }
    int control(DWORD code, void* in, DWORD n, void* out, DWORD m, DWORD& bytes) override {
        if (code == SIO_TIMESTAMPING) {
            auto cfg = static_cast<TIMESTAMPING_CONFIG*>(in);
            valid &= n == sizeof(*cfg) && !out && !m && cfg->TxTimestampsBuffered == 8 &&
                    cfg->Flags == (TIMESTAMPING_FLAG_TX | TIMESTAMPING_FLAG_RX);
            return scenario == Case::config ? WSAEINVAL : 0;
        }
        auto id = *static_cast<UINT32*>(in);
        auto& word = *static_cast<UINT64*>(out);
        valid &= code == SIO_GET_TX_TIMESTAMP && n == 4 && m == 8 && bytes == poison &&
                 id == (sent ? sent : unsent) && word == sentinel(id,++tries);
        if (!sent) return scenario == Case::unknown ? WSAEINVAL : WSAEWOULDBLOCK;
        if (scenario == Case::missing) return WSAEWOULDBLOCK;
        if (scenario == Case::fatal) return WSAENOTSOCK;
        if (scenario == Case::poisoned && tries == 1) {
            word = 101;
            bytes = 8;
            return WSAEWOULDBLOCK;
        }
        bytes = 8;
        if (scenario == Case::untouched) return 0;
        if (scenario == Case::collision) { word = sentinel(unsent,1); return 0; }
        if (scenario == Case::partial) { std::memset(out,0,4); return 0; }
        if (scenario == Case::width) bytes = 4;
        if (scenario == Case::late_tx) t = rows.back().deadline;
        if (scenario == Case::delayed) t += 20000;
        word = sent == 1 && scenario != Case::delayed ? 0 : static_cast<UINT64>(t - 50);
        return 0;
    }
    int send(WSAMSG& msg, DWORD& bytes) override {
        ++sent;
        tries = 0;
        WSACMSGHDR h{};
        UINT32 id{};
        std::memcpy(&h,msg.Control.buf,sizeof(h));
        std::memcpy(&id,msg.Control.buf + WSA_CMSG_LEN(0),4);
        valid &= !msg.name && !msg.namelen && !msg.dwFlags && msg.dwBufferCount == 1 &&
            msg.lpBuffers->len == 32 && msg.Control.len == WSA_CMSG_SPACE(4) &&
            h.cmsg_len == WSA_CMSG_LEN(4) && h.cmsg_level == SOL_SOCKET &&
            h.cmsg_type == SO_TIMESTAMP_ID && id == sent;
        std::memcpy(payload.data(),msg.lpBuffers->buf,32);
        bytes = scenario == Case::short_send ? 31 : 32;
        if (scenario == Case::before) t -= 101;
        if (scenario == Case::late_send) t += 7499900;
        return 0;
    }
    int receive(WSAMSG& msg, DWORD& bytes) override {
        ++received;
        valid &= msg.dwBufferCount == 1 && msg.lpBuffers->len == 32 &&
                 msg.Control.len == udp::rx_space && !msg.name && !msg.namelen;
        if (scenario == Case::empty) return WSAEWOULDBLOCK;
        if (scenario == Case::flags) msg.dwFlags = MSG_CTRUNC;
        if (scenario == Case::late_rx) t = rows.back().deadline;
        if (scenario == Case::wrong_id) payload[24] ^= 1;
        if (scenario == Case::stale) payload[8] ^= 1;
        if (scenario == Case::replay && sent > 1) {
            payload[24] = 1;
            payload[28] = static_cast<char>(0xfe);
        }
        std::memcpy(msg.lpBuffers->buf,payload.data(),32);
        bytes = scenario == Case::short_rx ? 31 : 32;
        WSACMSGHDR h{WSA_CMSG_LEN(8),SOL_SOCKET,SO_TIMESTAMP};
        const UINT64 value = scenario == Case::zero ? 0 : 9123456;
        auto* c = msg.Control.buf;
        std::memcpy(c,&h,sizeof(h));
        std::memcpy(c+WSA_CMSG_LEN(0),&value,8);
        msg.Control.len = WSA_CMSG_SPACE(8);
        if (scenario == Case::absent) msg.Control.len = 0;
        if (scenario == Case::malformed) ++msg.Control.len;
        if (scenario == Case::duplicate) {
            std::memcpy(c+msg.Control.len,c,msg.Control.len);
            msg.Control.len *= 2;
        }
        return 0;
    }
    int run() {
        Nonce nonce{};
        for (unsigned i = 0; i < nonce.size(); ++i) nonce[i] = static_cast<unsigned char>(i);
        return Trial<Fake>(*this,10000000).execute(
            {55117,55118,scenario == Case::max_count ? 8u : 2u},nonce);
    }
};

bool cases() {
    using C = Case;
    struct Check { C mode; int result; unsigned sends; const char* op; const char* status; };
    const Check checks[]{
        {C::normal,3,2,"tx","zero"}, {C::untouched,3,2,"tx","sentinel"},
        {C::collision,3,2,"tx","sentinel"}, {C::partial,3,2,"tx","opaque"},
        {C::width,1,1,"tx","width"}, {C::poisoned,3,2,"tx","pending"},
        {C::missing,3,2,"tx","missing"}, {C::delayed,3,2,"tx","opaque"},
        {C::unknown,3,2,"unsent","rejected"}, {C::fatal,1,1,"tx","error"},
        {C::config,2,0,"configure","error"}, {C::peer,1,0,"verify","error"},
        {C::short_send,1,1,"send","partial"}, {C::before,1,1,"send","clock"},
        {C::late_wait,1,1,"wait","late"}, {C::late_rx,1,1,"rx","late"},
        {C::late_tx,1,1,"tx","late"}, {C::timeout,1,1,"wait","timeout"},
        {C::flags,1,1,"rx","shape"}, {C::wrong_id,1,1,"rx","unowned"},
        {C::replay,1,2,"rx","unowned"}, {C::stale,1,1,"rx","unowned"},
        {C::malformed,1,1,"rx","header"}, {C::duplicate,1,1,"rx","duplicate"},
        {C::empty,1,1,"rx","empty"}, {C::zero,3,2,"rx","zero"},
        {C::absent,3,2,"rx","absent"}, {C::short_rx,1,1,"rx","shape"},
        {C::cadence,1,1,"send","cadence"}, {C::late_send,1,1,"send","late"},
        {C::cleanup,1,2,"cleanup","error"}, {C::broken_log,1,1,"send","sent"},
        {C::max_count,3,8,"rx","raw"}
    };
    for (auto test : checks) {
        Fake f(test.mode);
        const int result = f.run();
        bool hit = false;
        for (const auto& r : f.rows) {
            if (View(r.op) != test.op || View(r.status) != test.status) continue;
            if (test.mode == C::untouched && r.raw != r.initial) return false;
            if (test.mode == C::partial && r.raw != (r.initial & 0xffffffff00000000ULL)) return false;
            if (test.mode == C::poisoned && (r.raw != 101 || r.bytes != 8)) return false;
            if (test.mode == C::missing && r.tries != 3) return false;
            if (test.mode == C::delayed && (r.after-r.before != 20100 ||
                    r.raw != static_cast<UINT64>(r.after-50))) return false;
            hit = true;
        }
        if (result != test.result || !f.valid || f.closed != 1 || f.cleaned != 1 ||
            f.sent != test.sends || !hit || (test.mode == C::empty && f.received != 3)) {
            std::fprintf(stderr,"fixture failed at %s/%s\n",test.op,test.status);
            return false;
        }
    }
    Options o;
    const char* args[]{"fixture","--approved-loopback","49152","65535","8"};
    if (!arguments(5,args,o) || arguments(4,args,o)) return false;
    for (auto bad : {"0","9","01","-1","1x",""}) {
        args[4] = bad;
        if (arguments(5,args,o)) return false;
    }
    args[4] = "1";
    for (auto bad : {"49151","65535","65536","127.0.0.1"}) {
        args[2] = bad;
        if (arguments(5,args,o)) return false;
    }
    Nonce nonce{};
    return decode("000102030405060708090a0b0c0d0e0f\n",nonce) &&
        !decode("00000000000000000000000000000000\n",nonce) &&
        !decode("000102030405060708090a0b0c0d0e0F\n",nonce) &&
        !decode("000102030405060708090a0b0c0d0e0f",nonce);
}
} // namespace
int main(int argc, char** argv) {
    using namespace echo17_fixture;
    if (argc == 2 && View(argv[1]) == "--ledger") {
        Fake f(Case::normal);
        f.print = true;
        return f.run() == 3 && f.valid ? 0 : 1;
    }
    if (argc != 1) return 2;
    if (!cases()) return 1;
    std::puts("33 trials and argument controls passed");
    return 0;
}
