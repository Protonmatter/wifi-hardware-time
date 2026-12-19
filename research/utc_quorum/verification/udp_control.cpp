// Standalone, separately authorized B4 only. Never built or run by udp_offline.
#include "udp_winsock.cpp"
#include <ws2tcpip.h>
#include <iphlpapi.h>
#include <bcrypt.h>
#include <charconv>
#include <cstdio>
#include <string_view>

namespace {
using namespace udp;
using View = std::string_view;
constexpr unsigned slots = 8;
constexpr Tick slot_ms = 750;
constexpr Tick spacing_ms = 200;
static_assert(slots == roster && attempts == 3);

struct Target {
    DWORD index{};
    UINT64 luid{};
    sockaddr_in local{}, peer{};
};

template<class T>
bool decimal(View text, T& value) {
    if (text.empty() || (text.size() > 1 && text[0] == '0')) return false;
    const auto end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data(), end, value);
    return parsed.ptr == end && parsed.ec == std::errc{};
}

// Decimal octets only. No name resolution or legacy IPv4 abbreviations.
bool address(View text, sockaddr_in& dest, bool external) {
    unsigned char a[4]{};
    for (int i = 0; i < 4; ++i) {
        const auto stop = text.find('.');
        if ((stop == View::npos) != (i == 3) || !decimal(text.substr(0, stop), a[i]))
            return false;
        if (i != 3) text.remove_prefix(stop + 1);
    }
    if (!a[0] || a[0] == 127 || a[0] >= 224 || (a[0] == 169 && a[1] == 254))
        return false;
    if (external && (a[0] == 10 || (a[0] == 100 && a[1] >= 64 && a[1] <= 127) ||
        (a[0] == 172 && a[1] >= 16 && a[1] <= 31) ||
        (a[0] == 192 && (a[1] == 168 || a[1] == 0 || a[1] == 88)) ||
        (a[0] == 198 && (a[1] == 18 || a[1] == 19 || a[1] == 51)) ||
        (a[0] == 203 && a[1] == 0 && a[2] == 113) || !a[3] || a[3] == 255))
        return false;
    dest.sin_family = AF_INET;
    std::memcpy(&dest.sin_addr, a, 4);
    return true;
}

bool arguments(int argc, const char* const* argv, Target& out) {
    USHORT port{};
    if (argc != 7 || View(argv[1]) != "--run-approved-echo" ||
        !decimal(argv[2], out.index) || !out.index || out.index > INT_MAX ||
        !decimal(argv[3], out.luid) || !out.luid ||
        !address(argv[4], out.local, false) || !address(argv[5], out.peer, true) ||
        out.local.sin_addr.s_addr == out.peer.sin_addr.s_addr ||
        !decimal(argv[6], port) || !port) return false;
    out.peer.sin_port = _byteswap_ushort(port);
    return true;
}

struct Path {
    MIB_IF_ROW2 nic{};
    MIB_IPFORWARD_ROW2 route{};
    SOCKADDR_INET source{};
    DWORD best{};
};

bool agrees(const Target& target, const Path& p, const Path& baseline) {
    const auto& n = p.nic;
    const auto& f = n.InterfaceAndOperStatusFlags;
    const auto& r = p.route;
    const auto& b = baseline.route;
    return target.index == p.best && n.InterfaceIndex == target.index &&
        n.InterfaceLuid.Value == target.luid && n.Type == IF_TYPE_IEEE80211 &&
        n.PhysicalMediumType == NdisPhysicalMediumNative802_11 &&
        f.HardwareInterface && !f.FilterInterface && !f.NotMediaConnected &&
        n.OperStatus == IfOperStatusUp && n.MediaConnectState == MediaConnectStateConnected &&
        IsEqualGUID(n.InterfaceGuid, baseline.nic.InterfaceGuid) &&
        IsEqualGUID(n.NetworkGuid, baseline.nic.NetworkGuid) &&
        p.source.si_family == AF_INET &&
        p.source.Ipv4.sin_addr.s_addr == target.local.sin_addr.s_addr &&
        r.InterfaceIndex == target.index && r.InterfaceLuid.Value == target.luid &&
        !r.Loopback && r.NextHop.si_family == AF_INET &&
        r.NextHop.Ipv4.sin_addr.s_addr == b.NextHop.Ipv4.sin_addr.s_addr &&
        r.DestinationPrefix.Prefix.si_family == AF_INET &&
        r.DestinationPrefix.PrefixLength == b.DestinationPrefix.PrefixLength &&
        r.DestinationPrefix.Prefix.Ipv4.sin_addr.s_addr ==
            b.DestinationPrefix.Prefix.Ipv4.sin_addr.s_addr &&
        r.Metric == b.Metric && r.Protocol == b.Protocol;
}

