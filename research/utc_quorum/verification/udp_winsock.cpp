// Link check only. There is no executable live mode or socket creation here.
#include "udp_timestamp.hpp"

namespace udp {
class Winsock final : public Calls {
    SOCKET socket_;
    LPFN_WSARECVMSG recv_{};

    static int error(int rc) {
        if (rc == 0) return 0;
        const int e = WSAGetLastError();
        return e ? e : WSAEINVAL;
    }
public:
    explicit Winsock(SOCKET borrowed) : socket_(borrowed) {}
    Tick now() override {
        LARGE_INTEGER t{};
        return QueryPerformanceCounter(&t) ? t.QuadPart : -1;
    }
    int verify_peer(const sockaddr_in& peer) override {
        sockaddr_in address{};
        int n = sizeof(address);
        const int e = error(getpeername(socket_, reinterpret_cast<sockaddr*>(&address), &n));
        if (e) return e;
        return n == sizeof(address) && same(peer, address) ? 0 : WSAENOTCONN;
    }
    int prepare(const sockaddr_in& local, const sockaddr_in& peer) override {
        WSAPROTOCOL_INFOW info{};
        int n = sizeof(info);
        int e = error(getsockopt(socket_, SOL_SOCKET, SO_PROTOCOL_INFOW,
                                 reinterpret_cast<char*>(&info), &n));
        if (e) return e;
        if (n != sizeof(info) || info.iAddressFamily != AF_INET ||
            info.iSocketType != SOCK_DGRAM || info.iProtocol != IPPROTO_UDP)
            return WSAEPROTONOSUPPORT;
        sockaddr_in address{};
        auto* addr = reinterpret_cast<sockaddr*>(&address);
        n = sizeof(address);
        e = error(getsockname(socket_, addr, &n));
        if (e) return e;
        if (n != sizeof(address) || !same(local, address)) return WSAEADDRNOTAVAIL;
        e = verify_peer(peer);
        if (e) return e;
        // Reassert nonblocking mode only on the dedicated borrowed socket.
        u_long enabled = 1;
        e = error(ioctlsocket(socket_, FIONBIO, &enabled));
        if (e) return e;
        GUID guid = WSAID_WSARECVMSG;
        DWORD bytes{};
        e = control(SIO_GET_EXTENSION_FUNCTION_POINTER, &guid, sizeof(guid),
                    &recv_, sizeof(recv_), bytes);
        if (e) return e;
        return bytes == sizeof(recv_) && recv_ ? 0 : WSAEOPNOTSUPP;
    }
    int control(DWORD code, void* in, DWORD n, void* out, DWORD m, DWORD& bytes) override {
        return error(WSAIoctl(socket_, code, in, n, out, m, &bytes, nullptr, nullptr));
    }
    int send(WSAMSG& msg, DWORD& bytes) override {
        return error(WSASendMsg(socket_, &msg, 0, &bytes, nullptr, nullptr));
    }
    int receive(WSAMSG& msg, DWORD& bytes) override {
        return error(recv_(socket_, &msg, &bytes, nullptr, nullptr));
    }
};

// Same-toolchain C++ boundary. Exclusive fresh socket, route/interface binding,
// authorization and closing the socket on *every* outcome belong to its owner.
__declspec(dllexport) Record with_session(SOCKET fresh, UINT64 generation,
        const sockaddr_in& local, const sockaddr_in& peer, USHORT capacity,
        void (*consume)(Session&)) {
    if (fresh == INVALID_SOCKET || !consume) return {"contract"};
    Winsock calls(fresh);
    Session run(calls, generation);
    auto configured = run.open(local, peer, capacity);
    if (std::strcmp(configured.status, "configured") == 0) consume(run);
    return configured;
}
} // namespace udp
