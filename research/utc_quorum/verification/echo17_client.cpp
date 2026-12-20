// B14.17B. Only the separate, explicitly approved supervisor may run this image.
#include "echo17.hpp"
#include "udp_winsock.cpp"
#include <fcntl.h>
#include <io.h>
#include <optional>

namespace echo17_client {
using namespace echo17;

int failure() {
    const int e = WSAGetLastError();
    return e ? e : WSAEINVAL;
}

sockaddr_in loopback(unsigned port) {
    sockaddr_in value{};
    value.sin_family = AF_INET;
    value.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    value.sin_port = htons(static_cast<u_short>(port));
    return value;
}

struct Local {
    static constexpr bool print = true, injected = false;
    SOCKET handle = INVALID_SOCKET;
    std::optional<udp::Winsock> bridge;
    sockaddr_in client{}, peer{};
    Options options;
    explicit Local(Options o) : options(o) {}
    Tick now() const {
        LARGE_INTEGER t{};
        return QueryPerformanceCounter(&t) ? t.QuadPart : -1;
    }
    bool log(const Row& r) { return r.print(); }
    void pause(unsigned ms) { Sleep(ms); }
    int startup() {
        WSADATA data{};
        return WSAStartup(MAKEWORD(2,2),&data);
    }
    int open() {
        client = loopback(options.client);
        peer = loopback(options.peer);
        handle = WSASocketW(AF_INET,SOCK_DGRAM,IPPROTO_UDP,nullptr,0,WSA_FLAG_NO_HANDLE_INHERIT);
        if (handle == INVALID_SOCKET) return failure();
        bridge.emplace(handle);
        return 0;
    }
    udp::Calls& calls() { return *bridge; }
    int verify() {
        sockaddr_in address{};
        int len = sizeof(address);
        if (getsockname(handle,reinterpret_cast<sockaddr*>(&address),&len)) return failure();
        if (len != sizeof(address) || !udp::same(client,address)) return WSAEADDRNOTAVAIL;
        return calls().verify_peer(peer);
    }
    int bind_pair() {
        BOOL exclusive = TRUE;
        u_long enabled = 1;
        if (setsockopt(handle,SOL_SOCKET,SO_EXCLUSIVEADDRUSE,
                       reinterpret_cast<const char*>(&exclusive),sizeof(exclusive)) ||
            ioctlsocket(handle,FIONBIO,&enabled) ||
            bind(handle,reinterpret_cast<const sockaddr*>(&client),sizeof(client)) ||
            connect(handle,reinterpret_cast<const sockaddr*>(&peer),sizeof(peer))) return failure();
        return verify();
    }
    int prepare() { return calls().prepare(client,peer); }
    int wait(int ms, DWORD& flags) {
        WSAPOLLFD p{handle,POLLRDNORM,0};
        const int rc = WSAPoll(&p,1,ms);
        if (rc < 0) return failure();
        flags = static_cast<DWORD>(p.revents);
        if (!rc && !flags) return 0;
        return rc == 1 && flags == POLLRDNORM ? 0 : WSAEINVAL;
    }
    int close() { return closesocket(handle) ? failure() : 0; }
    int cleanup() { return WSACleanup() ? failure() : 0; }
};
} // namespace

int main(int argc, char** argv) {
    using namespace echo17_client;
    Options options;
    if (!arguments(argc,argv,options) ||
        GetFileType(GetStdHandle(STD_INPUT_HANDLE)) != FILE_TYPE_PIPE ||
        GetFileType(GetStdHandle(STD_OUTPUT_HANDLE)) != FILE_TYPE_PIPE ||
        _setmode(_fileno(stdin),_O_BINARY) == -1) return 2;
    char input[34]{};
    const size_t n = std::fread(input,1,sizeof(input),stdin);
    Nonce nonce{};
    if (!std::feof(stdin) || std::ferror(stdin) || !decode(View(input,n),nonce)) return 2;
    LARGE_INTEGER hz{};
    if (!QueryPerformanceFrequency(&hz)) return 2;
    Local io(options);
    return Trial<Local>(io,hz.QuadPart).execute(options,nonce);
}