DWORD inspect(const Target& t, Path& p, const Path& baseline) {
    SOCKADDR_INET destination{};
    destination.Ipv4 = t.peer;
    destination.Ipv4.sin_port = 0;
    // Unrestricted best interface first. Never select Wi-Fi around a different route.
    DWORD err = GetBestInterfaceEx(reinterpret_cast<sockaddr*>(&destination), &p.best);
    if (err) return err;
    if (p.best != t.index) return ERROR_NETWORK_UNREACHABLE;
    p.nic.InterfaceIndex = t.index;
    err = GetIfEntry2Ex(MibIfEntryNormalWithoutStatistics, &p.nic);
    if (err) return err;
    err = GetBestRoute2(nullptr, t.index, nullptr, &destination, 0, &p.route, &p.source);
    if (err) return err;
    if (!agrees(t, p, baseline)) return ERROR_INVALID_DATA;
    MIB_UNICASTIPADDRESS_ROW source{};
    source.Address = p.source;
    source.InterfaceIndex = t.index;
    err = GetUnicastIpAddressEntry(&source);
    if (err) return err;
    if (source.InterfaceLuid.Value != t.luid || source.SkipAsSource ||
        source.DadState != IpDadStatePreferred) return ERROR_INVALID_ADDRESS;
    return 0;
}

Tick now() {
    LARGE_INTEGER t{};
    return QueryPerformanceCounter(&t) ? t.QuadPart : -1;
}

bool timely(Tick start, Tick end, Tick deadline) {
    return start >= 0 && start <= end && end < deadline;
}

bool spaced(Tick last, Tick next, Tick hz) {
    return last >= 0 && last <= next && next - last >= (spacing_ms * hz + 999) / 1000;
}

bool echo(const Record& r, Ticket sent) {
    return sent.id && r.key.id == sent.id && r.key.generation == sent.generation &&
        r.bytes == 12 && !r.error &&
        (View(r.status) == "raw" || View(r.status) == "absent" || View(r.status) == "zero");
}

int self_test() {
    const char* args[] = {"test", "--run-approved-echo", "3", "42",
                          "10.0.0.2", "1.2.3.4", "1234"};
    Target t;
    if (!arguments(7, args, t) || arguments(6, args, t) ||
        t.peer.sin_port != _byteswap_ushort(1234)) return 1;
    for (const char* s : {"", "0", "-1", "01", "1x", "65536", " 2"}) {
        args[6] = s;
        Target bad;
        if (arguments(7, args, bad)) return 1;
    }
    for (auto text : {"localhost", "1.2.3.4.", "1.2.3", "1.2.003.4", "10.0.0.2",
                      "127.0.0.1", "169.254.1.2", "224.0.0.1", "192.168.1.1",
                      "255.255.255.255", "256.1.1.1", "1.2.3.255"}) {
        sockaddr_in addr{};
        if (address(text, addr, true)) return 1;
    }
    Path base{};
    base.best = base.nic.InterfaceIndex = base.route.InterfaceIndex = t.index;
    base.nic.InterfaceLuid.Value = base.route.InterfaceLuid.Value = t.luid;
    base.nic.Type = IF_TYPE_IEEE80211;
    base.nic.PhysicalMediumType = NdisPhysicalMediumNative802_11;
    base.nic.InterfaceAndOperStatusFlags.HardwareInterface = TRUE;
    base.nic.OperStatus = IfOperStatusUp;
    base.nic.MediaConnectState = MediaConnectStateConnected;
    base.source.Ipv4 = t.local;
    base.route.NextHop.si_family = base.route.DestinationPrefix.Prefix.si_family = AF_INET;
    if (!agrees(t, base, base)) return 1;
    for (int i = 0; i < 9; ++i) {
        Path changed = base;
        switch (i) {
            case 0: ++changed.best; break;
            case 1: ++changed.nic.InterfaceLuid.Value; break;
            case 2: changed.nic.OperStatus = IfOperStatusDown; break;
            case 3: ++changed.source.Ipv4.sin_addr.s_addr; break;
            case 4: ++changed.route.NextHop.Ipv4.sin_addr.s_addr; break;
            case 5: ++changed.nic.NetworkGuid.Data1; break;
            case 6: changed.nic.Type = IF_TYPE_ETHERNET_CSMACD; break;
            case 7: ++changed.route.InterfaceIndex; break;
            case 8: ++changed.route.DestinationPrefix.PrefixLength; break;
        }
        if (agrees(t, changed, base)) return 1;
    }
    Record r{"absent", {9, 1}, 1, 2, 0, 12};
    if (!echo(r, {9, 1}) || echo(r, {9, 2}) || echo(r, {8, 1})) return 1;
    r.status = "empty";
    if (echo(r, {9, 1}) || !timely(1, 9, 10) || timely(1, 10, 10) ||
        timely(1, 0, 10) || spaced(5, 205, 1001) || !spaced(5, 206, 1001)) return 1;
    std::puts("offline argument, route, echo, cadence and deadline controls passed");
    return 0;
}

