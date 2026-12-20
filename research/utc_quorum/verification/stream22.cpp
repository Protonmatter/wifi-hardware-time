// B14.22A. Local authority is separate from clock publication. No external effect.
#include "stream21.hpp"

namespace handoff19 {
struct Notice {
    U due, token;
};

struct Receipt {
    U wake, before, after, value;
};

// Exactly one notifier, no other writer. Domain identity is local to this
// process and incarnation. The wire is a trusted script, not a transport.
class Authority {
    const Token domain;
    const U maximum;
    std::atomic<U> current{0};
public:
    Authority(const Token& owner, U eras) : domain(owner), maximum(eras <= 10000 ? 2 * eras + 1 : 0) {
        check(owner && maximum);
    }
    bool deliver(const Token& owner, U token) {
        if (owner != domain || token < 2 || token > maximum) return false;
        if (token > current.load()) current.store(token);
        return true;
    }
    U observe(const Token& owner) const {
        return owner == domain ? current.load() : 0;
    }
};

void notify22(Authority& channel, const Token& domain, const Start& gate,
              const std::vector<Notice>& notices, std::vector<Receipt>& receipts) {
    for (const auto& n : notices) {
        Receipt p{};
        p.wake = gate.wait(n.due);
        p.before = gate.elapsed();
        check(channel.deliver(domain, n.token));
        p.after = gate.elapsed();
        p.value = channel.observe(domain);
        receipts.push_back(p);
    }
}

struct Use22 : Use {
    U first = 0, last = 0, candidate = 0;
    bool denied = false;
    const char* reason() const {
        return denied ? "authority" : leased ? "lease" : names[status];
    }
};

// Per attempt. Only clock-validated tickets have observations. A failed
// first check blocks projection; still sample the channel after the end.
// The inherited attempt() zeros the output by only populating a fresh
// reply on success. Busy is internal when denied, never the wire reason.
template<class Storage>
struct Checked {
    Storage& board;
    const Authority& channel;
    bool guarded;
    Use22& a;
    const Token& identity() const { return board.identity(); }
    Reply lookup(const Token& owner, U event) { return board.lookup(owner, event); }
    Status decide(const Reply& r, Status status, U observed) {
        if (status == ok && guarded && observed != 2 * r.epoch) {
            a.denied = true;
            return busy;
        }
        return status;
    }
    Status validate(const Reply& r, U now) {
        const Status status = board.validate(r, now);
        if (status != ok) return status;
        a.candidate = r.id;
        a.first = channel.observe(r.domain);
        return decide(r, status, a.first);
    }
    Status finish(const Reply& r, Status status, U validated, U end) {
        const Status result = board.finish(r, status, validated, end);
        if (!a.candidate) return result;
        a.last = channel.observe(r.domain);
        return decide(r, result, a.last);
    }
};

struct Reader22 {
    std::vector<Use22> calls;
    U stopped = 0;
};

template<class Storage>
void read22(Storage& board, const Trial& t, const Start& gate, const Leases& limits,
            U reader, Reader22& log, const Authority& channel, bool guarded) {
    const U phase = t.phase(reader), horizon = t.due(t.end);
    for (U due = phase; due < horizon;) {
        Use22 a{};
        a.event = gate.wait(due);
        if (a.event >= horizon) break;
        a.slot = (a.event - phase) / t.period;
        a.due = phase + a.slot * t.period;
        due = a.due + t.period;
        Checked<Storage> view{board, channel, guarded, a};
        attempt(view, t, limits, a, Sample21{gate});
        log.calls.push_back(a);
    }
    log.stopped = gate.elapsed();
}

template<class Storage>
void execute22(const Trial& t, const std::vector<Row>& rows, U eras, bool guarded,
               const std::vector<Notice>& notices, std::ostream& out) {
    Storage board(t.end);
    const auto domain = board.identity();
    Authority channel(domain, eras);
    Leases limits(rows.size());
    Start gate;
    std::vector<Publication> log;
    log.reserve(rows.size());
    std::vector<Receipt> receipts;
    receipts.reserve(notices.size());
    Fault x{};
    std::array<Reader22, readers20> readers{};
    for (U r = 0; r < readers20; ++r)
        readers[r].calls.reserve(static_cast<std::size_t>(t.count(r)));
    std::array<std::thread, readers20 + 1> threads;
    try {
        threads.back() = std::thread([&]{
            try {
                gate.ready();
                notify22(channel, domain, gate, notices, receipts);
            } catch (...) { gate.abort = true; }
        });
        for (U r = 0; r < readers20; ++r) {
            threads[r] = std::thread([&, r]{
                try {
                    gate.ready();
                    read22(board, t, gate, limits, r, readers[r], channel, guarded);
                } catch (...) { gate.abort = true; }
            });
        }
        const auto deadline = Clock::now() + 5s;
        while (gate.waiting != threads.size()) {
            check(!gate.abort && Clock::now() < deadline);
            std::this_thread::yield();
        }
        gate.origin = Clock::now();
        gate.go = true;
        publish21(board, t, gate, rows, limits, log, x);
        // Upper bracket for publisher return, independent of notice receipt.
        if (t.stage >= 3) x.resumed = gate.elapsed();
    } catch (...) { gate.abort = true; }
    for (auto& thread : threads) if (thread.joinable()) thread.join();
    check(!gate.abort && receipts.size() == notices.size());
    for (const auto& p : log)
        out << "P " << p.id << ' ' << p.due << ' ' << p.wake << ' ' << p.before << ' '
            << p.after << ' ' << p.visible << ' ' << p.released << ' ' << p.epoch
            << ' ' << names[p.status] << '\n';
    if (t.stage)
        out << "X " << t.fault_id << ' ' << t.stage << ' ' << x.wake << ' ' << x.before
            << ' ' << x.after << ' ' << x.resumed << '\n';
    for (std::size_t i = 0; i < receipts.size(); ++i) {
        const auto& p = receipts[i];
        out << "N " << i + 1 << ' ' << notices[i].due << ' ' << p.wake << ' '
            << p.before << ' ' << p.after << ' ' << notices[i].token << ' ' << p.value << '\n';
    }
    for (U r = 0; r < readers20; ++r) {
        for (const auto& a : readers[r].calls)
            out << "A " << r << ' ' << a.slot << ' ' << a.due << ' ' << a.event << ' '
                << a.returned << ' ' << a.validated << ' ' << a.action << ' ' << a.end
                << ' ' << a.final_ns << ' ' << a.reason() << ' '
                << a.id << ' ' << a.epoch << ' ' << a.suffix << ' ' << a.cutoff << ' '
                << a.result.low.str() << ' ' << a.result.high.str() << ' '
                << a.first << ' ' << a.last << ' ' << a.candidate << '\n';
    }
    for (U r = 0; r < readers20; ++r)
        out << "F " << r << ' ' << readers[r].calls.size() << ' ' << readers[r].stopped << '\n';
}

// Use the actual validation, projection and finish path with deterministic
// injection at each of its five physical sample boundaries.
template<class Storage>
Use22 probe22(Storage& board, const Trial& t, const Leases& limits, Authority& channel,
              bool guarded, unsigned change = 0, bool replace = false) {
    Use22 a{};
    Checked<Storage> view{board, channel, guarded, a};
    unsigned index = 0;
    attempt(view, t, limits, a, [&] {
        if (++index == change) {
            if (replace) board.invalidate(2);
            else check(channel.deliver(board.identity(), 3));
        }
        return U{0};
    });
    check(index == 5);
    if (a.status != ok)
        check(!(a.id || a.epoch || a.suffix || a.cutoff)
              && a.result.low.str() == "0" && a.result.high.str() == "0");
    return a;
}

template<class Storage>
void controls22() {
    const Trial t{{10400, 100000000, 1, 5000000, 0}, 5000000, 0, 0, 0, 0};
    const Row first{1, t.base, 10000, 10200, 10000, 50000, 0};
    Leases limits(2);
    limits.bind(first, t);
    Row copy = first;
    copy.id = 2;
    limits.bind(copy, t);
    Storage prior(t.end);
    const auto stamp = control_stamp;
    for (unsigned step = 1; step <= 5; ++step) {
        Storage board(t.end);
        const auto domain = board.identity();
        board.invalidate(1);
        check(board.install(example(), stamp));
        Authority channel(domain, 2);
        check(!channel.deliver(prior.identity(), 2) && channel.observe(domain) == 0);
        check(!channel.deliver(domain, 1) && !channel.deliver(domain, UINT64_MAX));
        check(probe22(board, t, limits, channel, true).denied);
        check(channel.deliver(domain, 2) && channel.observe(prior.identity()) == 0);
        const auto a = probe22(board, t, limits, channel, true, step);
        // The last injection follows both checks and precedes returning to
        // the caller. A buffered result for this earlier action remains valid.
        check(a.candidate == 1 && a.first == (step == 1 ? 3u : 2u)
              && a.last == (step == 5 ? 2u : 3u) && a.denied == (step < 5)
              && (a.status == ok) == (step == 5));
        check(channel.observe(domain) == 3);
        if (step == 5) {
            // Unsafe mock sink commits after the check. A queued value
            // revalidated now is discarded. No actual external effect.
            U mock_effects = 0;
            if (a.status == ok) ++mock_effects;
            check(mock_effects == 1 && probe22(board, t, limits, channel, true).denied);
        }
        // Negative control: last-arrival-wins would reopen this sealed era.
        U unsafe = 0;
        for (U token : {3u, 3u, 2u}) {
            unsafe = token;
            check(channel.deliver(domain, token));
        }
        check(unsafe == 2 && channel.observe(domain) == 3);
        const auto ignored = probe22(board, t, limits, channel, false);
        check(ignored.status == ok && ignored.first == 3 && ignored.last == 3);
        check(channel.deliver(domain, 4) && channel.deliver(domain, 3));
        check(channel.observe(domain) == 4 && probe22(board, t, limits, channel, true).denied);
        Frame next = example();
        next.id = next.epoch = 2;
        board.invalidate(2);
        check(board.install(next, stamp));
        const auto recovered = probe22(board, t, limits, channel, true);
        check(recovered.status == ok && recovered.id == 2 && recovered.epoch == 2);
    }
    // Replacement even when numeric data and authorization are unchanged.
    Storage board(t.end);
    Authority channel(board.identity(), 1);
    check(channel.deliver(board.identity(), 2));
    board.invalidate(1);
    check(board.install(example(), stamp));
    const auto stale_use = probe22(board, t, limits, channel, true, 4, true);
    check(stale_use.status == replaced && !stale_use.denied && stale_use.last == 2);
    Frame equal = example();
    equal.id = 2;
    check(board.install(equal, stamp));
    const auto fresh = probe22(board, t, limits, channel, true);
    check(fresh.status == ok && fresh.id == 2 && fresh.epoch == 1);
}

void run22(std::ostream& out) {
    if (std::cin.peek() == 'S') {
        run21(out);
        controls22<Board>();
        controls22<Ring>();
        return;
    }
    const auto [count, base, end, speed, readers, period, policy, lease, offset,
                fault_id, stage, delay, guarded, packets] = record<14>();
    check(guarded <= 1 && packets <= 10000);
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
        const auto f = record<6>();
        const Row row{id, f[0], f[1], f[2], f[3], f[4], 0};
        check(base <= row.q && row.q < end && (rows.empty() || rows.back().q < row.q));
        if (!row.revoke()) {
            check(base <= row.lo && row.lo <= row.hi && row.hi <= row.q);
            check(!have_high || high < row.lo);
            high = row.hi;
            have_high = true;
        }
        check(preflight.advance(row, end).epoch == f[5]);
        rows.push_back(row);
    }
    std::vector<Notice> notices;
    notices.reserve(static_cast<std::size_t>(packets));
    for (U i = 0; i < packets; ++i) {
        const auto [due, token] = record<2>();
        check(due < t.due(end) && (!i || notices.back().due <= due));
        check(token >= 2 && token <= 2 * preflight.epoch + 1);
        notices.push_back({due, token});
    }
    check(!std::cin.eof() && std::cin.peek() == std::char_traits<char>::eof() && !std::cin.bad());
    if (policy) execute22<Ring>(t, rows, preflight.epoch, guarded != 0, notices, out);
    else execute22<Board>(t, rows, preflight.epoch, guarded != 0, notices, out);
}
} // namespace handoff19

int main(int argc, char**) {
    try {
        station18::check(argc == 1);
#ifdef _WIN32
        station18::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream output;
        handoff19::run22(output);
        station18::check(static_cast<bool>(output));
        std::cout << output.str() << std::flush;
        station18::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.22A stream or worker failure\n";
        return 2;
    }
}
