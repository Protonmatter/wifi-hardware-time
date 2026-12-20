// B14.23B. Paced archive feeder, pending events, and an isolated output worker.
#ifdef _WIN32
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif
#include "label22.hpp"
#include <atomic>
#include <condition_variable>
#include <exception>
#include <mutex>
#include <thread>

namespace pace23 {
using label22::Answer;
using label22::Evidence;
using label22::Input;
using label22::Status;
using label22::U;
using station18::check;
using station18::later;
constexpr U hz = 10000000, step = 500000, hard = 5000000, delay = 250000;

struct Trial {
    bool real;
    U first, count, stall, duration;
};

void validate(const Trial& t, const Input& job) {
    const auto& cfg = job.config;
    check(!job.measure && cfg.radius == 500 && cfg.capacity == 16 && cfg.delay == delay);
    check(cfg.lag == hard || cfg.lag == hard - 50000 || cfg.lag == hard - 200000);
    check(cfg.end <= station18::max_tick - hard);
    check(t.first && t.first <= job.targets.size() && t.count && t.count <= 120);
    check(t.first - 1 + t.count <= job.targets.size());
    check((t.stall == 0) == (t.duration == 0) && t.stall <= t.count && t.duration <= 6000000);
    check(job.targets.size() == 1 + (cfg.end - cfg.start - 1) / step);
    for (U i = 0; i < job.targets.size(); ++i)
        check(job.targets[i] == cfg.start + step * i);
}

// Require a known integral number of raw counts per archive tick. Floor the
// elapsed count. Deadlines tied at this resolution receive no safe credit.
class Counter {
    U base, origin = 0, simulated;
    static U raw() {
#ifdef _WIN32
        LARGE_INTEGER n{};
        check(QueryPerformanceCounter(&n) && n.QuadPart >= 0);
        return static_cast<U>(n.QuadPart);
#else
        const auto d = std::chrono::steady_clock::now().time_since_epoch();
        return static_cast<U>(std::chrono::duration_cast<std::chrono::nanoseconds>(d).count());
#endif
    }
public:
    const bool real;
    U frequency = hz;
    Counter(U anchor, bool paced) : base(anchor), simulated(anchor), real(paced) {
        if (!real) return;
#ifdef _WIN32
        LARGE_INTEGER f{};
        check(QueryPerformanceFrequency(&f) && f.QuadPart == hz);
#else
        frequency = 1000000000;
#endif
        origin = raw();
    }
    U read() const {
        if (!real) return simulated;
        const U r = raw();
        check(r >= origin);
        return later(base, (r - origin) / (frequency / hz));
    }
    U await_tick(U due) {
        if (!real) return simulated = std::max(simulated, due);
        for (;;) {
            const U now = read();
            if (now >= due) return now;
            check(due - now <= hz);
            std::this_thread::sleep_for(std::chrono::nanoseconds((due - now) * 100));
        }
    }
};

struct Event {
    U id{}, x{}, admission{}, frontier{}, prefix{}, ready{}, begin{}, computed{};
    U push_seq{}, push_mark{}, depth{}, pop_seq{}, pop_mark{}, done{};
    Answer candidate{}, delivered{};
};

// The single writer records all enqueue attempts and the single worker
// records takes under the same lock. An in-service item is not a waiting slot.
class Output {
    Counter& clock;
    const Trial& trial;
    std::array<Event*, 4> slots{};
    U head = 0, depth = 0, sequence = 0, virtual_free = 0;
    std::mutex guard;
    std::condition_variable wake;
    bool closed = false;
    std::exception_ptr failure;
    std::thread worker;

