// B14.24A. Trusted generated requests and in-memory effects only.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

namespace {
using U = std::uint64_t;
using Clock = std::chrono::steady_clock;
constexpr U tick = 100, horizon = 900000000, lease = 500000000, capacity = 4096;

void check(bool ok) { if (!ok) throw std::runtime_error("script"); }

struct Op {
    U lane, due;
    std::string kind;
    U x, y, z, pause;
};

struct Script {
    std::string mode;
    std::vector<Op> ops;
};

// Only a small trusted script is accepted. No supplied verdict, ticket,
// payload, clock sample, generation or effect. No uncontrolled live sleeps.
Script read_script() {
    Script s;
    U n = 0;
    std::string bytes;
    char c;
    while (std::cin.get(c)) {
        check(bytes.size() < 2000000);
        bytes += c;
    }
    std::istringstream input(bytes);
    check(bool(input >> s.mode >> n) && n && n <= 10000);
    const bool sim = s.mode == "sim-on" || s.mode == "sim-off";
    check(sim || s.mode == "timed-on" || s.mode == "timed-off");
    std::ostringstream canonical;
    canonical << s.mode << ' ' << n << '\n';
    U previous[3]{}, budget = 0, fences = 0, seals = 0;
    for (U i = 0; i < n; ++i) {
        Op a{};
        check(bool(input >> a.lane >> a.due >> a.kind >> a.x >> a.y >> a.z >> a.pause));
        check(a.lane < 3 && (!sim || !a.lane) && a.due <= 1100000000 &&
              a.due >= previous[a.lane] && a.pause <= 10000000);
        const auto& k = a.kind;
        if (k == "put") check(a.x && a.x <= capacity && a.y && a.y <= capacity &&
                              a.z > a.due && a.z <= 1500000000 && !a.pause);
        else if (k == "frame") check(a.x && a.x <= 10000 && a.y > a.due &&
                                     a.y <= 1500000000 && !a.z && !a.pause);
        else if (k == "notice" || k == "seal") {
            check(a.x && a.x <= 10000 && a.y >= 2 && a.y <= 20001 && !a.z && (!a.pause || !sim));
            if (k == "seal") {
                check(!sim && a.lane == 2 && a.y % 2 == 1);
                ++seals;
            }
        } else if (k == "take" || k == "fence") {
            check(a.x && a.x <= capacity && a.y <= 10000000 && a.z <= 10000000 &&
                  (sim || (!a.y && !a.z)));
            if (k == "fence") {
                if (sim) check(a.y >= 1 && a.y <= 5);
                else { check(a.lane == 1); ++fences; }
            }
        } else if (k == "loss") {
            check(a.x && a.x <= 10000 && !a.y && !a.z && !a.pause);
        } else {
            check((k == "restart" || k == "stop" || k == "invalidate") &&
                  !a.x && !a.y && !a.z && !a.pause);
        }
        previous[a.lane] = a.due;
        if (sim && k == "take") previous[0] += a.y + a.pause + a.z;
        if (sim && k == "fence") previous[0] += a.pause + a.z;
        budget += a.pause;
        canonical << a.lane << ' ' << a.due << ' ' << k << ' ' << a.x << ' '
                  << a.y << ' ' << a.z << ' ' << a.pause << '\n';
        s.ops.push_back(a);
    }
    check(budget <= 200000000 && fences == seals && seals <= 1);
    check(canonical.str() == bytes);
    return s;
}

struct Frame {
    U id = 0, era = 0, q = 0, cutoff = 0, value = 0;
};

struct Ticket {
    Frame frame;
    U owner = 0, request = 0, deadline = 0, action = 0;
    U limit() const {
        return std::min({frame.cutoff, frame.q + lease, horizon, deadline});
    }
};

struct Entry {
    U order = 0, call = 0, locked = 0, validate = 0, checked = 0, before = 0, after = 0,
      pub_start = 0, pub_end = 0, publication = 0, head = 0, closing = 0, tail = 0,
      closed = 0, release = 0, reply = 0, limit = 0, total = 0, count = 0, owner = 0,
      frame = 0, grant = 0, stopped = 0, lost = 0, blocked = 0;
    const char* result = nullptr;
};

class Sink {
    std::mutex mutex;
    Frame current{};
    U owner = 1, generation = 0, grant = 0, order = 0;
    bool stopped = false, lost = false;
    // Never recycle a queue handle. Keep request tombstones through retries.
    std::vector<Ticket> tickets = std::vector<Ticket>(capacity + 1);
    std::vector<U> reserved = std::vector<U>(capacity + 1);
    std::vector<unsigned char> consumed = std::vector<unsigned char>(capacity + 1);
    // One sequentially consistent modification order, independent of the sink.
    // High 32 bits count operations, then 16-bit owner and 16-bit watermark.
    // At most 30,000 marks, 10,001 owners and 20,001 protocol tokens.
    static constexpr U loss_token = 65535;
    std::atomic<U> intent{U(1) << 16};
    U observe(U target = 0, U token = 0, bool reset = false) {
        U old = intent.load();
        for (;;) {
            const U ordinal = (old >> 32) + 1;
            const U who = (old >> 16) & 65535;
            const U mark = old & 65535;
            const U next = (ordinal << 32) | ((reset ? who + 1 : who) << 16)
                | (reset ? 0 : target == who ? std::max(mark, token) : mark);
            if (intent.compare_exchange_strong(old, next)) return next;
        }
    }
    // Volatile keeps the actual stores in this instrumentation. All access
    // including rollback and the consumed marker is protected by mutex.
    volatile U total = 0;
    U count = 0;
    std::atomic<bool> prepared{false}, waiting{false};
    const bool sim, guard;
    const Clock::time_point start;

