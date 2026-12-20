// B14.22B. Offline issue-time FIFO and a separate all-tick interval certificate.
#include "anchor18.hpp"
#include <memory>
#include <vector>

namespace label22 {
using station18::U;
using station18::Integer;
using station18::check;
using station18::max_tick;
using station18::ttl;
constexpr U us = 1000000, history_limit = 16;

struct Config {
    U start, end, lag, delay, radius, capacity;
};
struct Obs {
    U id, q, lo, hi, word, valid;
    U expiry() const { return lo + ttl; }
    bool timely() const { return valid && q < expiry(); }
};
struct Input {
    bool measure;
    Config config;
    std::vector<Obs> rows;
    std::vector<U> targets;
};

enum class Status : U { tail = 1, unsupported, unverified, contradiction, wide, ok, overload };
const char* name(Status s) {
    static constexpr const char* names[] = {
        "", "tail", "unsupported", "unverified", "contradiction", "wide", "ok", "overload"
    };
    return names[static_cast<U>(s)];
}

// Only the benchmark checksum uses modulo 2^64. The comparison and all
// rendered endpoints always use the signed, checked B14.18 integer.
struct Edge {
    Integer value{};
    U residue = 0, id = 0;
};
Edge edge(const Obs& p, U x, bool upper) {
    const U t = upper ? p.lo : p.hi;
    const bool forward = x >= t;
    const U age = forward ? x - t : t - x;
    check(age <= ttl);
    const U distance = age * (forward == upper ? 100020 : 99980);
    const U plus = (upper ? 26 * us : 0) + (forward ? distance : 0);
    const U minus = (upper ? 0 : 25 * us) + (forward ? 0 : distance);
    return {Integer(p.word) * us + Integer(plus) + -Integer(minus),
            p.word * us + plus - minus, p.id};
}
struct Answer {
    Status state;
    Edge low{}, high{};
    bool same(const Answer& b) const {
        return state == b.state && low.id == b.low.id && high.id == b.high.id;
    }
};
Answer project(const Obs* data, U n, U x, U radius) {
    if (!n) return {Status::unverified};
    check(n <= history_limit);
    Answer z{Status::ok};
    for (U i = 0; i < n; ++i) {
        const auto lo = edge(data[i], x, false), hi = edge(data[i], x, true);
        if (!i || z.low.value < lo.value) z.low = lo;
        if (!i || hi.value < z.high.value) z.high = hi;
    }
    if (z.high.value < z.low.value) z.state = Status::contradiction;
    else if (!(z.high.value < z.low.value + Integer((2 * radius - 1) * us)))
        z.state = Status::wide;
    return z;
}

// Backdated support (H, possibly earlier than first Q) is only for the
// retrospective certificate. Process one epoch and its issue-time transitions.
class Certificate {
    std::ostream& out;
    const Config& cfg;
    U cursor, count = 0;
    U shift(U t) const { return t < cfg.lag ? 0 : t - cfg.lag; }
    void emit(U stop, U first, U last, const Answer& a, const Answer& b) {
        check(cursor < stop && ++count <= 200000 && a.same(b));
        out << "P " << cursor << ' ' << stop << ' ' << name(a.state) << ' '
            << first << ' ' << last << ' ' << a.low.id << ' ' << a.high.id
            << ' ' << a.low.value.str() << ' ' << a.high.value.str()
            << ' ' << b.low.value.str() << ' ' << b.high.value.str() << '\n';
        cursor = stop;
    }
    void empty(U stop, Status state) {
        if (cursor < stop) emit(stop, 0, 0, {state}, {state});
    }
    void pieces(const Obs* p, U n, U stop) {
        if (!n) return empty(stop, Status::unverified);
        while (cursor < stop) {
            U cut = stop;
            for (U i = 0; i < n; ++i) {
                if (p[i].lo > cursor) cut = std::min(cut, p[i].lo);
                if (p[i].hi > cursor) cut = std::min(cut, p[i].hi);
            }
            // On this side of every kink, holding both winners (oldest
            // wins ties) and a given width class is an intersection of
            // affine half-spaces. Its truth from cursor is a prefix.
            const auto a = project(p, n, cursor, cfg.radius);
            auto b = project(p, n, cut - 1, cfg.radius);
            if (!a.same(b)) {
                U left = cursor, right = cut - 1;
                while (right - left > 1) {
                    const U mid = left + (right - left) / 2;
                    if (a.same(project(p, n, mid, cfg.radius))) left = mid;
                    else right = mid;
                }
                cut = right;
                b = project(p, n, left, cfg.radius);
            }
            emit(cut, p[0].id, p[n - 1].id, a, b);
        }
    }
    void epoch(const Obs* p, U n, U previous_stop, U stop) {
        const U start = std::max(previous_stop, p[0].hi), limit = shift(stop);
        if (start >= limit) return;
        empty(start, Status::unsupported);
        U i = 0, k = 0;
        while (cursor < limit) {
            const U due = cursor + cfg.lag;
            while (i < n && p[i].expiry() <= due) ++i;
            k = std::max(i, k);
            while (k < n && p[k].q + cfg.delay < due) ++k;
            U next = stop;
            if (i < n) next = std::min(next, p[i].expiry());
            if (k < n) next = std::min(next, p[k].q + cfg.delay + 1);
            check(next > due);
            pieces(p + i, k - i, shift(next));
        }
    }
public:
    Certificate(std::ostream& output, const Config& c) : out(output), cfg(c), cursor(c.start) {}
    void run(const std::vector<Obs>& rows) {
        U previous_stop = cfg.start;
        for (std::size_t j = 0; j < rows.size();) {
            if (!rows[j].timely()) { ++j; continue; }
            const auto i = j++;
            while (j < rows.size() && rows[j].timely() && rows[j].q < rows[j - 1].expiry()) ++j;
            const U stop = std::min(rows[j - 1].expiry(), j < rows.size() ? rows[j].q : cfg.end);
            epoch(&rows[i], j - i, previous_stop, stop);
            previous_stop = stop;
        }
        empty(shift(cfg.end), Status::unsupported);
        empty(cfg.end, Status::tail);
        check(cursor == cfg.end);
    }
};

// The application sees one receipt at a time. No epoch stop or future
// receipt is provided. The window includes unverified pending observations.
struct Evidence {
    std::array<Obs, history_limit> data{};
    U size = 0, first = 0, prior_stop = 0;
    void expire(U now) {
        U i = 0;
        while (i < size && data[i].expiry() <= now) ++i;
        if (!i) return;
        if (i == size) prior_stop = data[size - 1].expiry();
        for (U k = i; k < size; ++k) data[k - i] = data[k];
        size -= i;
    }
    void receive(const Obs& p) {
        expire(p.q);
        if (!p.timely()) {
            if (size) prior_stop = p.q;
            size = 0;
            return;
        }
        if (!size) first = std::max(prior_stop, p.hi);
        check(size < data.size());
        data[size++] = p;
    }
    Answer issue(U x, U due, const Config& cfg) {
        expire(due);
        if (!size || x < first) return {Status::unsupported};
        U n = 0;
        while (n < size && data[n].q + cfg.delay < due) ++n;
        return project(data.data(), n, x, cfg.radius);
    }
};
struct Slot { U id, x; };
struct Sink {
    std::ostream* output;
    U accepted = 0, overload = 0, ok = 0, checksum = 0;
    void put(Slot s, const Answer& answer) {
        const bool grant = answer.state == Status::ok;
        const bool reject = answer.state == Status::overload;
        if (grant) ++ok;
        if (reject) ++overload;
        else ++accepted;
        if (output) {
            auto& out = *output;
            if (reject) out << "R " << s.id << ' ' << s.x << '\n';
            else {
                out << "E " << s.id << ' ' << s.x << ' ' << name(answer.state) << ' ';
                if (grant) out << answer.low.value.str() << ' ' << answer.high.value.str();
                else out << "0 0";
                out << '\n';
            }
        }
        for (U word : {s.id, s.x, static_cast<U>(answer.state),
                       grant ? answer.low.residue : U{0}, grant ? answer.high.residue : U{0}})
            checksum = checksum * 1000003 + word;
    }
};
struct Queue {
    Config cfg;
    Slot* slots;
    Evidence evidence{};
    U head = 0, depth = 0, peak = 0;
    void push(Slot s, Sink& sink) {
        if (depth == cfg.capacity) return sink.put(s, {Status::overload});
        slots[(head + depth) % cfg.capacity] = s;
        ++depth;
        peak = std::max(peak, depth);
    }
    U due() const { return slots[head].x + cfg.lag; }
    void release(Sink& sink) {
        const Slot s = slots[head];
        const U d = due();
        if (d >= cfg.end) sink.put(s, {Status::tail});
        else sink.put(s, evidence.issue(s.x, d, cfg));
        head = (head + 1) % cfg.capacity;
        --depth;
    }
};

// Replay feeder alone sees the schedules. Feed all Q <= D (including
// revocations) before issuing, and visible due results before admission.
void replay(Queue& queue, const Input& input, Sink& sink) {
    std::size_t i = 0;
    const auto drain = [&](U now) {
        while (queue.depth && queue.due() <= now) {
            const U due = queue.due();
            if (due < queue.cfg.end) {
                while (i < input.rows.size() && input.rows[i].q <= due)
                    queue.evidence.receive(input.rows[i++]);
            }
            queue.release(sink);
        }
    };
    U id = 0;
    for (U x : input.targets) {
        drain(x);
        queue.push({++id, x}, sink);
    }
    // Dispatch in-session issues at their own due ticks. At close each
    // remaining slot receives a tail disposition, never a late label.
    drain(max_tick);
    check(!queue.depth && sink.accepted + sink.overload == id);
}

template<std::size_t N>
std::array<U, N> line(bool* benchmark = nullptr) {
    std::array<char, 200> buf{};
    check(static_cast<bool>(std::cin.getline(buf.data(), buf.size())) && !std::cin.eof());
    std::string_view rest(buf.data(), static_cast<std::size_t>(std::cin.gcount()) - 1);
    if (benchmark) {
        const auto tag = rest.substr(0, 4);
        check(tag == "L22 " || tag == "B22 ");
        *benchmark = tag == "B22 ";
        rest.remove_prefix(4);
    }
    std::array<U, N> values{};
    for (std::size_t k = 0; k < N; ++k) {
        const auto pos = rest.find(' ');
        check((pos == rest.npos) == (k + 1 == N));
        const auto token = rest.substr(0, pos);
        check(!token.empty() && (token.size() == 1 || token.front() != '0'));
        const auto end = token.data() + token.size();
        const auto result = std::from_chars(token.data(), end, values[k]);
        check(result.ec == std::errc{} && result.ptr == end);
        if (pos != rest.npos) rest.remove_prefix(pos + 1);
    }
    return values;
}
Input parse() {
    Input input{};
    const auto [start, end, n, lag, delay, radius, capacity, m] = line<8>(&input.measure);
    check(start < end && lag <= ttl && delay <= ttl && end <= max_tick - std::max(lag, delay + 1));
    check(n && n <= 10000 && m <= 100000 && radius && radius <= 1000000 && capacity && capacity <= 65536);
    check(!input.measure || m);
    input.config = {start, end, lag, delay, radius, capacity};
    Evidence validate;
    bool seen = false, reset = false;
    U last = 0, fence = 0;
    for (U i = 1; i <= n; ++i) {
        const auto [q, lo, hi, word, valid] = line<5>();
        check(start <= q && q < end && (i == 1 || input.rows.back().q < q));
        check(valid <= 1);
        if (valid) {
            check(start <= lo && lo <= hi && hi <= q && lo <= max_tick - ttl);
            check(!seen || last < lo);
            // The direct wire must also respect the archive's reset boundary.
            check(!reset || fence < lo);
            seen = true;
            last = hi;
        } else check(!lo && !hi && !word);
        input.rows.push_back({i, q, lo, hi, word, valid});
        if (!input.rows.back().timely()) { reset = true; fence = q; }
        validate.receive(input.rows.back());
    }
    for (U i = 0; i < m; ++i) {
        const U x = line<1>()[0];
        check(start <= x && x < end && (!i || input.targets.back() <= x));
        input.targets.push_back(x);
    }
    check(std::cin.peek() == std::char_traits<char>::eof() && !std::cin.bad());
    return input;
}
void run(std::ostream& out) {
    const auto input = parse();
    const Config cfg = input.config;
    auto slots = std::make_unique<Slot[]>(cfg.capacity);
    Queue queue{cfg, slots.get()};
    Sink sink{input.measure ? nullptr : &out};
    if (!input.measure) {
        Certificate(out, cfg).run(input.rows);
        replay(queue, input, sink);
        out << "S " << sink.accepted << ' ' << sink.overload << ' ' << queue.peak << '\n';
    } else {
        using Clock = std::chrono::steady_clock;
        const auto start = Clock::now();
        replay(queue, input, sink);
        const auto duration = std::chrono::ceil<std::chrono::nanoseconds>(Clock::now() - start);
        check(duration.count() > 0);
        out << "B " << duration.count() << ' ' << sink.accepted << ' ' << sink.overload << ' '
            << queue.peak << ' ' << sink.ok << ' ' << sink.checksum << ' ' << sizeof(Slot)
            << ' ' << cfg.capacity * sizeof(Slot) << ' ' << sizeof(Queue) << '\n';
    }
}
} // namespace label22

int main(int argc, char**) {
    try {
        label22::check(argc == 1);
#ifdef _WIN32
        label22::check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream out;
        label22::run(out);
        label22::check(static_cast<bool>(out));
        std::cout << out.str() << std::flush;
        label22::check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.22B request or unavailable result\n";
        return 2;
    }
}