struct Run {
    Tick hz{}, last{};
    unsigned sends{}, polls{}, reads{};
    bool final_route{}, output_ok = true;

    bool log(const char* op, const Record& r, Tick deadline = 0) {
        const int rc = std::printf(
            "{\"op\":\"%s\",\"id\":%u,\"before\":%lld,\"after\":%lld,"
            "\"status\":\"%s\",\"error\":%d,\"bytes\":%lu,\"control\":%lu,"
            "\"flags\":%lu,\"raw\":%llu,\"tries\":%u,\"deadline\":%lld}\n",
            op, r.key.id, r.before, r.after, r.status, r.error, r.bytes,
            r.ancillary, r.flags, r.raw, r.tries, deadline);
        output_ok = output_ok && rc > 0 && std::fflush(stdout) == 0;
        const bool valid = output_ok && r.before >= last && r.after >= r.before;
        last = r.after;
        return valid;
    }

    bool step(const char* op, Tick start, int err) {
        return log(op, {err ? "error" : "ok", {}, start, now(), err}) && !err;
    }

    bool route(const Target& t, const Path& baseline, SOCKET socket, const sockaddr_in& local) {
        const Tick start = now();
        Path current{};
        DWORD err = inspect(t, current, baseline);
        sockaddr_in address{};
        int len = sizeof(address);
        if (!err && getsockname(socket, reinterpret_cast<sockaddr*>(&address), &len))
            err = WSAGetLastError();
        if (!err && (len != sizeof(address) || !same(local, address)))
            err = ERROR_INVALID_ADDRESS;
        if (!err) err = Winsock(socket).verify_peer(t.peer);
        return step("route_binding", start, static_cast<int>(err));
    }

    bool exchange(Session& session, SOCKET socket, Tick earliest, Tick deadline, Tick& last_send) {
        const auto sent = session.submit(deadline, earliest);
        sends = session.sent_count();
        if (!log("send", sent, deadline) || View(sent.status) != "sent" ||
            !timely(sent.before, sent.after, deadline)) return false;
        last_send = sent.after;
        for (unsigned i = 0; i < attempts; ++i) {
            if (i) Sleep(i == 1 ? 1 : 4);
            const auto stamp = session.poll(sent.key);
            polls = session.polled_count();
            if (!log("tx", stamp, deadline) || !timely(stamp.before, stamp.after, deadline))
                return false;
            const View status(stamp.status);
            if (status == "raw" || status == "zero" || status == "missing") break;
            if (status != "pending") return false;
        }
        for (unsigned i = 0; i < attempts && reads < slots * attempts; ++i) {
            const Tick start = now();
            if (start < last || start >= deadline) {
                log("wait", {start < last ? "clock" : "expired", sent.key, start, start}, deadline);
                return false;
            }
            const int ms = static_cast<int>((deadline - start) * 1000 / hz);
            WSAPOLLFD p{socket, POLLRDNORM, 0};
            const int count = WSAPoll(&p, 1, ms);
            const int err = count < 0 ? WSAGetLastError() : 0;
            const Tick end = now();
            const bool input = count == 1 && p.revents == POLLRDNORM;
            Record wait{input ? "ready" : count == 0 ? "timeout" : "error",
                        sent.key, start, end, err};
            wait.flags = static_cast<DWORD>(p.revents);
            if (!log("wait", wait, deadline) || !input || !timely(start, end, deadline)) return false;
            const Tick check = now();
            if (!timely(end, check, deadline)) {
                log("rx", {check < end ? "clock" : "expired", sent.key, check, check}, deadline);
                return false;
            }
            auto reply = session.receive();
            reads = session.received_count();
            if (!log("rx", reply, deadline) || !timely(reply.before, reply.after, deadline)) return false;
            if (View(reply.status) != "empty") return echo(reply, sent.key);
        }
        return false;
    }

