// Offline B14.19A. Compile the pinned B14.18 kernel unchanged in this TU.
#define main offline_station18_entry
#include "anchor18.cpp"
#undef main

#include <atomic>
#include <condition_variable>
#include <future>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>

namespace handoff19 {
using namespace station18;
using namespace std::chrono_literals;

struct Timer {
    Clock::time_point origin;
    U receipt;
    U elapsed() const {
        const auto dt = std::chrono::ceil<std::chrono::nanoseconds>(Clock::now() - origin);
        check(dt.count() >= 0);
        return static_cast<U>(dt.count());
    }
    U at(U ns) const { return later(receipt, ns / 100 + (ns % 100 != 0) + 1); }
};

struct Domain {};
using Token = std::shared_ptr<const Domain>;
enum Status { ok, revoked, stale, ended, wide, expired, busy, replaced, reversed, unpublished, wrong_domain };
const char* const names[] = {
    "ok", "revoked", "stale", "ended", "wide", "expired", "busy",
    "replaced", "reversed", "unpublished", "domain"
};
struct Reply {
    Status status = unpublished;
    Token domain{};
    U id = 0, epoch = 0, event = 0, suffix = 0, cutoff = 0;
    Band value{};
};

struct Segment {
    U start = 0, stop = 0, cutoff = 0;
    Band band{};
};
struct Frame {
    U id = 0, epoch = 0, visible = 0;
    Status status = unpublished;
    std::size_t count = 0;
    std::array<Segment, capacity> pieces{};

    void prepare(const Row& p, const Plan& plan, U current, U end) {
        id = p.id;
        epoch = current;
        if (p.revoke()) { status = revoked; return; }
        if (p.q >= p.expiry()) { status = stale; return; }
        check(epoch && plan.feasible && plan.next.size);
        status = ok;
        U start = p.q;
        for (std::size_t i = 0; i < plan.next.size && start < end; ++i) {
            const U stop = std::min(end, plan.next.active[i].expiry());
            check(stop > start);
            const auto& b = plan.bands[i];
            const U cutoff = start + b.crossing(500, true, stop - start);
            pieces[count++] = {start, stop, cutoff, b};
            start = stop;
        }
    }
};

class Board {
    const U end;
    const Token domain = std::make_shared<Domain>();
    std::mutex lock;
    std::atomic<U> latest{0};
    Frame current{};
    bool pending = false;
    friend void controls();

public:
    explicit Board(U stop) : end(stop) {}
    const Token& identity() const { return domain; }

    void invalidate(U id) {
        std::lock_guard<std::mutex> guard(lock);
        check(id == later(latest.load(), 1));
        latest = id;
        pending = true;
    }

    // Stamp only after installation and before unlocking. No reader borrows
    // storage from current. An in-flight older worker cannot win this commit.
    template<class Stamp>
    bool install(const Frame& f, Stamp stamp) {
        std::lock_guard<std::mutex> guard(lock);
        if (!pending || f.id != latest) return false;
        current = f;
        current.visible = stamp();
        pending = false;
        return true;
    }

    Reply lookup(const Token& requested, U event) {
        Reply r;
        Segment piece;
        {
            std::unique_lock<std::mutex> guard(lock, std::try_to_lock);
            if (!guard) return {busy};
            if (domain != requested) return {wrong_domain};
            if (pending || !current.id || event < current.visible) return {unpublished};
            if (current.status != ok) return {current.status};
            if (event >= end) return {ended};
            std::size_t i = 0;
            while (i < current.count && event >= current.pieces[i].stop) ++i;
            if (i == current.count) return {stale};
            piece = current.pieces[i];
            if (event >= piece.cutoff) return {wide};
            r = {ok, domain, current.id, current.epoch, event, i, piece.cutoff};
        }
        r.value = piece.band.at(event - piece.start);
        check(r.value.crossing(500, true, 1) == 1);
        return r;
    }