    U now() const {
        return U(std::chrono::duration_cast<std::chrono::nanoseconds>(
                     Clock::now() - start).count());
    }
    void wait(U target) const {
        while (now() < target) std::this_thread::yield();
    }
    void await(const std::atomic<bool>& flag) const {
        while (!flag.load()) {
            check(now() < 5000000000ULL);
            std::this_thread::yield();
        }
    }

    const char* validate(const Ticket& t, U time, U head) const {
        if (!t.owner) return "absent";
        if (t.owner != owner) return "incarnation";
        if (current.id != t.frame.id) return "replaced";
        if (lost || grant != 2 * t.frame.era) return "authority";
        if (guard && (head & 65535) > grant) return "pending";
        if (time >= t.limit()) return "expired";
        return nullptr;
    }

    const char* transition(const Op& a, Entry& e) {
        const auto& k = a.kind;
        if (k == "frame") {
            if (stopped) return "stopped";
            current = {++generation, a.x, a.due, a.y, 41};
            return "published";
        }
        if (k == "invalidate") { current = {}; return "invalidated"; }
        if (k == "stop") { stopped = true; return "stopped"; }
        // A message arriving before its intended incarnation may not become
        // current while waiting for the sink lock.
        if (k != "fence" && e.publication && ((e.publication >> 16) & 65535) != a.x)
            return "foreign";
        if (k == "loss") {
            if (a.x != owner) return "foreign";
            if (lost) return "ignored";
            lost = true;
            return "lost";
        }
        if (k == "restart") {
            ++owner;
            grant = generation = 0;
            current = {};
            stopped = lost = false;
            return "restarted";
        }
        if (k == "notice" || k == "seal") {
            if (a.x != owner) return "foreign";
            if (lost) return "lost";
            if (a.y <= grant) return "ignored";
            grant = a.y;
            return "delivered";
        }
        const U slot = a.x;
        auto& t = tickets[slot];
        if (k == "put") {
            if (reserved[a.y] == owner) return "duplicate";
            // A refused enqueue is terminal too. A retry must not gain
            // another deadline just because the original queueing failed.
            reserved[a.y] = owner;
            if (t.owner) return "duplicate";
            if (!current.id) return "empty";
            // Generated action only. Q and both time bounds are immutable.
            Ticket candidate{current, owner, a.y, a.z, current.value + a.y};
            e.limit = candidate.limit();
            if (const auto why = validate(candidate, e.validate, e.head)) return why;
            t = candidate;
            return "queued";
        }
        if (t.owner) e.limit = t.limit();
        if (consumed[slot]) return "duplicate";
        if (const auto why = validate(t, e.validate, e.head)) return why;
        return "candidate";
    }

public:
    explicit Sink(const std::string& mode) :
        sim(mode.find("sim-") == 0), guard(mode.find("-on") != std::string::npos),
        start(Clock::now()) {}