    int connected(const Target& t, SOCKET socket, const Path& baseline) {
        const Tick start = now();
        BOOL exclusive = TRUE;
        u_long nonblocking = 1;
        const DWORD index = _byteswap_ulong(t.index);
        if (setsockopt(socket, SOL_SOCKET, SO_EXCLUSIVEADDRUSE,
                       reinterpret_cast<const char*>(&exclusive), sizeof(exclusive)) ||
            setsockopt(socket, IPPROTO_IP, IP_UNICAST_IF,
                       reinterpret_cast<const char*>(&index), sizeof(index)) ||
            ioctlsocket(socket, FIONBIO, &nonblocking) ||
            bind(socket, reinterpret_cast<const sockaddr*>(&t.local), sizeof(t.local)) ||
            connect(socket, reinterpret_cast<const sockaddr*>(&t.peer), sizeof(t.peer))) {
            step("bind_connect", start, WSAGetLastError());
            return 2;
        }
        sockaddr_in local{};
        int len = sizeof(local);
        const int err = getsockname(socket, reinterpret_cast<sockaddr*>(&local), &len)
            ? WSAGetLastError() : 0;
        if (!step("bind_connect", start, err) || len != sizeof(local) || !local.sin_port ||
            local.sin_addr.s_addr != t.local.sin_addr.s_addr) return 2;
        UINT64 nonce{};
        if (BCryptGenRandom(nullptr, reinterpret_cast<PUCHAR>(&nonce), sizeof(nonce),
                            BCRYPT_USE_SYSTEM_PREFERRED_RNG) != 0 || !nonce) return 2;
        Winsock calls(socket);
        Session session(calls, nonce);
        const auto cfg = session.open(local, t.peer, slots);
        if (!log("configure", cfg) || View(cfg.status) != "configured") return 2;
        Tick previous{};
        bool complete = true;
        for (unsigned i = 0; i < slots; ++i) {
            if (i && !spaced(previous, now(), hz)) Sleep(201);
            if (!route(t, baseline, socket, local)) { complete = false; break; }
            const Tick tick = now();
            if (tick < last || (i && !spaced(previous, tick, hz)) ||
                tick > LLONG_MAX - hz ||
                !exchange(session, socket, tick, tick + slot_ms * hz / 1000, previous)) {
                complete = false;
                break;
            }
        }
        final_route = route(t, baseline, socket, local);
        return final_route && complete && sends == slots ? 3 : 1;
    }

    int execute(const Target& t) {
        Path baseline{};
        Tick start = now();
        if (!step("initial_route", start, static_cast<int>(inspect(t, baseline, baseline)))) return 2;
        start = now();
        SOCKET socket = WSASocketW(AF_INET, SOCK_DGRAM, IPPROTO_UDP,
                                   nullptr, 0, WSA_FLAG_NO_HANDLE_INHERIT);
        if (socket == INVALID_SOCKET) {
            step("socket", start, WSAGetLastError());
            return 2;
        }
        int status = step("socket", start, 0) ? connected(t, socket, baseline) : 2;
        start = now();
        if (!step("close", start, closesocket(socket) ? WSAGetLastError() : 0)) status = 1;
        return status;
    }
};
} // namespace

int main(int argc, char** argv) {
    if (argc == 2 && View(argv[1]) == "--self-test") return self_test();
    Target target;
    if (!arguments(argc, argv, target)) return 2;
    LARGE_INTEGER hz{};
    if (!QueryPerformanceFrequency(&hz) || hz.QuadPart < 1000 || hz.QuadPart > 10000000000LL)
        return 2;
    Run run;
    run.hz = hz.QuadPart;
    if (std::printf("{\"op\":\"begin\",\"frequency\":%lld}\n", run.hz) < 0 ||
        std::fflush(stdout)) return 2;
    WSADATA data{};
    const auto start = now();
    const int err = WSAStartup(MAKEWORD(2, 2), &data);
    const bool ok = run.step("startup", start, err);
    int result = ok ? run.execute(target) : 2;
    if (!err) {
        const auto finish = now();
        if (!run.step("cleanup", finish, WSACleanup() ? WSAGetLastError() : 0)) result = 1;
    }
    if (std::printf("{\"op\":\"end\",\"send_calls\":%u,\"receive_calls\":%u,"
                    "\"poll_calls\":%u,\"final_route\":%s,\"exit\":%d}\n",
                    run.sends, run.reads, run.polls, run.final_route ? "true":"false",
                    result) < 0 || std::fflush(stdout)) return 1;
    return result;
}
