// B14.20A. Single-process generated or archived replay. No external sink.
#include "ingress19.hpp"

namespace handoff19 {
constexpr U readers20 = 3;
constexpr U second = 1000000000;
using Ns = std::chrono::nanoseconds;

struct Slot {
    std::atomic<int> claims{0}; // -1 for a writer, otherwise the number of readers.
    Frame frame{};
};

struct Pool {
    std::array<Slot, readers20 + 2> slots{};
    std::atomic<std::size_t> active{0};

    // The caller serializes writers. At most three pinned obsolete slots and
    // one current slot leave a spare. A racing claim can still lose a scan.
    template<class Stamp>
    bool publish(const Frame& f, Stamp stamp) {
        const auto prior = active.load();
        if (f.id <= slots[prior].frame.id) return false;
        for (std::size_t n = 1; n < slots.size(); ++n) {
            const auto next = (prior + n) % slots.size();
            auto& slot = slots[next];
            int vacant = 0;
            if (!slot.claims.compare_exchange_strong(vacant, -1)) continue;
            slot.frame = f;
            slot.frame.visible = stamp();
            active.store(next);
            slot.claims.store(0);
            return true;
        }
        return false;
    }
};

class Pin {
    Slot* held = nullptr;
public:
    explicit Pin(Pool& pool) {
        const auto index = pool.active.load();
        auto& slot = pool.slots[index];
        int seen = slot.claims.load();
        if (seen < 0 || seen >= static_cast<int>(readers20) ||
            !slot.claims.compare_exchange_strong(seen, seen + 1)) return;
        // No dereference before rechecking. If the index wrapped, the new
        // frame is stable under this pin and still has to match latest.
        if (index == pool.active.load()) held = &slot;
        else slot.claims.fetch_sub(1);
    }
    Pin(const Pin&) = delete;
    Pin& operator=(const Pin&) = delete;
    ~Pin() { if (held) held->claims.fetch_sub(1); }
    explicit operator bool() const { return held != nullptr; }
    const Frame* operator->() const { return &held->frame; }
};

#include "ring20.hpp"

struct Schedule {
    U base, end, speed, period, stall;
    U due(U q) const {
        check(base <= q && q - base <= max_tick / 100);
        const U ns = (q - base) * 100;
        return ns / speed + (ns % speed != 0);
    }
    U tick_at(U ns) const {
        check(ns <= max_tick / speed);
        const U scaled = ns * speed;
        return later(base, scaled / 100 + (scaled % 100 != 0) + 1);
    }
    U slots(U reader) const {
        const U phase = reader * period / readers20;
        const U horizon = due(end);
        return phase < horizon ? 1 + (horizon - 1 - phase) / period : 0;
    }
};

struct Start {
    std::atomic<U> waiting{0};
    std::atomic<bool> go{false}, abort{false};
    Clock::time_point origin{};
    void ready() {
        const auto deadline = Clock::now() + 5s;
        ++waiting;
        while (!go.load()) {
            check(!abort.load() && Clock::now() < deadline);
            std::this_thread::yield();
        }
    }
    U elapsed() const {
        const auto dt = std::chrono::ceil<Ns>(Clock::now() - origin).count();
        check(dt >= 0 && dt <= 52LL * 1000000000);
        return static_cast<U>(dt);
    }
    U wait(U due) const {
        for (;;) {
            check(!abort.load());
            const U now = elapsed();
            if (now >= due) return now;
            if (due - now > 20000000) {
                std::this_thread::sleep_for(Ns(1000000));
            } else if (due - now > 50000) {
                std::this_thread::yield();
            }
        }
    }
};

struct Publication {
    U id, due, wake, before, after, visible, released, epoch;
    Status status;
};

struct Timeline {
    History history{};
    U epoch = 0, cut = 0;
    Frame advance(const Row& p, U end) {
        if (p.revoke() || p.q >= cut || p.q >= p.expiry()) history = {};
        const bool valid = !p.revoke() && p.q < p.expiry();
        if (valid && p.q >= cut) ++epoch;
        cut = valid ? p.expiry() : p.q;
        Plan plan;
        plan.prepare(history, p, {1, 25});
        check(plan.feasible);
        Frame f;
        f.prepare(p, plan, valid ? epoch : 0, end);
        history = plan.next;
        return f;
    }
};

template<class Storage>
void produce(Storage& board, const Schedule& clock, const Start& gate,
             const std::vector<Row>& rows, std::vector<Publication>& log) {
    Timeline timeline;
    for (const auto& row : rows) {
        Publication p{};
        p.id = row.id;
        p.due = clock.due(row.q);
        p.wake = gate.wait(p.due);
        if (clock.stall && row.id == 5) gate.wait(p.wake + 1100000000);
        p.before = gate.elapsed();
        board.invalidate(row.id);
        p.after = gate.elapsed();
        const Frame frame = timeline.advance(row, clock.end);
        check(board.install(frame, [&]{
            p.visible = gate.elapsed();
            return clock.tick_at(p.visible);
        }));
        p.released = gate.elapsed();
        p.epoch = frame.epoch;
        p.status = frame.status;
        log.push_back(p);
    }
}

struct Action {
    U slot, due, event, returned, validated, action, end, final_ns;
    Status status;
    U id, epoch, suffix, cutoff;
    Band result;
};

struct Consumer {
    std::vector<Action> calls;
    U stopped = 0;
};

// The private calculation refers to the sampled action. An expired or
// replaced result must never escape into a successful trace record.
template<class Storage, class Sample>
void calculate(Storage& board, const Schedule& clock, const Reply& reply,
               Status validation, Action& a, Sample sample) {
    a.action = sample();
    const U action = clock.tick_at(a.action);
    Band tentative{};
    if (validation == ok) {
        if (a.action < a.validated || action < reply.event) validation = reversed;
        else if (action >= reply.cutoff) validation = expired;
        else {
            tentative = reply.value.at(action - reply.event);
            if (!tentative.crossing(500, true, 1)) validation = wide;
        }
    }
    a.end = sample();
    a.status = board.finish(reply, validation, clock.tick_at(a.validated), clock.tick_at(a.end));
    a.final_ns = sample();
    if (a.end < a.action || a.final_ns < a.end) a.status = reversed;
    if (a.status == ok) {
        a.id = reply.id;
        a.epoch = reply.epoch;
        a.suffix = reply.suffix;
        a.cutoff = reply.cutoff;
        a.result = tentative;
    }
}

template<class Storage>
void read_stream(Storage& board, const Schedule& clock, const Start& gate,
                 U reader, Consumer& log) {
    const U phase = reader * clock.period / readers20;
    const U horizon = clock.due(clock.end);
    bool paused = false;
    for (U due = phase; due < horizon;) {
        Action a{};
        a.event = gate.wait(due);
        if (a.event >= horizon) break;
        a.slot = (a.event - phase) / clock.period;
        a.due = phase + a.slot * clock.period;
        due = a.due + clock.period;
        const auto ticket = board.lookup(board.identity(), clock.tick_at(a.event));
        a.returned = gate.elapsed();
        const auto status = board.validate(ticket, clock.tick_at(a.returned));
        a.validated = gate.elapsed();
        if (!reader && !paused && clock.stall && a.validated >= second && status == ok) {
            paused = true;
            gate.wait(a.validated + clock.stall);
        }
        calculate(board, clock, ticket, status, a, [&]{ return gate.elapsed(); });
        log.calls.push_back(a);
    }
    log.stopped = gate.elapsed();
}

template<class Storage>
void execute(const Schedule& clock, const std::vector<Row>& rows, std::ostream& out) {
    Storage board(clock.end);
    Start gate;
    std::vector<Publication> log;
    log.reserve(rows.size());
    std::array<Consumer, readers20> readers{};
    for (U r = 0; r < readers20; ++r)
        readers[r].calls.reserve(static_cast<std::size_t>(clock.slots(r)));
    std::array<std::thread, readers20> threads;
    try {
        for (U r = 0; r < readers20; ++r) {
            threads[r] = std::thread([&, r]{
                try {
                    gate.ready();
                    read_stream(board, clock, gate, r, readers[r]);
                } catch (...) { gate.abort = true; }
            });
        }
        const auto deadline = Clock::now() + 5s;
        while (gate.waiting != readers20) {
            check(!gate.abort && Clock::now() < deadline);
            std::this_thread::yield();
        }
        gate.origin = Clock::now();
        gate.go = true;
        produce(board, clock, gate, rows, log);
    } catch (...) { gate.abort = true; }
    for (auto& thread : threads) if (thread.joinable()) thread.join();
    check(!gate.abort);
    for (const auto& p : log)
        out << "P " << p.id << ' ' << p.due << ' ' << p.wake << ' ' << p.before << ' '
            << p.after << ' ' << p.visible << ' ' << p.released << ' ' << p.epoch
            << ' ' << names[p.status] << '\n';
    for (U r = 0; r < readers20; ++r) {
        for (const auto& a : readers[r].calls)
            out << "A " << r << ' ' << a.slot << ' ' << a.due << ' ' << a.event << ' '
                << a.returned << ' ' << a.validated << ' ' << a.action << ' ' << a.end
                << ' ' << a.final_ns << ' ' << names[a.status] << ' ' << a.id << ' '
                << a.epoch << ' ' << a.suffix << ' ' << a.cutoff << ' '
                << a.result.low.str() << ' ' << a.result.high.str() << '\n';
    }
    for (U r = 0; r < readers20; ++r)
        out << "F " << r << ' ' << readers[r].calls.size() << ' ' << readers[r].stopped << '\n';
}

Frame example() {
    Timeline state;
    return state.advance({1, 10400, 10000, 10200, 10000, 50000, 0}, 100000000);
}

// A single named stamp keeps otherwise identical install instantiations
// from trading places between temporary MSVC build directories.
U control_stamp() { return 10401; }

void ring_controls() {
    Ring board(100000000);
    Frame f = example();
    const auto stamp = control_stamp;
    board.invalidate(1);
    check(board.install(f, stamp));
    Pin held(board.pool);
    check(held && held->id == 1);
    const auto old = board.lookup(board.identity(), 10401);
    check(board.validate(old, 10401) == ok);
    // Keep one obsolete frame pinned over several revolutions.
    for (U id = 2; id <= 24; ++id) {
        board.invalidate(id);
        check(!board.install(f, stamp));
        check(board.lookup(board.identity(), 10401).status == unpublished);
        f.id = id;
        check(board.install(f, stamp) && !board.install(f, stamp));
        check(held->id == 1 && board.lookup(board.identity(), 10401).id == id);
        check(board.validate(old, 10401) == replaced);
    }
    auto& slot = board.pool.slots[board.pool.active.load()];
    check(slot.claims.exchange(-1) == 0);
    check(board.lookup(board.identity(), 10401).status == busy);
    slot.claims.store(0);
    board.invalidate(25);
    board.invalidate(26);
    f.id = 25;
    check(!board.install(f, stamp));
    f.id = 26;
    check(board.install(f, stamp) && held->id == 1);
}

template<class Storage>
void action_controls() {
    const Schedule clock{10400, 100000000, 1, 5000000, 0};
    Storage board(clock.end), other(clock.end);
    Frame f = example();
    const auto stamp = control_stamp;
    board.invalidate(1);
    check(board.install(f, stamp));
    const auto old = board.lookup(board.identity(), 10401);
    check(old.status == ok && board.lookup(other.identity(), 10401).status == wrong_domain);
    check(board.validate(old, 10401) == ok);
    const U edge = (old.cutoff - 10401) * 100;
    for (const U offset : {edge - 100, edge}) {
        Action a{};
        int index = 0;
        calculate(board, clock, old, ok, a, [&]{ return index++ ? offset : edge - 100; });
        check(a.status == (offset == edge ? expired : ok));
        check(a.id == (offset == edge ? 0 : 1));
    }
    Action discarded{};
    int index = 0;
    calculate(board, clock, old, ok, discarded, [&]{
        if (++index == 2) board.invalidate(2);
        return U{100};
    });
    check(discarded.status == replaced && !discarded.id);
    f.id = 2;
    check(board.install(f, stamp) && board.validate(old, 10401) == replaced);
    auto fresh = board.lookup(board.identity(), 10401);
    check(fresh.id == 2 && board.validate(fresh, 10401) == ok);
    ++fresh.cutoff;
    check(board.validate(fresh, 10401) != ok);
}

void run20(std::ostream& out) {
    if (std::cin.peek() == 'S') {
        for (char c : std::string_view("SELFTEST\n")) check(std::cin.get() == c);
        check(std::cin.peek() == std::char_traits<char>::eof() && !std::cin.bad());
        controls();
        ring_controls();
        action_controls<Board>();
        action_controls<Ring>();
        out << "OK\n";
        return;
    }
    const auto [count, base, end, speed, readers, period, policy, stall] = record<8>();
    check(count && count <= 10000 && base < end && end <= max_tick);
    check((speed == 1 || speed == 200) && readers == readers20 && policy <= 1);
    check(period >= 500000 && period <= second);
    check(!stall || (stall == 550000000 && count >= 5 && speed == 1));
    const Schedule clock{base, end, speed, period, stall};
    check(clock.due(end) <= 45 * second);
    check(clock.slots(0) + clock.slots(1) + clock.slots(2) <= 60000);
    std::vector<Row> rows;
    rows.reserve(static_cast<std::size_t>(count));
    U high = 0;
    bool have_high = false;
    Timeline preflight;
    for (U id = 1; id <= count; ++id) {
        const auto f = record<5>();
        const Row row{id, f[0], f[1], f[2], f[3], f[4], 0};
        check(base <= row.q && row.q < end && (rows.empty() || rows.back().q < row.q));
        if (!row.revoke()) {
            check(base <= row.lo && row.lo <= row.hi && row.hi <= row.q);
            check(!have_high || high < row.lo);
            high = row.hi;
            have_high = true;
        }
        preflight.advance(row, end);
        rows.push_back(row);
    }
    check(!std::cin.eof() && std::cin.peek() == std::char_traits<char>::eof() && !std::cin.bad());
    if (policy) execute<Ring>(clock, rows, out);
    else execute<Board>(clock, rows, out);
}
} // namespace handoff19

int main(int argc, char**) {
    try {
        station18::check(argc == 1);
#ifdef _WIN32
        station18::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream output;
        handoff19::run20(output);
        station18::check(static_cast<bool>(output));
        std::cout << output.str() << std::flush;
        station18::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.20A stream or worker failure\n";
        return 2;
    }
}
