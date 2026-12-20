// B14.25B. All policies use the same frozen Q prefix and the same private sink.
#include "pace23.hpp"

namespace hybrid25 {
using namespace pace23;
constexpr U lag = 4800000, reserve = 100000;
enum Mode : U { Wait = 0, Ready = 1, Hybrid = 2 };

struct Evaluation {
    U mark{}, mask{}, wake{};
    Status state{};
};
struct Trace {
    std::array<Evaluation, label22::history_limit + 1> steps{};
    U count{};
};

void evaluate(Event& e, Trace& trace, U mode, U cut, Evidence& history,
              const std::vector<U>& due, Counter& clock, const label22::Config& cfg) {
    const bool tail = e.x + hard >= cfg.end;
    if (!tail) history.expire(cut);
    const U horizon = later(cut, reserve);
    U wake = 0;
    if (!tail && mode == Wait) {
        for (U i = 0; i < history.size; ++i) {
            const auto& o = history.data[i];
            if (o.q + delay < cut) wake = std::max(wake, due[o.id - 1]);
        }
    }
    for (;;) {
        check(trace.count < trace.steps.size());
        auto& step_log = trace.steps[trace.count++];
        step_log.wake = wake;
        step_log.mark = wake ? clock.await_tick(wake) : clock.read();
        if (trace.count == 1) e.begin = step_log.mark;
        const U available = mode == Ready ? cut :
            (mode == Hybrid ? std::min(step_log.mark, horizon) : step_log.mark);
        U n = 0, next = 0;
        e.ready = 0;
        std::array<label22::Obs, label22::history_limit> selected{};
        if (!tail) {
            for (U i = 0; i < history.size; ++i) {
                const auto& o = history.data[i];
                if (o.q + delay >= cut) continue;
                const U completion = due[o.id - 1];
                if (completion > available) {
                    // Timer emulation uses completion times only. No pending
                    // timestamp payload participates in this decision.
                    next = next ? std::min(next, completion) : completion;
                    continue;
                }
                step_log.mask |= U{1} << i;
                selected[n++] = o;
                e.ready = std::max(e.ready, completion);
            }
        }
        if (tail) e.candidate = Answer{Status::tail};
        else if (!history.size || e.x < history.first)
            e.candidate = Answer{Status::unsupported};
        else e.candidate = label22::project(selected.data(), n, e.x, cfg.radius);
        step_log.state = e.candidate.state;
        if (mode != Hybrid || next == 0 || available >= horizon ||
            (step_log.state != Status::unverified && step_log.state != Status::wide)) break;
        wake = std::min(next, horizon);
    }
    e.computed = clock.read();
}

void run(std::ostream& out) {
    const auto [real, first, count, stall, duration, mode, stride, extra] = label22::line<8>();
    check(real <= 1 && mode <= Hybrid && extra <= 3000000 && (stride == 0) == (extra == 0));
    check(stride == 0 || stride == 1 || stride == 2 || stride == 5);
    const Trial trial{real != 0, first, count, stall, duration};
    const auto job = label22::parse();
    const auto& cfg = job.config;
    check(!job.measure && cfg.radius <= 500 && cfg.capacity == 16 && cfg.delay == delay);
    check(cfg.lag == lag && cfg.end <= station18::max_tick - hard - 3000000);
    check(first && first <= job.targets.size() && count && count <= 1200);
    check(first - 1 + count <= job.targets.size());
    check((stall == 0) == (duration == 0) && stall <= count && duration <= 6000000);
    check(job.targets.size() == 1 + (cfg.end - cfg.start - 1) / step);
    for (U i = 0; i < job.targets.size(); ++i)
        check(job.targets[i] == cfg.start + i * step);
    const U start = job.targets[first - 1];
    std::vector<Event> events(count);
    std::vector<Trace> traces(count);
    std::vector<U> receipts(job.rows.size()), due(job.rows.size());
    Evidence history;
    U prefix = 0, positives = 0;
    while (prefix < job.rows.size() && job.rows[prefix].q < start) {
        const auto& p = job.rows[prefix];
        history.receive(p);
        receipts[prefix] = p.q;
        if (p.timely()) due[prefix] = later(p.q, delay + 1);
        ++prefix;
    }
    const U warm = prefix;
    std::array<Event*, 16> pending{};
    U admitted = 0, released = 0, peak = 0;
    Counter clock(start, trial.real);
    Output sink(clock, trial);
    while (released < count) {
        const U q = prefix < job.rows.size() ? job.rows[prefix].q : station18::max_tick;
        const U cut = released < admitted ?
            std::min(pending[released % pending.size()]->x + lag, cfg.end) : station18::max_tick;
        const U x = admitted < count ? job.targets[first - 1 + admitted] : station18::max_tick;
        if (q <= cut && q <= x) {
            clock.await_tick(q);
            const auto& p = job.rows[prefix];
            history.receive(p);
            receipts[prefix] = clock.read();
            if (p.timely()) {
                const U added = stride && positives % stride == 0 ? extra : 0;
                due[prefix] = later(receipts[prefix], delay + added + 1);
                ++positives;
            }
            ++prefix;
        } else if (cut <= x) {
            auto& e = *pending[released % pending.size()];
            e.frontier = clock.await_tick(cut);
            e.prefix = prefix;
            evaluate(e, traces[released], mode, cut, history, due, clock, cfg);
            sink.push(e);
            ++released;
        } else {
            check(admitted - released < pending.size());
            clock.await_tick(x);
            auto& e = events[admitted];
            e.id = first + admitted;
            e.x = x;
            pending[admitted % pending.size()] = &e;
            ++admitted;
            peak = std::max(peak, admitted - released);
            e.admission = clock.read();
        }
    }
    sink.finish();
    out << "P25 " << clock.frequency << ' ' << first << ' ' << count << ' ' << warm
        << ' ' << mode << ' ' << cfg.radius << ' ' << stride << ' ' << extra << '\n';
    for (U i = warm; i < prefix; ++i)
        out << "Q " << i + 1 << ' ' << receipts[i] << ' ' << due[i] << '\n';
    for (U i = 0; i < count; ++i) {
        const auto& e = events[i];
        const auto& a = e.pop_seq ? e.delivered : e.candidate;
        const bool ok = a.state == Status::ok;
        out << "E " << e.id << ' ' << e.x << ' ' << e.admission << ' ' << e.frontier
            << ' ' << e.prefix << ' ' << e.ready << ' ' << e.begin << ' ' << e.computed
            << ' ' << e.push_seq << ' ' << e.push_mark << ' ' << e.depth << ' ' << name(a.state)
            << ' ' << (ok ? a.low.value.str() : "0") << ' ' << (ok ? a.high.value.str() : "0")
            << ' ' << e.pop_seq << ' ' << e.pop_mark << ' ' << e.done;
        for (U j = 0; j < traces[i].count; ++j) {
            const auto& s = traces[i].steps[j];
            out << ' ' << s.mark << ' ' << s.mask << ' ' << s.wake << ' ' << name(s.state);
        }
        out << '\n';
    }
    out << "S " << peak << ' ' << sink.peak << '\n';
}
} // namespace hybrid25

int main(int argc, char**) {
    try {
        station18::check(argc == 1);
#ifdef _WIN32
        station18::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream out;
        hybrid25::run(out);
        station18::check(static_cast<bool>(out));
        std::cout << out.str() << std::flush;
        station18::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.25B request or worker failure\n";
        return 2;
    }
}
