// Standalone offline experiment. Compile the pinned B14.7 reference unchanged.
#define main b147_offline_entry
#include "station_handoff.cpp"
#undef main
#include <memory>
#include <stdexcept>
#include <vector>
#ifdef _WIN32
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

namespace notification {
enum Arm { stream, condition, event, preposted };
void check(bool ok) {
    if (!ok) throw std::runtime_error("notification failure");
}

class Signal {
#ifdef _WIN32
    HANDLE handle = CreateEventW(nullptr, FALSE, FALSE, nullptr);
public:
    Signal() { check(handle != nullptr); }
    ~Signal() { CloseHandle(handle); }
    bool post() const { return SetEvent(handle) != FALSE; }
    bool consume(bool poll) const {
        return WaitForSingleObject(handle, poll ? 0 : 30000) == WAIT_OBJECT_0;
    }
    bool empty() const { return WaitForSingleObject(handle, 0) == WAIT_TIMEOUT; }
#else
public:
    Signal() { throw std::runtime_error("Windows event unavailable"); }
    bool post() const { return false; }
    bool consume(bool) const { return false; }
    bool empty() const { return false; }
#endif
    Signal(const Signal&) = delete;
    Signal& operator=(const Signal&) = delete;
};

struct Packet {
    Word ticket = 0;
    std::size_t size = 0;
    std::array<Event, capacity> data{};
    void load(const Script& source, std::size_t n, Word key) {
        ticket = key;
        size = n;
        if (n <= capacity) std::copy_n(source.begin(), n, data.begin());
    }
    Outcome evaluate(bool archive) const {
        if (size > capacity) return {overflow, true};
        Owner owner;
        for (std::size_t i = 0; i < size; ++i) owner.accept(data[i]);
        return owner.finish(archive);
    }
};

struct Marks {
    Time before{}, after{}, first{}, handled{};
    Outcome answer{};
};

// Single producer and one job in flight. The wake conveys no payload identity.
class Mailbox {
    std::mutex mutex;
    std::condition_variable arrive, state;
    std::unique_ptr<Signal> signal;
    const bool archive;
    bool enrolled = false, pending = false, closing = false, failed = false;
    Word ack = 0;
    Packet packet;
    Marks result;
    std::thread thread;

