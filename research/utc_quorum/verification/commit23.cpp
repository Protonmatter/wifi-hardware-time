// B14.23A. Trusted generated requests and in-memory effects only.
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
    const bool sim = s.mode == "sim", block = s.mode == "blocked";
    check(sim || block || s.mode == "timed");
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
            check(a.x && a.x <= 10000 && a.y >= 2 && a.y <= 20001 && !a.z && !a.pause);
            if (k == "seal") {
                check(block && a.lane == 2 && a.y % 2 == 1);
                ++seals;
            }
        } else if (k == "take" || k == "fence") {
            check(a.x && a.x <= capacity && a.y <= 10000000 && a.z <= 10000000 &&
                  (sim || (!a.y && !a.z)));
            if (k == "fence") { check(block && a.lane == 1); ++fences; }
        } else if (k == "probe" || k == "unsafe") {
            check(sim && a.x && a.x <= capacity && !a.y && !a.z && !a.pause);
        } else {
            check((k == "restart" || k == "stop" || k == "loss" ||
                   k == "invalidate" || k == "hold") && !a.x && !a.y && !a.z &&
                  (k == "hold") == (a.pause != 0));
        }
        previous[a.lane] = a.due;
        if (sim && k == "take") previous[0] += a.y + a.pause + a.z;
        if (sim && k == "hold") previous[0] += a.pause;
        budget += a.pause;
        canonical << a.lane << ' ' << a.due << ' ' << k << ' ' << a.x << ' '
                  << a.y << ' ' << a.z << ' ' << a.pause << '\n';
        s.ops.push_back(a);
    }
    check(budget <= 200000000 && fences == U(block) && seals == U(block));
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
      release = 0, reply = 0, limit = 0, total = 0, count = 0, owner = 0,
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
    U probed = 0;
    // Volatile keeps the actual stores in this instrumentation. All access
    // including rollback and the consumed marker is protected by mutex.
    volatile U total = 0;
    U count = 0;
    std::atomic<bool> prepared{false}, waiting{false};
    const bool sim;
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

    const char* validate(const Ticket& t, U time) const {
        if (!t.owner) return "absent";
        if (t.owner != owner) return "incarnation";
        if (current.id != t.frame.id) return "replaced";
        if (lost || grant != 2 * t.frame.era) return "authority";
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
        if (k == "loss") { lost = true; return "lost"; }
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
        if (k == "hold") {
            if (!sim) wait(e.validate + a.pause);
            return "held";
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
            if (const auto why = validate(candidate, e.validate)) return why;
            t = candidate;
            return "queued";
        }
        if (t.owner) e.limit = t.limit();
        if (k == "unsafe") {
            check(probed == slot && !consumed[slot]);
            probed = 0;
            return "unsafe";
        }
        if (consumed[slot]) return "duplicate";
        if (const auto why = validate(t, e.validate)) return why;
        if (k == "probe") { probed = slot; return "checked"; }
        return "candidate";
    }

public:
    explicit Sink(bool mock) : sim(mock), start(Clock::now()) {}

    void apply(const Op& a, Entry& e) {
        const bool seal = a.kind == "seal", fence = a.kind == "fence";
        if (!sim) wait(a.due);
        if (seal) await(prepared);
        e.call = sim ? a.due : now();
        std::unique_lock<std::mutex> lock(mutex, std::defer_lock);
        if (!lock.try_lock()) {
            e.blocked = 1;
            if (seal) waiting = true;
            lock.lock();
        } else check(!seal);
        e.locked = sim ? a.due + (a.kind == "take" ? a.y : 0) : now();
        e.order = ++order;
        e.validate = sim ? e.locked : now();
        e.result = transition(a, e);
        e.checked = sim ? e.validate + (a.kind == "hold" ? a.pause : 0) : now();
        if (fence) {
            prepared = true;
            await(waiting);
        }
        const bool unsafe = a.kind == "unsafe";
        if (unsafe || std::string_view(e.result) == "candidate") {
            const U prior = total;
            e.before = sim ? e.validate : now();
            if (!sim && a.pause) wait(e.before + a.pause);
            total = prior + tickets[a.x].action;
            ++count;
            consumed[a.x] = 1;
            e.after = sim ? e.before + a.pause : now();
            // If retained, the store above is the linearization point.
            // No other operation can observe a tentative state.
            if (!unsafe && e.after + tick >= e.limit) {
                total = prior;
                --count;
                consumed[a.x] = 0;
                e.result = e.after >= e.limit ? "crossed" : "margin";
            } else if (!unsafe) e.result = "committed";
        }
        e.total = total;
        e.count = count;
        e.owner = owner;
        e.frame = current.id;
        e.grant = grant;
        e.stopped = U(stopped);
        e.lost = U(lost);
        e.release = sim ? std::max(e.checked, e.after) : now();
        lock.unlock();
        e.reply = sim ? e.release + (a.kind == "take" ? a.z : 0) : now();
    }
};

void run(const Script& s) {
    std::vector<Entry> entries(s.ops.size());
    Sink sink(s.mode == "sim");
    std::atomic<bool> failed{false};
    auto lane = [&](U index) {
        try {
            for (std::size_t i = 0; i < s.ops.size(); ++i)
                if (s.ops[i].lane == index) sink.apply(s.ops[i], entries[i]);
        } catch (...) { failed = true; }
    };
    if (s.mode == "sim") lane(0);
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
                  << ' ' << e.total << '\n';
    }
}
}

int main() {
    try { run(read_script()); return 0; }
    catch (...) { return 2; }
}
