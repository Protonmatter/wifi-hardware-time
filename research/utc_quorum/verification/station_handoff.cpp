// B14.7 isolated trace interpreter. No handles to hardware or application clock.
#include <algorithm>
#include <array>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>

namespace {
using Word = std::int64_t;
using Clock = std::chrono::steady_clock;
using Time = Clock::time_point;
constexpr Word maximum = 4000000000000000LL;
constexpr std::size_t capacity = 16;
enum Kind : Word { begin_op = 1, terminal, report, soc, delay, mark, gate, read_op, loss, cancel, reset };
enum Code { control, overflow, orphan, order, identity, bad_terminal, integrity,
            incomplete, unqualified, late, proof, placement, expired, replaced,
            budget, lost, cancelled, changed, reversed };

struct Event {
    Word kind, at, epoch, seq, a, b, c, d;
};
struct Outcome {
    Code code;
    bool pending;
    Word center = 0, width = 0, radius = 0;
};

// All fields are bounded before arithmetic. Only a valid [lo,hi] between
// trigger and receipt reaches midpoint arithmetic. Its half-width must pass
// the placement check before the scaled uncertainty is evaluated.
class Owner {
    Event issue{}, tag{}, timer{}, tail{}, barrier{}, readback{};
    Word previous = -1;
    unsigned seen = 0;
    bool pending = false;
    Code fault = control;
    Outcome response{incomplete, false};

    bool has(Word k) const { return (seen & (1u << k)) != 0; }
    void fail(Code code) { if (fault == control) fault = code; }

    void consume(const Event& e, bool archival) {
        if (archival) return fail((barrier.a & 1) ? unqualified : late);
        if (tag.b != issue.a || tag.c != issue.c || tag.d < 0 || tag.d != timer.d ||
            tag.d != barrier.d || e.c != issue.c) return fail(identity);
        if (barrier.a != 32767 || e.b != 15 || e.d != 0) return fail(proof);
        if (barrier.b != issue.b || e.a != issue.b) return fail(replaced);
        if (e.at >= barrier.c || e.at >= issue.d) return fail(expired);
        if (timer.b <= issue.at || timer.b > timer.c || timer.c >= timer.at ||
            tail.b > tail.c || tail.d < 0) return fail(placement);
        const Word left = timer.b * 100 + tail.b - tail.d;
        const Word right = timer.c * 100 + tail.c + tail.d;
        if (left <= issue.at * 100 || right >= tag.at * 100 || right < left)
            return fail(placement);
        const Word width = (right - left + 1) / 2;
        if (width > 25000) return fail(placement);
        const Word center = right - width;
        const Word amount = (25500 + width) * 5000 + (e.at * 100 - center) + width;
        if (amount >= 500000000) return fail(budget);
        response = Outcome{control, false, center, width, amount};
    }

public:
    void accept(const Event& e) {
        if (e.at < previous) return fail(reversed);
        previous = e.at;
        if (has(begin_op)) {
            if (e.epoch != issue.epoch || e.seq != issue.seq) return fail(identity);
            // A failure can drain, but can never become an eligible result.
            if (e.kind == terminal && (e.a == 1 || e.a == 2)) pending = false;
        }
        if (fault != control) return;
        if (!has(begin_op) && e.kind != begin_op) return fail(orphan);
        if (e.kind == loss) return fail(lost);
        if (e.kind == cancel) return fail(cancelled);
        if (e.kind == reset) return fail(changed);
        if (has(e.kind) || has(read_op)) return fail(order);
        switch (e.kind) {
        case begin_op:
            if (e.epoch <= 0 || e.seq <= 0 || e.a <= 0 || e.b <= 0 ||
                e.c <= 0 || e.d <= e.at) return fail(identity);
            issue = e;
            pending = true;
            break;
        case terminal:
            if (e.a != 1 || e.b != 1 || e.c != 1 || e.d != 1) return fail(bad_terminal);
            break;
        case report:
            if (e.a < 0) return fail(integrity);
            tag = e;
            break;
        case soc:
            if (!has(report)) return fail(order);
            if (e.a < 0) return fail(integrity);
            timer = e;
            break;
        case delay:
            if (!has(soc)) return fail(order);
            if (static_cast<Word>(static_cast<std::uint32_t>(tag.a - timer.a)) != e.a)
                return fail(integrity);
            tail = e;
            break;
        case mark:
            if (!has(terminal) || e.a || e.b || e.c || e.d) return fail(order);
            break;
        case gate:
            if (!has(mark) || !has(delay)) return fail(incomplete);
            barrier = e;
            break;
        case read_op:
            if (!has(gate)) return fail(incomplete);
            readback = e;
            break;
        default:
            return fail(order);
        }
        seen |= (1u << e.kind);
    }

    Outcome finish(bool archival) {
        // A trailing revocation in the same envelope precedes all gate decisions.
        if (fault == control && has(read_op)) consume(readback, archival);
        if (fault != control) return {fault, pending};
        if (!has(read_op)) return {incomplete, pending};
        return response;
    }
};

struct Message {
    Event event;
    bool last;
};
struct Completion {
    Outcome result;
    Time first, finished;
};

// Single producer, one in-flight operation. Messages are copied by value.
// No queue entry can refer to parser storage. Predicates cover early wakeups.
class Channel {
    std::mutex lock;
    std::condition_variable work, ready;
    std::array<Message, capacity> queue{};
    std::size_t head = 0, count = 0;
    bool closed = false, done = false, poisoned = false;
    const bool archival;
    Completion result{};
    std::thread thread;