    Status validate(const Reply& r, U now) {
        if (r.status != ok) return r.status;
        std::unique_lock<std::mutex> guard(lock, std::try_to_lock);
        if (!guard) return busy;
        if (r.domain != domain) return wrong_domain;
        if (pending || current.status != ok || r.id != current.id ||
            r.epoch != current.epoch || r.suffix >= current.count) return replaced;
        const auto& piece = current.pieces[r.suffix];
        if (now < r.event || r.event < current.visible || r.event < piece.start) return reversed;
        if (r.cutoff != piece.cutoff || now >= piece.cutoff) return expired;
        const auto expected = piece.band.at(r.event - piece.start);
        if (expected.low < r.value.low || r.value.low < expected.low ||
            expected.high < r.value.high || r.value.high < expected.high) return replaced;
        return piece.band.at(now - piece.start).crossing(500, true, 1) ? ok : wide;
    }

    // The final identity load fences the caller's end stamp. A replacement
    // after this point has no bearing on an already completed use.
    Status finish(const Reply& r, Status status, U validated, U last) const {
        if (status != ok) return status;
        if (r.domain != domain) return wrong_domain;
        if (latest != r.id) return replaced;
        if (last < validated || validated < r.event) return reversed;
        return last < r.cutoff ? ok : expired;
    }
};

struct Attempt {
    U wake = 0, event = 0, returned = 0, validate = 0, validated = 0, last = 0;
    Reply reply{};
    Status status = unpublished;
};

Attempt consume(Board& board, const Timer& timer) {
    Attempt a;
    a.wake = timer.elapsed();
    a.event = timer.elapsed();
    a.reply = board.lookup(board.identity(), timer.at(a.event));
    a.returned = timer.elapsed();
    a.validate = timer.elapsed();
    const auto status = board.validate(a.reply, timer.at(a.validate));
    a.validated = timer.elapsed();
    // Caller completion precedes the final identity load and deadline check.
    a.last = timer.elapsed();
    a.status = board.finish(a.reply, status, timer.at(a.validated), timer.at(a.last));
    return a;
}

// One publisher and one acknowledged consumer. The channel lock is
// independent of the publication lock and never spans a board read.
class Channel {
    Board& board;
    std::mutex lock;
    std::condition_variable change;
    Timer timer{};
    Attempt result{};
    bool listening = false, work = false, stop = false, failed = false;
    std::thread reader;

    void run() {
        try {
            std::unique_lock<std::mutex> guard(lock);
            listening = true;
            change.notify_one();
            for (;;) {
                change.wait(guard, [this]{ return stop || work; });
                if (stop) return;
                const Timer request = timer;
                guard.unlock();
                auto answer = consume(board, request);
                guard.lock();
                result = std::move(answer);
                work = false;
                change.notify_one();
            }
        } catch (...) {
            std::lock_guard<std::mutex> guard(lock);
            failed = true;
            change.notify_one();
        }
    }

public:
    explicit Channel(Board& b) : board(b), reader(&Channel::run, this) {}
    ~Channel() {
        {
            std::lock_guard<std::mutex> guard(lock);
            stop = true;
        }
        change.notify_one();
        reader.join();
    }
    void ready() {
        std::unique_lock<std::mutex> guard(lock);
        check(change.wait_for(guard, 5s, [this]{ return listening || failed; }) && !failed);
    }
    Attempt send(const Timer& t, U& notified) {
        std::unique_lock<std::mutex> guard(lock);
        timer = t;
        work = true;
        notified = t.elapsed();
        change.notify_one();
        check(change.wait_for(guard, 5s, [this]{ return !work || failed; }) && !failed);
        return result;
    }
};

// The active stress reader competes for the same lock, never the channel.
// Only the acknowledged consumer contributes to the recorded first attempts.
class Competitor {
    Board& board;
    std::atomic<U> event{0};
    std::atomic<bool> stop{false};
    std::promise<void> started;
    std::thread thread;

