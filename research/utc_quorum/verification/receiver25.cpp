// B14.25A. Reversible second-owner effects. Nothing leaves this process.
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#ifdef _WIN32
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#endif

namespace receiver25 {
using U = std::uint64_t;
using Clock = std::chrono::steady_clock;
constexpr U ms = 1000000, tick = 100, capacity = 4, attempts = 6;
constexpr U ps_per_us = 1000000;
enum Scenario : U { Fresh, Before, During, After, Loss, NewReceiver, NewSource, NewFrame,
                    Duplicate, Overflow, Timeout, Crossing, Damaged, Renewed,
                    NoWorker, Hidden, StaleGrant, Margin, Equality, Early, Over, Width, NewEra, RestartReplay, Count };

void check(bool ok) { if (!ok) throw std::runtime_error("receiver invariant"); }

struct Ticket {
    U owner, source, era, frame, request, q, cutoff, deadline, lo, hi, radius;
    U limit() const { return std::min({cutoff, deadline, q + 500 * ms}); }
    bool valid_width() const {
        return radius && radius <= 500 && lo <= hi && hi - lo < (2 * radius - 1) * ps_per_us;
    }
    bool matches(const Ticket& a) const {
        return owner == a.owner && source == a.source && era == a.era && frame == a.frame &&
               request == a.request && q == a.q && cutoff == a.cutoff && deadline == a.deadline &&
               lo == a.lo && hi == a.hi && radius == a.radius;
    }
};

struct Result {
    Ticket received{};
    U receiver{}, source{}, era{}, frame{};
    U queued{}, ack{}, taken{}, head{}, first{}, before{}, after{}, decision{}, tail{}, closed{};
    U released{}, reply{}, depth{}, retained{}, sum{};
    const char* state = "not_run";
};

struct Item { U id{}; Ticket ticket{}; };

class Batch {
    bool real, guard;
    U kind;
    Clock::time_point epoch;
    U model = 0, size = 0, read = 0, n, sender = 1, receiver = 1, era = 1, frame = 1;
    std::array<Item, capacity> ring{};
    std::array<Ticket, attempts> records{};
    std::array<Result, attempts> results{};
    std::array<bool, attempts + 1> used{};
    std::atomic<U> gate{0}, phase{0};
    std::atomic<bool> failed{false};
    std::mutex domain;
    U count = 0, published = 0, start_notice = 0, end_notice = 0, handoff = 0;
    volatile U total = 0;

    U now() const {
        if (!real) return model;
        return static_cast<U>(std::chrono::duration_cast<std::chrono::nanoseconds>(
            Clock::now() - epoch).count());
    }
    void until(U t) {
        if (!real) { model = std::max(model, t); return; }
        while (now() < t) std::this_thread::yield();
    }
    void await(U target) const {
        while (phase.load() < target) {
            check(now() < 3000 * ms && !failed.load());
            std::this_thread::yield();
        }
    }
    // One modification order for sender/receiver observations and publication.
    // The low two bits record withdraw (1) or known loss (2).
    U observe(U notice = 0) {
        U old = gate.load();
        for (;;) {
            U value = ((old >> 2) + 1) * 4 + std::max(old & U{3}, notice);
            if (gate.compare_exchange_strong(old, value)) return value;
        }
    }
    void publish() {
        start_notice = now();
        published = observe(kind == Loss ? 2 : 1);
        end_notice = now();
    }
    void interleave() {
        if (!real) { publish(); return; }
        phase.store(2);
        await(3);
    }

    void offer(U id) {
        const U request = (kind == Duplicate || kind == RestartReplay) ? 1 : id + 1;
        const U lo = 1000000000000ULL + 1000000 * request;
        U due = 420 * ms;
        if (kind == Timeout || kind == Crossing || (kind >= Margin && kind <= Over)) due = 2 * ms;
        Ticket t{1, 1, 1, 1, request, 0, 450 * ms, due, lo,
                 lo + (kind == Width ? 499 : 498) * ps_per_us, 250};
        auto& r = results[id];
        records[id] = t;
        if (!t.valid_width()) r.state = "wide";
        else if (sender != t.source || receiver != t.owner || era != t.era || frame != t.frame || (gate.load() & 3)) r.state = "ungranted";
        else if (now() + tick >= t.limit()) r.state = "sender_expired";
        else if (size == capacity) r.state = "overflow";
        else {
            r.queued = now();
            ring[size++] = {id, t};
            r.state = "queued";
        }
        r.depth = size;
        r.ack = now();
        // A late acknowledgment cannot create a valid lease.
        if (size && ring[size-1].id == id && r.ack + tick >= t.limit()) {
            --size;
            r.depth = size;
            r.state = "sender_expired";
        }
    }