    void run() {
        Owner owner;
        Time first{};
        bool started = false;
        for (;;) {
            std::unique_lock<std::mutex> guard(lock);
            work.wait(guard, [this]{ return closed || count || poisoned; });
            if (closed) return;
            if (poisoned) {
                count = 0;
                poisoned = false;
                result = {{overflow,true}, Clock::now(), Clock::now()};
                owner = Owner{};
                started = false;
                done = true;
                ready.notify_one();
                continue;
            }
            const auto message = queue[head];
            head = (head + 1) % capacity;
            --count;
            guard.unlock();
            if (!started) {
                first = Clock::now();
                started = true;
            }
            owner.accept(message.event);
            if (!message.last) continue;
            const Completion completed{owner.finish(archival), first, Clock::now()};
            owner = Owner{};
            started = false;
            guard.lock();
            result = completed;
            done = true;
            ready.notify_one();
        }
    }
public:
    explicit Channel(bool historical) : archival(historical), thread(&Channel::run, this) {}
    Channel(const Channel&) = delete;
    Channel& operator=(const Channel&) = delete;
    ~Channel() {
        {
            std::lock_guard<std::mutex> guard(lock);
            closed = true;
        }
        work.notify_one();
        thread.join();
    }

    Completion deliver(const Event* events, std::size_t n) {
        std::unique_lock<std::mutex> guard(lock);
        // The bounded per-operation length is also a deterministic saturation test.
        // Oversized batches stay locked until the attempt to append item 17 fails.
        for (std::size_t i = 0; i != n; ++i) {
            if (count == capacity) {
                poisoned = true;
                break;
            }
            queue[(head + count) % capacity] = {events[i], i + 1 == n};
            ++count;
            if (n <= capacity && i + 1 < n) {
                guard.unlock();
                work.notify_one();
                guard.lock();
            }
        }
        work.notify_one();
        ready.wait(guard, [this]{ return done; });
        done = false;
        return result;
    }
};

using Script = std::array<Event,32>;
bool parse(Script& items, std::size_t& n) {
    Word total;
    if (!(std::cin >> total) || total < 1 || total > 32) return false;
    n = static_cast<std::size_t>(total);
    for (std::size_t i = 0; i != n; ++i) {
        Event& e = items[i];
        if (!(std::cin >> e.kind >> e.at >> e.epoch >> e.seq >> e.a >> e.b >> e.c >> e.d))
            return false;
        if (e.kind < begin_op || e.kind > reset || e.at < 0 || e.epoch < 0 || e.seq < 0)
            return false;
        for (Word w : {e.at, e.epoch, e.seq, e.a, e.b, e.c, e.d})
            if (w < -maximum || w > maximum) return false;
    }
    return true;
}

Word ns(Time start, Time end) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
}

int benchmark(bool paced) {
    Script pair[2]{};
    std::size_t length[2]{};
    for (std::size_t j = 0; j < 2; ++j)
        if (!parse(pair[j], length[j])) return 2;
    std::cin >> std::ws;
    if (!std::cin.eof()) return 2;
    Channel ch(false);
    const int warm = paced ? 5 : 100;
    const int observations = paced ? 60 : 2000;
    Time previous = Clock::now();
    for (int batch = 0; batch < 5; ++batch) {
        std::array<std::array<Word,5>,2000> values{};
        for (int i = -warm; i < observations; ++i) {
            const auto j = static_cast<unsigned>(i + warm) % 2;
            const auto due = previous + std::chrono::milliseconds(200);
            if (paced) std::this_thread::sleep_until(due);
            const Time start = Clock::now();
            const auto r = ch.deliver(pair[j].data(), length[j]);
            const Time end = Clock::now();
            if (paced && start < due) return 1;
            previous = end;
            if (r.result.code != control || r.result.pending ||
                start > r.first || r.first > r.finished || r.finished > end) return 1;
            if (i >= 0) values[static_cast<std::size_t>(i)] =
                {ns(start,r.first), ns(start,r.finished), ns(start,end),
                 paced ? ns(due,start) : 0, paced ? ns(due,end) : 0};
        }
        for (int i = 0; i < observations; ++i) {
            const auto& v = values[static_cast<std::size_t>(i)];
            std::cout << v[0] << ' ' << v[1] << ' ' << v[2];
            if (paced) std::cout << ' ' << v[3] << ' ' << v[4];
            std::cout << '\n';
        }
    }
    return 0;
}
} // namespace

int main(int argc, char** argv) {
    try {
        std::ios::sync_with_stdio(false);
        std::cin.tie(nullptr);
        if (argc != 2) return 2;
        const std::string mode(argv[1]);
        if (mode == "benchmark" || mode == "paced") return benchmark(mode == "paced");
        if (mode != "archive" && mode != "synthetic") return 2;
        Word count;
        if (!(std::cin >> count) || count < 1 || count > 16384) return 2;
        Channel ch(mode == "archive");
        for (Word i = 0; i < count; ++i) {
            Script script{};
            std::size_t n;
            if (!parse(script,n)) return 2;
            const auto r = ch.deliver(script.data(), n).result;
            std::cout << r.code << ' ' << r.pending << ' ' << r.center << ' '
                      << r.width << ' ' << r.radius << '\n';
        }
        std::cin >> std::ws;
        return std::cin.eof() && std::cout.good() ? 0 : 2;
    } catch (...) {
        return 2;
    }
}