    void compete() {
        bool first = true;
        do {
            const U tick_now = event.load();
            const auto r = board.lookup(board.identity(), tick_now);
            if (first) { started.set_value(); first = false; }
            if (r.status == ok) (void)board.validate(r, tick_now);
            std::this_thread::yield();
        } while (!stop);
    }
public:
    explicit Competitor(Board& b) : board(b) {}
    void start() {
        auto ready = started.get_future();
        thread = std::thread(&Competitor::compete, this);
        check(ready.wait_for(5s) == std::future_status::ready);
    }
    void advance(U when) { event = when; }
    ~Competitor() {
        stop = true;
        if (thread.joinable()) thread.join();
    }
};

void check_busy(Board& board, U event, const Reply& old, std::promise<bool>& checked) {
    checked.set_value(board.lookup(board.identity(), event).status == busy &&
                      board.validate(old, event) == busy);
}

void suspend_reader(Board& board, U event, std::promise<void>& suspended,
                    std::future<void>& release, Status& outcome) {
    const auto provisional = board.lookup(board.identity(), event);
    suspended.set_value();
    if (release.wait_for(5s) == std::future_status::ready)
        outcome = board.validate(provisional, event);
}

void controls() {
    constexpr U end = 100000000;
    const Row a{1, 10400, 10000, 10200, 10000, 50000, 0};
    const Row b{2, 20011160, 20010760, 20010960, 2010076, 2050000, 0};
    const Law law{1, 25};
    Plan p, q;
    p.prepare({}, a, law);
    q.prepare(p.next, b, law);
    Frame f, g;
    f.prepare(a, p, 1, end);
    g.prepare(b, q, 1, end);
    Board x(end), y(end);
    const auto& token = x.identity();
    for (auto* target : {&x, &y}) {
        target->invalidate(1);
        check(target->install(f, [&]{ return a.q + 1; }));
    }
    check(x.lookup(token, a.q).status == unpublished);
    const auto old = x.lookup(token, a.q + 1);
    check(old.status == ok && x.validate(old, a.q) == reversed);
    Reply changed = old;
    changed.value.low = changed.value.low + Integer(1);
    check(x.validate(changed, old.event) == replaced);
    changed = old;
    changed.value.high = changed.value.high + Integer(1);
    check(x.validate(changed, old.event) == replaced);
    changed = old;
    ++changed.event;
    check(x.validate(changed, changed.event) == replaced);
    check(y.lookup(token, a.q + 1).status == wrong_domain);
    check(y.validate(old, a.q + 1) == wrong_domain);
    check(x.validate(old, old.cutoff - 1) == ok && x.validate(old, old.cutoff) == expired);
    check(x.lookup(token, old.cutoff).status == wide);
    check(x.lookup(token, a.expiry()).status == stale);
    check(x.lookup(token, end).status == ended);

    // Force busy on both operations with a real lock holder on another thread.
    std::unique_lock<std::mutex> held(x.lock);
    std::promise<bool> checked;
    auto task = checked.get_future();
    std::thread probe(check_busy, std::ref(x), old.event, std::cref(old), std::ref(checked));
    const auto completed = task.wait_for(5s);
    held.unlock();
    probe.join();
    check(completed == std::future_status::ready && task.get());

    x.invalidate(2);
    check(x.lookup(token, b.q).status == unpublished && x.validate(old, b.q) == replaced);
    check(x.install(g, [&]{ return b.q; }));
    const auto before = x.lookup(token, a.expiry() - 1);
    const auto after = x.lookup(token, a.expiry());
    check(before.status == ok && before.suffix == 0 && before.cutoff == a.expiry());
    check(after.status == ok && after.suffix == 1 && after.cutoff > before.cutoff);
    check(x.validate(before, a.expiry()) == expired);
    check(x.finish(before, ok, before.event, a.expiry()) == expired);
    check(x.validate(after, after.event) == ok);
    check(x.finish(after, ok, after.event, after.event - 1) == reversed);

    // A delayed producer loses even to an as-yet unpublished newer job.
    x.invalidate(3);
    Frame same = g;
    same.id = 3;
    x.invalidate(4);
    check(!x.install(same, [&]{ return after.event; }));
    same.id = 4;
    check(x.install(same, [&]{ return after.event; }));
    check(!x.install(same, [&]{ return after.event; }));
    check(x.validate(after, after.event) == replaced);
    check(x.finish(after, ok, after.event, after.event) == replaced);
    check(x.lookup(token, after.event).id == 4);

    // No new receipt: a suspended consumer loses its rights. A quartet
    // invalidates even a timely pending reply, followed by a clean epoch.
    check(x.validate(x.lookup(token, after.event), b.expiry()) == expired);
    Frame reset;
    reset.prepare({5, after.event, 0, 0, 0, 0, 0}, {}, 0, end);
    std::promise<void> suspended, resume;
    auto checkpoint = suspended.get_future();
    auto release = resume.get_future();
    Status outcome = unpublished;
    std::thread delayed(suspend_reader, std::ref(x), after.event,
                        std::ref(suspended), std::ref(release), std::ref(outcome));
    const auto reached = checkpoint.wait_for(5s);
    x.invalidate(5);
    const bool installed = x.install(reset, [&]{ return after.event; });
    resume.set_value();
    delayed.join();
    check(reached == std::future_status::ready && installed && outcome == replaced);
    check(x.lookup(token, after.event).status == revoked);
    x.invalidate(6);
    same.id = 6;
    same.epoch = 2;
    check(x.install(same, [&]{ return after.event; }));
    check(x.lookup(token, after.event).epoch == 2);
}

void replay(std::ostream& out) {
    const auto [count, start, end, mode] = record<4>();
    check(count && count <= 10000 && start < end && end <= max_tick && mode <= 3);
    check(mode != 2 || count <= 100);
    std::vector<Row> rows;
    rows.reserve(static_cast<std::size_t>(count));
    for (U id = 1; id <= count; ++id) {
        const auto f = record<5>();
        rows.push_back({id, f[0], f[1], f[2], f[3], f[4], 0});
    }
    check(std::cin.peek() == std::char_traits<char>::eof() && !std::cin.bad());
    if (mode == 3) {
        check(count == 1 && start == 0 && end == 1 && !rows[0].q && rows[0].revoke());
        controls();
        out << "OK\n";
        return;
    }
    Board board(end);
    Channel consumer(board);
    consumer.ready();
    Competitor stress(board);
    if (mode == 1) stress.start();
    History state;
    U epoch = 0, epoch_cut = start, last_hi = 0, last_q = 0;
    bool have_hi = false;
    for (const Row& p : rows) {
        if (mode == 2) std::this_thread::sleep_for(200ms);
        const Timer t{Clock::now(), p.q};
        board.invalidate(p.id);
        const U invalidated = t.elapsed();
        check(start <= p.q && p.q < end && (p.id == 1 || last_q < p.q));
        last_q = p.q;
        U active = 0;
        if (p.revoke()) {
            state = {};
            epoch_cut = p.q;
        } else {
            check(start <= p.lo && p.lo <= p.hi && p.hi <= p.q);
            check(!have_hi || last_hi < p.lo);
            have_hi = true;
            last_hi = p.hi;
            if (p.q >= epoch_cut) state = {};
            if (p.q >= p.expiry()) state = {};
            else {
                if (p.q >= epoch_cut) ++epoch;
                active = epoch;
            }
            epoch_cut = p.expiry();
        }
        Plan plan;
        plan.prepare(state, p, {1, 25});
        Frame frame;
        frame.prepare(p, plan, active, end);
        const U prepared = t.elapsed();
        check(board.install(frame, [&]{
            plan.ns = t.elapsed();
            plan.ready = t.at(plan.ns);
            return plan.ready;
        }));
        if (mode == 1) stress.advance(plan.ready);
        U notify = 0;
        const auto a = consumer.send(t, notify);

        // The next receipt is available only to the scorer, after caller
        // completion. No later observation enters the current projection.
        const auto& r = a.reply;
        out << "A " << p.id << ' ' << invalidated << ' ' << prepared << ' '
            << plan.ns << ' ' << notify << ' ' << a.wake << ' ' << a.event << ' '
            << a.returned << ' ' << a.validate << ' ' << a.validated << ' ' << a.last
            << ' ' << t.at(a.event) << ' ' << t.at(a.last) << ' ' << names[a.status]
            << ' ' << p.id << ' ' << active;
        if (a.status == ok) {
            check(r.id == p.id && r.epoch == active);
            out << ' ' << r.suffix << ' ' << r.value.low.str() << ' '
                << r.value.high.str() << ' ' << r.cutoff;
        } else out << " 0 0 0 0";
        out << '\n';
        const U cut = p.id < count ? rows[static_cast<std::size_t>(p.id)].q : end;
        if (close_window(p, plan, cut, out)) state = plan.next;
    }
}
} // namespace handoff19

int main(int argc, char**) {
    try {
        station18::check(argc == 1);
#ifdef _WIN32
        station18::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream output;
        handoff19::replay(output);
        station18::check(static_cast<bool>(output));
        std::cout << output.str() << std::flush;
        station18::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.19A stream or handoff failure\n";
        return 2;
    }
}