    void consume() {
        std::unique_lock<std::mutex> lock(domain);
        Item value = ring[read];
        read = (read + 1) % capacity;
        --size;
        auto& r = results[value.id];
        const auto& original = records[value.id];
        const auto& t = value.ticket;
        r.taken = now();
        r.received = t;
        r.receiver = receiver;
        r.source = sender;
        r.frame = frame;
        r.era = era;
        r.head = observe();
        r.first = now();
        if (!original.matches(t) || !t.valid_width()) r.state = "binding";
        else if (!t.request || t.request > attempts) r.state = "binding";
        else if (used[t.request]) r.state = "duplicate";
        else if (guard && t.owner != receiver) r.state = "restart";
        else if (guard && t.source != sender) r.state = "source";
        else if (guard && t.era != era) r.state = "era";
        else if (guard && t.frame != frame) r.state = "replaced";
        else if (guard && (r.head & 3)) r.state = (r.head & 3) == 2 ? "loss" : "withdrawn";
        else if (guard && r.first + tick >= t.limit()) r.state = "expired";
        else {
            r.before = now();
            const U previous = total;
            total = previous + t.request + 41;
            ++count;
            used[t.request] = true;
            r.after = now();
            if (kind == During) interleave();
            if (kind == Crossing) until(t.limit() + 1);
            if (kind == Margin) until(t.limit() - tick);
            if (kind == Equality) until(t.limit());
            if (kind == Early) until(t.limit() - 2 * tick);
            if (kind == Over) until(t.limit() + tick);
            r.decision = now();
            r.tail = observe();
            if (kind == After) interleave();
            r.closed = now();
            const bool revoked = (r.tail & 3) != 0;
            const bool late = r.closed + tick >= t.limit();
            if (guard && (revoked || late)) {
                --count;
                total = previous;
                used[t.request] = false;
                r.state = revoked ? (late ? "both" : "cancel") : "rollback";
            } else r.state = "committed";
        }
        r.retained = count;
        r.sum = total;
        r.released = now();
        lock.unlock();
        r.reply = now();
    }

    void receive() {
        if (real) await(1);
        if (kind == Timeout) until(3 * ms);
        if (kind == Overflow) until(1 * ms);
        while (size) {
            consume();
            if (kind == RestartReplay && size) ++receiver;
        }
        if (real) phase.store(4);
    }

public:
    Batch(bool paced, bool check_again, U scenario)
        : real(paced), guard(check_again), kind(scenario), epoch(Clock::now()),
          n(kind == Overflow ? attempts : ((kind == Duplicate || kind == RestartReplay) ? 2 : 1)) {}

    void run(std::ostream& out, U repeat) {
        // The producer returns its private acknowledgments before any
        // receiver is allowed to take a slot. Errors never renew a ticket.
        for (U i = 0; i < n; ++i) offer(i);
        if (kind == Before || kind == Loss) publish();
        if (kind == NewReceiver) ++receiver;
        if (kind == NewSource) ++sender;
        if (kind == NewFrame) ++frame;
        if (kind == NewEra) ++era;
        if (kind == StaleGrant) { publish(); check((observe() & 3) == 1); }
        if (size && kind == Damaged) ++ring[0].ticket.lo;
        if (size && kind == Renewed) ++ring[0].ticket.deadline;
        handoff = now();
        if (kind == NoWorker) {
            for (U i = 0; i < size; ++i) results[ring[i].id].state = "unavailable";
        } else if (real) {
            std::thread worker([&] {
                try { receive(); }
                catch (...) { failed.store(true); }
            });
            try {
                phase.store(1);
                if (kind == During || kind == After) {
                    await(2);
                    if (phase.load() == 2) { publish(); phase.store(3); }
                }
            } catch (...) {
                failed.store(true);
                worker.join();
                throw;
            }
            worker.join();
            check(!failed.load() && phase.load() == 4);
        } else receive();
        out << "B " << repeat << ' ' << kind << ' ' << n << ' ' << handoff << ' '
            << start_notice << ' ' << published << ' ' << end_notice << ' ' << count
            << ' ' << total << ' ' << gate.load() << '\n';
        for (U i = 0; i < n; ++i) {
            const auto& t = records[i];
            const auto& r = results[i];
            out << "R " << i + 1 << ' ' << t.request << ' ' << t.limit() << ' '
                << r.queued << ' ' << r.ack << ' ' << r.depth << ' ' << r.taken << ' '
                << r.head << ' ' << r.first << ' ' << r.before << ' ' << r.after << ' '
                << r.decision << ' ' << r.tail << ' ' << r.closed << ' ' << r.released << ' '
                << r.reply << ' ' << r.retained << ' ' << r.sum << ' ' << r.state << '\n';
            const auto& d = r.received;
            out << "T " << d.owner << ' ' << d.source << ' ' << d.era << ' ' << d.frame
                << ' ' << d.request << ' ' << d.q << ' ' << d.cutoff << ' ' << d.deadline
                << ' ' << d.lo << ' ' << d.hi << ' ' << d.radius << ' ' << r.receiver
                << ' ' << r.source << ' ' << r.era << ' ' << r.frame << '\n';
        }
    }
};

void run(std::ostream& out) {
    std::string line, rest;
    check(bool(std::getline(std::cin, line)) && !std::getline(std::cin, rest));
    std::istringstream in(line);
    U real = 0, guarded = 0, repeats = 0;
    check(bool(in >> real >> guarded >> repeats));
    check(real <= 1 && guarded <= 1 && repeats >= 1 && repeats <= 96);
    check(line == std::to_string(real) + " " + std::to_string(guarded) + " " + std::to_string(repeats));
    out << "S25 " << line << '\n';
    for (U j = 0; j < repeats; ++j) {
        for (U k = 0; k < Count; ++k) {
            if (real && k >= Margin && k <= Over) continue;
            Batch(real != 0, guarded != 0, k).run(out, j);
        }
    }
}
} // namespace receiver25

int main(int argc, char**) {
    try {
        receiver25::check(argc == 1);
#ifdef _WIN32
        receiver25::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream out;
        receiver25::run(out);
        std::cout << out.str() << std::flush;
        receiver25::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.25A control or receiver failure\n";
        return 2;
    }
}