    void apply(const Op& a, Entry& e) {
        const bool seal = a.kind == "seal", fence = a.kind == "fence";
        const bool revoke = seal || (a.kind == "notice" && a.y % 2);
        if (!sim) wait(a.due);
        if (seal) await(prepared);
        e.call = sim ? a.due : now();
        if (revoke || a.kind == "loss") {
            e.pub_start = sim ? a.due : now();
            e.publication = observe(a.x, revoke ? a.y : loss_token);
            e.pub_end = sim ? a.due : now();
        }
        std::unique_lock<std::mutex> lock(mutex, std::defer_lock);
        if (!lock.try_lock()) {
            e.blocked = 1;
            if (seal) waiting = true;
            lock.lock();
        } else check(!seal);
        e.locked = sim ? a.due + (a.kind == "take" ? a.y : 0) : now();
        e.order = ++order;
        auto inject = [&](U phase, U stamp) {
            // Virtual publication only. A later notice applies it separately.
            if (sim && fence && a.y == phase) {
                e.pub_start = e.pub_end = stamp;
                e.publication = observe(1, 3);
            }
        };
        inject(1, e.locked);
        e.validate = sim ? e.locked : now();
        e.head = observe(0, 0, a.kind == "restart");
        e.result = transition(a, e);
        e.checked = sim ? e.validate : now();
        if (fence && !sim) {
            prepared = true;
            await(waiting);
        }
        inject(2, e.checked);
        const bool staged = std::string_view(e.result) == "candidate";
        const U prior = total;
        if (staged) {
            e.before = sim ? e.checked : now();
            if (!sim && a.pause) wait(e.before + a.pause);
            total = prior + tickets[a.x].action;
            ++count;
            consumed[a.x] = 1;
            e.after = sim ? e.before + a.pause : now();
        } else if (!sim && (seal || a.kind == "notice") && a.pause) {
            wait(e.checked + a.pause);
        }
        e.closing = sim ? std::max(e.checked, e.after) : now();
        inject(3, e.closing);
        e.tail = observe();
        inject(4, e.closing);
        e.closed = sim ? e.closing + (fence ? a.z : 0) : now();
        inject(5, e.closed);
        if (staged) {
            const bool signal = guard && (e.tail & 65535) > grant;
            const bool expired = e.closed + tick >= e.limit;
            if (signal || expired) {
                total = prior;
                --count;
                consumed[a.x] = 0;
                e.result = signal ? (expired ? "both" : "rollback")
                                  : (e.closed >= e.limit ? "crossed" : "margin");
            } else e.result = "committed";
        }
        e.total = total;
        e.count = count;
        e.owner = owner;
        e.frame = current.id;
        e.grant = grant;
        e.stopped = U(stopped);
        e.lost = U(lost);
        e.release = sim ? e.closed : now();
        lock.unlock();
        e.reply = sim ? e.release + (a.kind == "take" ? a.z : 0) : now();
    }
};

void run(const Script& s) {
    std::vector<Entry> entries(s.ops.size());
    Sink sink(s.mode);
    std::atomic<bool> failed{false};
    auto lane = [&](U index) {
        try {
            for (std::size_t i = 0; i < s.ops.size(); ++i)
                if (s.ops[i].lane == index) sink.apply(s.ops[i], entries[i]);
        } catch (...) { failed = true; }
    };
    if (s.mode.find("sim-") == 0 || std::all_of(s.ops.begin(), s.ops.end(),
            [](const Op& op) { return op.lane == 0; })) lane(0);
    else {
        // A controlled producer exit. The consumer cannot begin until
        // producer return. Notification and consumption are then concurrent.
        std::thread producer(lane, 0);
        producer.join();
        std::thread notifier(lane, 2);
        lane(1);
        notifier.join();
    }
    check(!failed);
    for (std::size_t i = 0; i < entries.size(); ++i) {
        const auto& e = entries[i];
        std::cout << i + 1 << ' ' << e.order << ' ' << e.call << ' ' << e.locked
                  << ' ' << e.validate << ' ' << e.checked << ' ' << e.before << ' ' << e.after << ' '
                  << e.release << ' ' << e.reply << ' ' << e.blocked << ' ' << e.result
                  << ' ' << e.limit << ' ' << e.owner << ' ' << e.frame << ' '
                  << e.grant << ' ' << e.stopped << ' ' << e.lost << ' ' << e.count
                  << ' ' << e.total << ' ' << e.pub_start << ' ' << e.pub_end << ' ' << e.publication
                  << ' ' << e.head << ' ' << e.closing << ' ' << e.tail << ' ' << e.closed << '\n';
    }
}
}

int main() {
    try { run(read_script()); return 0; }
    catch (...) { return 2; }
}