    void run() {
        std::unique_lock<std::mutex> lock(mutex);
        while (!closing) {
            enrolled = true;
            state.notify_one();
            bool ok = true;
            if (signal) {
                lock.unlock();
                ok = signal->consume(false);
                lock.lock();
            } else {
                ok = arrive.wait_for(lock,std::chrono::seconds(30),[this]{return closing || pending;});
            }
            if (closing) break;
            if (!ok || !pending || packet.ticket != ack + 1) {
                failed = true;
                state.notify_one();
                return;
            }
            result.first = Clock::now();
            lock.unlock();
            // The sender cannot touch the packet again before receiving this ticket.
            result.answer = packet.evaluate(archive);
            result.handled = Clock::now();
            lock.lock();
            ack = packet.ticket;
            pending = false;
            state.notify_one();
        }
    }
public:
    Mailbox(bool use_event, bool archived)
        : signal(use_event ? std::make_unique<Signal>() : nullptr),
          archive(archived), thread(&Mailbox::run,this) {}
    Mailbox(const Mailbox&) = delete;
    Mailbox& operator=(const Mailbox&) = delete;
    ~Mailbox() {
        {
            std::lock_guard<std::mutex> lock(mutex);
            closing = true;
        }
        if (signal) signal->post();
        else arrive.notify_one();
        thread.join();
    }
    void arm() {
        std::unique_lock<std::mutex> lock(mutex);
        check(state.wait_for(lock,std::chrono::seconds(10),[this]{return enrolled || failed;}));
        check(!failed && !pending && !closing);
    }
    Marks send(const Script& events, std::size_t n, Word id) {
        std::unique_lock<std::mutex> lock(mutex);
        check(enrolled && !pending && !failed && id == ack + 1);
        enrolled = false;
        packet.load(events,n,id);
        pending = true;
        result.before = Clock::now();
        if (signal) check(signal->post());
        else arrive.notify_one();
        result.after = Clock::now();
        check(state.wait_for(lock,std::chrono::seconds(10),[this,id]{return ack == id || failed;}));
        check(!failed && !pending && ack == id && packet.ticket == id);
        return result;
    }
};

class Path {
    const bool archive;
    std::unique_ptr<Channel> original;
    std::unique_ptr<Mailbox> mailbox;
    std::unique_ptr<Signal> local;
    Word ticket = 0;
    Packet packet;
public:
    Path(Arm arm, bool historical) : archive(historical) {
        if (arm == stream) original = std::make_unique<Channel>(archive);
        else if (arm == preposted) local = std::make_unique<Signal>();
        else mailbox = std::make_unique<Mailbox>(arm == event,archive);
    }
    void prepare() {
        if (mailbox) mailbox->arm();
    }
    Marks send(const Script& inputs, std::size_t n) {
        ++ticket;
        if (mailbox) return mailbox->send(inputs,n,ticket);
        Marks r;
        if (original) {
            auto response = original->deliver(inputs.data(),n);
            r.first = response.first;
            r.handled = response.finished;
            r.answer = response.result;
        } else {
            packet.load(inputs,n,ticket);
            r.before = Clock::now();
            check(local->post());
            r.after = Clock::now();
            check(local->consume(true));
            r.first = Clock::now();
            r.answer = packet.evaluate(archive);
            r.handled = Clock::now();
        }
        return r;
    }
    void verify_empty() const { if (local) check(local->empty()); }
};

bool equal(const Outcome& a, const Outcome& b) {
    return a.code == b.code && a.pending == b.pending && a.center == b.center &&
           a.width == b.width && a.radius == b.radius;
}

int verify(bool archive) {
    Word count;
    if (!(std::cin >> count) || count < 1 || count > 16384) return 2;
    std::vector<std::unique_ptr<Path>> paths;
    for (auto arm : {stream,condition}) paths.push_back(std::make_unique<Path>(arm,archive));
#ifdef _WIN32
    for (auto arm : {event,preposted}) paths.push_back(std::make_unique<Path>(arm,archive));
#endif
    for (Word i = 0; i < count; ++i) {
        Script inputs{};
        std::size_t n;
        if (!parse(inputs,n)) return 2;
        Outcome reference{};
        for (auto& p : paths) {
            p->prepare();
            const auto r = p->send(inputs,n).answer;
            p->verify_empty();
            if (p == paths.front()) reference = r;
            else if (!equal(r,reference)) return 1;
        }
        std::cout << reference.code << ' ' << reference.pending << ' ' << reference.center
                  << ' ' << reference.width << ' ' << reference.radius << '\n';
    }
    std::cin >> std::ws;
    return std::cin.eof() && std::cout.good() ? 0 : 2;
}

#ifdef _WIN32
int measure(bool smoke) {
    Script cases[2]{};
    std::size_t length[2]{};
    for (std::size_t i=0; i<2; ++i)
        if (!parse(cases[i],length[i]) || length[i] != 8) return 2;
    std::cin >> std::ws;
    LARGE_INTEGER hz{};
    if (!std::cin.eof() || !QueryPerformanceFrequency(&hz) || hz.QuadPart <= 0) return 2;
    static_assert(Clock::is_steady && Clock::period::num == 1 && Clock::period::den == 1000000000);
    constexpr int order[4] = {0,1,3,2};
    const Word interval = smoke ? 1000000 : 200000000;
    using Row = std::array<Word,13>;
    std::vector<Row> records;
    records.reserve(48*(410+27));
    for (int phase=0; phase<2; ++phase) {
        const int count = smoke ? 3 : (phase ? 27 : 410);
        for (int round=0; round<12; ++round) {
            for (int column=0; column<4; ++column) {
                auto arm=static_cast<Arm>((order[column]+round)%4);
                Path path(arm,false);
                Word index=0;
                const Time origin=Clock::now();
                for (int i=0; i<count; ++i) {
                    const int chosen=(round+i)%2;
                    path.prepare();
                    const Word available=ns(origin,Clock::now());
                    if (phase) {
                        index=std::max(index,available/interval)+1;
                        check(index <= 600000000000LL/interval);
                        std::this_thread::sleep_until(origin+std::chrono::nanoseconds(index*interval));
                    }
                    const Time start=Clock::now();
                    const Marks r=path.send(cases[chosen],length[chosen]);
                    const Time end=Clock::now();
                    path.verify_empty();
                    if (!equal(r.answer,Outcome{control,false,140000,25000,252635000})) return 1;
                    records.push_back({phase,round,column,arm,i,chosen,available,ns(origin,start),
                        arm==stream ? -1 : ns(start,r.before),arm==stream ? -1 : ns(start,r.after),
                        ns(start,r.first),ns(start,r.handled),ns(start,end)});
                }
            }
        }
    }
    std::cout << hz.QuadPart << '\n';
    for (const auto& row : records) {
        for (Word value : row) std::cout << value << ' ';
        std::cout << '\n';
    }
    return std::cout.good() ? 0 : 2;
}
#endif
} // namespace notification

int main(int argc,char** argv) {
    try {
        std::ios::sync_with_stdio(false);
        std::cin.tie(nullptr);
        if (argc != 2) return 2;
        const std::string mode(argv[1]);
        if (mode == "archive" || mode == "synthetic") return notification::verify(mode=="archive");
#ifdef _WIN32
        if (mode == "measure" || mode == "smoke") return notification::measure(mode=="smoke");
#endif
        return 2;
    } catch (...) {
        return 2;
    }
}
