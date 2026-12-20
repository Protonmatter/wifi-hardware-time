// B14.24B. Select observations at a fixed as-of cutoff on a paced replay.
// The pinned B14.23 sink copies candidates privately. Nothing is released.
#include "pace23.hpp"

namespace pace24 {
using namespace pace23;
constexpr U lag = hard - 200000;

struct Policy {
    bool ready_only;
    U extra_id, extra_ticks;
};

void validate(const Trial& t, const Input& job, const Policy& policy) {
    const auto& cfg = job.config;
    check(!job.measure && cfg.radius == 500 && cfg.capacity == 16 && cfg.delay == delay);
    check(cfg.lag == lag && cfg.end <= station18::max_tick - hard);
    check(t.first && t.first <= job.targets.size() && t.count && t.count <= 1200);
    check(t.first - 1 + t.count <= job.targets.size());
    check((t.stall == 0) == (t.duration == 0) && t.stall <= t.count && t.duration <= 6000000);
    check(job.targets.size() == 1 + (cfg.end - cfg.start - 1) / step);
    for (U i = 0; i < job.targets.size(); ++i)
        check(job.targets[i] == cfg.start + step * i);
    check((policy.extra_id == 0) == (policy.extra_ticks == 0));
    check(policy.extra_ticks <= 6000000 && policy.extra_id <= job.rows.size());
    if (policy.extra_id) {
        const auto& p = job.rows[policy.extra_id - 1];
        check(p.timely() && p.q >= job.targets[t.first - 1]);
        check(p.q <= job.targets[t.first - 1 + t.count - 1] + lag);
    }
}

struct Selection {
    U mask = 0, prepared = 0;
};

void compute(Event& e, Selection& audit, const Policy& policy, U cut, Evidence& history,
             const std::vector<U>& receipts, Counter& clock, const label22::Config& cfg) {
    const bool tail = e.x + hard >= cfg.end;
    std::array<label22::Obs, label22::history_limit> selected{};
    U n = 0;
    if (!tail) {
        // Always preserve the original epoch, including pending observations,
        // revocations and expiry. Only the intersection uses the filtered set.
        history.expire(cut);
        for (U i = 0; i < history.size; ++i) {
            const auto& p = history.data[i];
            const U extra = p.id == policy.extra_id ? policy.extra_ticks : 0;
            // V is modeled, not a physical validation witness. Check V+1
            // even for omitted observations, so overflow cannot look pending.
            const U due = later(receipts[p.id - 1], delay + extra + 1);
            if (policy.ready_only ? due > cut : p.q + delay >= cut) continue;
            audit.mask |= U{1} << i; // Bit zero names the oldest active positive.
            selected[n++] = p;
            e.ready = std::max(e.ready, due);
        }
    }
    audit.prepared = clock.read();
    e.begin = policy.ready_only ? clock.read() : clock.await_tick(e.ready);
    if (tail) e.candidate = Answer{Status::tail};
    else if (!history.size || e.x < history.first) e.candidate = Answer{Status::unsupported};
    else e.candidate = label22::project(selected.data(), n, e.x, cfg.radius);
    e.computed = clock.read();
}

void run(std::ostream& out) {
    const auto [real, first, count, stall, duration, mode, id, extra] = label22::line<8>();
    check(real <= 1 && mode <= 1);
    const Trial t{real != 0, first, count, stall, duration};
    const Policy policy{mode != 0, id, extra};
    const auto job = label22::parse();
    validate(t, job, policy);
    const auto& cfg = job.config;
    const U start = job.targets[first - 1];
    std::vector<Event> events(count);
    std::vector<Selection> audit(count);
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
        // Even after a serialized wait the represented order is Q, C, x
        // on ties. Actual replay marks can be later than all three.
        const U q = prefix < job.rows.size() ? job.rows[prefix].q : station18::max_tick;
        const U cut = released < admitted ?
            std::min(pending[released % pending.size()]->x + lag, cfg.end) :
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
            compute(e, audit[released], policy, cut, history, receipts, clock, cfg);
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

    out << "P24 " << clock.frequency << ' ' << first << ' ' << count << ' ' << warm
        << ' ' << mode << '\n';
    for (U i = warm; i < prefix; ++i)
        out << "Q " << i + 1 << ' ' << receipts[i] << '\n';
    for (U i = 0; i < count; ++i) {
        const auto& e = events[i];
        // Overflow retains arithmetic for audit only. No take or completion.
        const auto& a = e.pop_seq ? e.delivered : e.candidate;
        const bool ok = a.state == Status::ok;
        out << "E " << e.id << ' ' << e.x << ' ' << e.admission << ' ' << e.frontier
            << ' ' << e.prefix << ' ' << e.ready << ' ' << e.begin << ' ' << e.computed
            << ' ' << e.push_seq << ' ' << e.push_mark << ' ' << e.depth << ' ' << name(a.state)
            << ' ' << (ok ? a.low.value.str() : "0") << ' ' << (ok ? a.high.value.str() : "0")
            << ' ' << e.pop_seq << ' ' << e.pop_mark << ' ' << e.done
            << ' ' << audit[i].mask << ' ' << audit[i].prepared << '\n';
    }
    out << "S " << peak << ' ' << sink.peak << '\n';
}
} // namespace pace24

int main(int argc, char**) {
    try {
        station18::check(argc == 1);
#ifdef _WIN32
        station18::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream out;
        pace24::run(out);
        station18::check(static_cast<bool>(out));
        std::cout << out.str() << std::flush;
        station18::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.24B request or paced worker failure\n";
        return 2;
    }
}