    Event& take(U now) {
        Event& e = *slots[head];
        head = (head + 1) % slots.size();
        --depth;
        e.pop_seq = ++sequence;
        e.pop_mark = now;
        return e;
    }
    void complete(Event& e) {
        const bool stall = e.id - trial.first + 1 == trial.stall;
        const U until = later(e.pop_mark, stall ? trial.duration : 0);
        if (clock.real && stall) clock.await_tick(until);
        // Copy into the application's private result cell before marking
        // completion. Only the worker writes it. Read back after the join.
        e.delivered = e.candidate;
        std::atomic_thread_fence(std::memory_order_seq_cst);
        e.done = clock.real ? clock.read() : until;
    }
    void simulate(U through) {
        while (depth) {
            const U next = std::max(virtual_free, slots[head]->push_mark);
            if (next > through) break;
            Event& e = take(next);
            complete(e);
            virtual_free = e.done;
        }
    }
    void consume() noexcept {
        try {
            for (;;) {
                std::unique_lock<std::mutex> lock(guard);
                wake.wait(lock, [&] { return depth || closed; });
                if (!depth) return;
                Event& e = take(clock.read());
                lock.unlock();
                complete(e);
            }
        } catch (...) {
            std::lock_guard<std::mutex> lock(guard);
            failure = std::current_exception();
        }
    }
    void stop() {
        if (!worker.joinable()) return;
        {
            std::lock_guard<std::mutex> lock(guard);
            closed = true;
        }
        wake.notify_one();
        worker.join();
    }
public:
    U peak = 0;
    Output(Counter& timer, const Trial& t) : clock(timer), trial(t) {
        if (clock.real) worker = std::thread(&Output::consume, this);
    }
    ~Output() { stop(); }
    void push(Event& e) {
        std::unique_lock<std::mutex> lock(guard);
        if (failure) std::rethrow_exception(failure);
        if (!clock.real) simulate(clock.read());
        e.push_seq = ++sequence;
        const bool accepted = depth < slots.size();
        if (accepted) {
            slots[(head + depth) % slots.size()] = &e;
            peak = std::max(peak, ++depth);
        }
        e.depth = depth;
        e.push_mark = clock.read();
        if (!clock.real) simulate(e.push_mark);
        lock.unlock();
        if (accepted && clock.real) wake.notify_one();
    }
    void finish() {
        if (clock.real) stop();
        else simulate(station18::max_tick);
        if (failure) std::rethrow_exception(failure);
        check(!depth);
    }
};

void run(std::ostream& out) {
    const auto [real, first, count, stall, duration] = label22::line<5>();
    check(real <= 1);
    const Trial t{real != 0, first, count, stall, duration};
    const auto job = label22::parse();
    validate(t, job);
    const auto& cfg = job.config;
    const U start = job.targets[first - 1];
    std::vector<Event> events(count);
    std::vector<U> receipts(job.rows.size());
    Evidence history;
    U prefix = 0;
    while (prefix < job.rows.size() && job.rows[prefix].q < start) {
        const auto& p = job.rows[prefix];
        history.receive(p);
        receipts[prefix++] = p.q; // Warm history has model receipts only.
    }
    const U warm = prefix;
    std::array<Event*, 16> pending{};
    U admitted = 0, released = 0, peak = 0;
    Counter clock(start, t.real);
    Output sink(clock, t);
    while (released < count) {
        // Only the feeder knows the next scheduled receipt. Even on a late
        // wake it must present Q, cutoff, admission in that order on ties.
        const U q = prefix < job.rows.size() ? job.rows[prefix].q : station18::max_tick;
        const U cut = released < admitted ?
            std::min(pending[released % pending.size()]->x + cfg.lag, cfg.end) :
            station18::max_tick;
        const U x = admitted < count ? job.targets[first - 1 + admitted] : station18::max_tick;
        if (q <= cut && q <= x) {
            clock.await_tick(q);
            history.receive(job.rows[prefix]);
            receipts[prefix] = clock.read();
            ++prefix;
        } else if (cut <= x) {
            Event& e = *pending[released % pending.size()];
            e.frontier = clock.await_tick(cut);
            e.prefix = prefix;
            const bool tail = e.x + hard >= cfg.end;
            if (!tail) {
                history.expire(cut);
                // Nominal eligibility stays strict, even if we wake late.
                // Independently wait through the modeled validation of each
                // required input from its effective (possibly late) receipt.
                for (U i = 0; i < history.size; ++i) {
                    const auto& p = history.data[i];
                    if (p.q + delay < cut)
                        e.ready = std::max(e.ready, later(receipts[p.id - 1], delay + 1));
                }
            }
            e.begin = clock.await_tick(e.ready);
            e.candidate = tail ? Answer{Status::tail} : history.issue(e.x, cut, cfg);
            e.computed = clock.read();
            sink.push(e);
            ++released;
        } else {
            check(admitted - released < pending.size());
            clock.await_tick(x);
            Event& e = events[admitted];
            e.id = first + admitted;
            e.x = x;
            pending[admitted % pending.size()] = &e;
            ++admitted;
            peak = std::max(peak, admitted - released);
            e.admission = clock.read();
        }
    }
    sink.finish();

    out << "P23 " << clock.frequency << ' ' << first << ' ' << count << ' ' << warm << '\n';
    for (U i = warm; i < prefix; ++i)
        out << "Q " << i + 1 << ' ' << receipts[i] << '\n';
    for (const auto& e : events) {
        // A refused enqueue retains its nominal decision for the arithmetic
        // audit only. It has no take, completion, or application effect.
        const auto& a = e.pop_seq ? e.delivered : e.candidate;
        const bool ok = a.state == Status::ok;
        out << "E " << e.id << ' ' << e.x << ' ' << e.admission << ' ' << e.frontier
            << ' ' << e.prefix << ' ' << e.ready << ' ' << e.begin << ' ' << e.computed
            << ' ' << e.push_seq << ' ' << e.push_mark << ' ' << e.depth << ' ' << name(a.state)
            << ' ' << (ok ? a.low.value.str() : "0") << ' ' << (ok ? a.high.value.str() : "0")
            << ' ' << e.pop_seq << ' ' << e.pop_mark << ' ' << e.done << '\n';
    }
    out << "S " << peak << ' ' << sink.peak << '\n';
}
} // namespace pace23

int main(int argc, char**) {
    try {
        station18::check(argc == 1);
#ifdef _WIN32
        station18::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream out;
        pace23::run(out);
        station18::check(static_cast<bool>(out));
        std::cout << out.str() << std::flush;
        station18::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.23B request or paced worker failure\n";
        return 2;
    }
}
