// B14.21A. Offline lease enforcement, generated writer faults and phase rotation.
#include "stream20.hpp"

namespace handoff19 {
struct Trial : Schedule {
    U lease, offset, fault_id, stage, delay;

    U phase(U r) const { return (offset + r * period / readers20) % period; }
    U count(U r) const {
        const U first = phase(r), stop = due(end);
        return first < stop ? 1 + (stop - 1 - first) / period : 0;
    }
};

// Each element is assigned once by the sole writer, before releasing the
// corresponding frame. Both boards synchronize first visibility. A reader
// consults only the validated ID. An obsolete ID is never recycled.
class Leases {
    std::vector<U> limits;
public:
    explicit Leases(std::size_t count) : limits(count + 1) {}
    void bind(const Row& row, const Trial& t) {
        auto& value = limits.at(row.id);
        check(!value && row.id && row.q < t.end);
        value = t.lease ? row.q + std::min(t.lease, t.end - row.q) : t.end;
    }
    U get(U id) const {
        const U value = limits.at(id);
        check(value != 0);
        return value;
    }
};

struct Use : Action {
    bool leased = false;
};

template<class Storage, class Sample>
void attempt(Storage& board, const Trial& t, const Leases& limits, Use& a, Sample sample) {
    auto ticket = board.lookup(board.identity(), t.tick_at(a.event));
    a.returned = sample();
    const auto validation = board.validate(ticket, t.tick_at(a.returned));
    a.validated = sample();
    // Validate the original cutoff first. Tighten only our private copy for
    // the original action and after-mark guards, including the final ID load.
    const U original = ticket.cutoff;
    if (validation == ok && t.lease)
        ticket.cutoff = std::min(original, limits.get(ticket.id));
    calculate(board, t, ticket, validation, a, sample);
    a.leased = ticket.cutoff < original && a.status == expired;
    if (a.status == ok) a.cutoff = original;
}

struct Fault {
    U wake, before, after, resumed;
};

struct Stamp21 {
    const Trial& t;
    const Start& gate;
    Publication& p;
    U operator()() const {
        p.visible = gate.elapsed();
        return t.tick_at(p.visible);
    }
};

template<class Storage>
void publish21(Storage& board, const Trial& t, const Start& gate, const std::vector<Row>& rows,
               Leases& limits, std::vector<Publication>& log, Fault& x) {
    Timeline timeline;
    for (const auto& row : rows) {
        Publication p{};
        p.id = row.id;
        p.due = t.due(row.q);
        p.wake = gate.wait(p.due);
        const U stage = p.id == t.fault_id ? t.stage : 0;
        if (stage) x.wake = p.wake;
        if (stage == 3) { x.resumed = gate.elapsed(); return; }
        if (stage == 1) x.resumed = gate.wait(p.wake + t.delay);
        p.before = gate.elapsed();
        board.invalidate(row.id);
        p.after = gate.elapsed();
        if (stage) {
            x.before = p.before;
            x.after = p.after;
        }
        if (stage == 4) { x.resumed = gate.elapsed(); return; }
        if (stage == 2) x.resumed = gate.wait(p.after + t.delay);
        const Frame frame = timeline.advance(row, t.end);
        limits.bind(row, t);
        check(board.install(frame, Stamp21{t, gate, p}));
        p.released = gate.elapsed();
        p.epoch = frame.epoch;
        p.status = frame.status;
        log.push_back(p);
    }
}

struct Reader21 {
    std::vector<Use> calls;
    U stopped = 0;
};

struct Sample21 {
    const Start& gate;
    U operator()() const { return gate.elapsed(); }
};

template<class Storage>
void read21(Storage& board, const Trial& t, const Start& gate, const Leases& limits,
            U reader, Reader21& log) {
    const U phase = t.phase(reader), horizon = t.due(t.end);
    for (U due = phase; due < horizon;) {
        Use a{};
        a.event = gate.wait(due);
        if (a.event >= horizon) break;
        a.slot = (a.event - phase) / t.period;
        a.due = phase + a.slot * t.period;
        due = a.due + t.period;
        attempt(board, t, limits, a, Sample21{gate});
        log.calls.push_back(a);
    }
    log.stopped = gate.elapsed();
}

template<class Storage>
void execute21(const Trial& t, const std::vector<Row>& rows, std::ostream& out) {
    Storage board(t.end);
    Leases limits(rows.size());
    Start gate;
    std::vector<Publication> log;
    log.reserve(rows.size());
    Fault x{};
    std::array<Reader21, readers20> readers{};
    for (U r = 0; r < readers20; ++r)
        readers[r].calls.reserve(static_cast<std::size_t>(t.count(r)));
    std::array<std::thread, readers20> threads;
    try {
        for (U r = 0; r < readers20; ++r) {
            threads[r] = std::thread([&, r]{
                try {
                    gate.ready();
                    read21(board, t, gate, limits, r, readers[r]);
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
        publish21(board, t, gate, rows, limits, log, x);
    } catch (...) { gate.abort = true; }
    for (auto& thread : threads) if (thread.joinable()) thread.join();
    check(!gate.abort);
    for (const auto& p : log)
        out << "P " << p.id << ' ' << p.due << ' ' << p.wake << ' ' << p.before << ' '
            << p.after << ' ' << p.visible << ' ' << p.released << ' ' << p.epoch
            << ' ' << names[p.status] << '\n';
    if (t.stage)
        out << "X " << t.fault_id << ' ' << t.stage << ' ' << x.wake << ' ' << x.before
            << ' ' << x.after << ' ' << x.resumed << '\n';
    for (U r = 0; r < readers20; ++r) {
        for (const auto& a : readers[r].calls)
            out << "A " << r << ' ' << a.slot << ' ' << a.due << ' ' << a.event << ' '
                << a.returned << ' ' << a.validated << ' ' << a.action << ' ' << a.end
                << ' ' << a.final_ns << ' ' << (a.leased ? "lease" : names[a.status]) << ' '
                << a.id << ' ' << a.epoch << ' ' << a.suffix << ' ' << a.cutoff << ' '
                << a.result.low.str() << ' ' << a.result.high.str() << '\n';
    }
    for (U r = 0; r < readers20; ++r)
        out << "F " << r << ' ' << readers[r].calls.size() << ' ' << readers[r].stopped << '\n';
}

struct FixedStamp {
    U tick_value;
    U operator()() const { return tick_value; }
};

template<class Storage>
struct Sequence {
    Storage& board;
    U event, action, end;
    unsigned& index;
    bool replace;
    U operator()() const {
        ++index;
        if (replace && index == 4) board.invalidate(2);
        if (index < 3) return event;
        return index == 3 ? action : end;
    }
};

template<class Storage>
Use probe21(Storage& board, const Trial& t, const Leases& limits, U event, U action,
            U end, bool replace = false) {
    Use a{};
    a.event = event;
    unsigned index = 0;
    attempt(board, t, limits, a, Sequence<Storage>{board, event, action, end, index, replace});
    check(index == 5);
    if (a.status != ok)
        check(!(a.id || a.epoch || a.suffix || a.cutoff)
              && a.result.low.str() == "0" && a.result.high.str() == "0");
    return a;
}

template<class Storage>
void lease_controls() {
    const Trial t{{10400, 100000000, 1, 5000000, 0}, 5000000, 0, 0, 0, 0};
    const Row first{1, t.base, 10000, 10200, 10000, 50000, 0};
    const Row revoke{2, first.q + 2500000, 0, 0, 0, 0, 0};
    const Row ordinary{2, first.q + t.lease, 5010000, 5010200, 510000, 549981, 0};
    const U edge = (t.lease - 1) * 100, before = edge - 100;
    // The second receipt is outside the board in both histories. A source
    // revocation known only to the stalled writer cannot affect the read.
    std::array<Use, 2> prefix{};
    for (const auto& next : {ordinary, revoke}) {
        Storage board(t.end);
        Leases limits(2);
        Timeline timeline;
        limits.bind(first, t);
        board.invalidate(1);
        check(board.install(timeline.advance(first, t.end), FixedStamp{t.base + 1}));
        const U hidden = 300000000;
        check((next.q <= t.tick_at(hidden)) == next.revoke());
        prefix[next.revoke() ? 1 : 0] = probe21(board, t, limits, hidden, hidden, hidden);
        const auto last = probe21(board, t, limits, before, before, before);
        check(last.status == ok && last.id == 1 && last.cutoff > limits.get(1));
        const auto at = probe21(board, t, limits, before, edge, edge);
        const auto across = probe21(board, t, limits, before, before, edge);
        const auto late = probe21(board, t, limits, edge, edge, edge);
        check(at.leased && across.leased && late.leased);
        auto disabled = t;
        disabled.lease = 0;
        check(probe21(board, disabled, limits, edge, edge, edge).status == ok);
        check(probe21(board, t, limits, before, before, before, true).status == replaced);
        check(probe21(board, t, limits, edge, edge, edge).status == unpublished);
        limits.bind(next, t);
        check(board.install(timeline.advance(next, t.end), FixedStamp{next.q}));
        const auto fresh = probe21(board, t, limits, edge, edge, edge);
        if (next.revoke()) check(fresh.status == revoked);
        else check(fresh.status == ok && fresh.id == 2);
    }
    const auto& a = prefix[0];
    const auto& b = prefix[1];
    check(a.status == ok && b.status == ok && a.id == b.id && a.epoch == b.epoch
          && a.suffix == b.suffix && a.cutoff == b.cutoff
          && a.result.low.str() == b.result.low.str() && a.result.high.str() == b.result.high.str());
    Storage delayed(t.end);
    Leases limits(1);
    limits.bind(first, t);
    delayed.invalidate(1);
    check(delayed.install(example(), FixedStamp{limits.get(1) + 1}));
    check(probe21(delayed, t, limits, edge + 100, edge + 100, edge + 100).leased);
}

void run21(std::ostream& out) {
    if (std::cin.peek() == 'S') {
        run20(out);
        lease_controls<Board>();
        lease_controls<Ring>();
        return;
    }
    const auto [count, base, end, speed, readers, period, policy, lease, offset,
                fault_id, stage, delay] = record<12>();
    check(count && count <= 10000 && base < end && end <= max_tick);
    check((speed == 1 || speed == 200) && readers == readers20 && policy <= 1);
    check(period >= 500000 && period <= second && offset < period);
    check(!lease || lease == 5000000 || lease == 10000000);
    check(stage <= 4 && (!stage ? !fault_id : (fault_id >= 2 && fault_id <= count && speed == 1)));
    check((stage == 1 || stage == 2) ? (delay == 400000000 || delay == 650000000) : !delay);
    const Trial t{{base, end, speed, period, 0}, lease, offset, fault_id, stage, delay};
    check(t.due(end) <= 45 * second);
    check(t.count(0) + t.count(1) + t.count(2) <= 60000);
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
    if (policy) execute21<Ring>(t, rows, out);
    else execute21<Board>(t, rows, out);
}
} // namespace handoff19

int main(int argc, char**) {
    try {
        station18::check(argc == 1);
#ifdef _WIN32
        station18::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream output;
        handoff19::run21(output);
        station18::check(static_cast<bool>(output));
        std::cout << output.str() << std::flush;
        station18::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.21A stream or worker failure\n";
        return 2;
    }
}
