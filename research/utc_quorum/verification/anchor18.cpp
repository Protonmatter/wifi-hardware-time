// B14.18A. Isolated C++17 replay of already joined station observations.
#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <cstdint>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace station18 {
using U = std::uint64_t;
using Clock = std::chrono::steady_clock;
constexpr U max_tick = INT64_MAX;
constexpr U ttl = 30000000, ppm = 1000000, denom = 4999999800ULL;
constexpr U tick = 100000 * denom, scale = ppm * denom, growth = tick * 200;
constexpr std::size_t capacity = 16;
struct Invalid {};
void check(bool ok) { if (!ok) throw Invalid{}; }

U later(U q, U delta) {
    check(q <= max_tick && delta <= max_tick - q);
    return q + delta;
}

// Six little-endian base-10^9 digits. The largest individual scaled absolute
// endpoint needs 41 decimal places. Check every carry even for intermediates.
// Positive infinity labels missing graph edges and never enters a projection.
class Integer {
    static constexpr U base = 1000000000;
    std::array<std::uint32_t, 6> digits{};
    int sign = 0;

    int compare_size(const Integer& other) const {
        for (auto i = digits.size(); i-- > 0;) {
            if (digits[i] != other.digits[i]) return digits[i] < other.digits[i] ? -1 : 1;
        }
        return 0;
    }

public:
    Integer() = default;
    explicit Integer(U v) : sign(v ? 1 : 0) {
        for (auto& d : digits) {
            d = static_cast<std::uint32_t>(v % base);
            v /= base;
        }
    }
    static Integer infinity() { Integer x; x.sign = 2; return x; }
    bool finite() const { return sign != 2; }

    bool operator<(const Integer& b) const {
        return sign == b.sign ? finite() && sign * compare_size(b) < 0 : sign < b.sign;
    }

    Integer operator-() const {
        check(finite());
        auto v = *this;
        v.sign = -sign;
        return v;
    }

    Integer operator+(const Integer& b) const {
        if (!finite() || !b.finite()) return infinity();
        if (!sign) return b;
        if (!b.sign) return *this;
        if (sign == b.sign) {
            auto out = *this;
            std::uint32_t carry = 0;
            for (std::size_t i = 0; i < digits.size(); ++i) {
                const auto v = digits[i] + b.digits[i] + carry;
                carry = v >= base;
                out.digits[i] = static_cast<std::uint32_t>(carry ? v - base : v);
            }
            check(!carry);
            return out;
        }
        const int order = compare_size(b);
        if (!order) return {};
        auto out = order > 0 ? *this : b;
        const auto& small = order > 0 ? b : *this;
        std::uint32_t borrow = 0;
        for (std::size_t i = 0; i < digits.size(); ++i) {
            const auto sub = small.digits[i] + borrow;
            borrow = out.digits[i] < sub;
            out.digits[i] = static_cast<std::uint32_t>(out.digits[i] + borrow * base - sub);
        }
        check(!borrow);
        return out;
    }

    Integer operator*(U factor) const {
        check(finite());
        Integer out;
        if (!factor || !sign) return out;
        out.sign = sign;
        for (std::size_t j = 0; factor; ++j, factor /= base) {
            const U digit = factor % base;
            if (!digit) continue;
            U carry = 0;
            for (std::size_t i = 0; i < digits.size(); ++i) {
                if (i + j >= digits.size()) {
                    check(!carry && !digits[i]);
                    continue;
                }
                auto& d = out.digits[i + j];
                // (base-1)^2 + 2*(base-1) < 10^18
                const U v = digits[i] * digit + d + carry;
                d = static_cast<std::uint32_t>(v % base);
                carry = v / base;
            }
            check(!carry);
        }
        return out;
    }

    std::string str() const {
        check(finite());
        if (!sign) return "0";
        std::string s;
        for (auto i = digits.size(); i-- > 0;) {
            if (s.empty() && !digits[i]) continue;
            auto part = std::to_string(digits[i]);
            if (!s.empty()) s.append(9 - part.size(), '0');
            s += part;
        }
        return sign < 0 ? "-" + s : s;
    }
};

struct Row {
    U id, q, lo, hi, tsf, soc, delay;
    bool revoke() const { return !(lo || hi || tsf || soc); }
    U expiry() const { return later(lo, ttl); }
};
struct Law {
    U mode, jump;
};
struct Band {
    Integer low, high;
    Band at(U delta) const {
        return {low + Integer(tick) * (ppm - 200) * delta,
                high + Integer(tick) * (ppm + 200) * delta};
    }
    U crossing(U limit, bool guard, U length) const {
        const Integer width = high + -low;
        const Integer cap = Integer(2 * limit - guard) * ppm * scale;
        U left = 0, right = length;
        while (left < right) {
            const U mid = left + (right - left) / 2;
            if (width + Integer(2 * growth) * mid < cap) left = mid + 1;
            else right = mid;
        }
        return left;
    }
};

// Distances from maxima of t-a*C to minima of t-b*C, plus host origin.
// Use the two new instants as transient vertices (joint_fit.Fit). Host-only
// omits SoC edges entirely instead of using an arbitrary large slack.
class Fit {
    using Matrix = std::array<std::array<Integer, 3>, 3>;
    Matrix dist{};
    Row last{};

public:
    Fit() {
        for (auto& row : dist) row.fill(Integer::infinity());
        dist[0][0] = {};
    }
    bool advance(const Row& p, Law law) {
        if (last.id && (p.lo <= last.hi || p.tsf <= last.tsf || p.soc <= last.soc))
            return false;
        const Integer low = -Integer(p.lo) * tick, high = Integer(p.hi) * tick;
        constexpr U a[] = {4999000000000000ULL, 1000037 * denom};
        constexpr U b[] = {5001000000000000ULL, 1000039 * denom};
        const U slack[] = {law.jump + 1, law.mode == 2 ? 7ULL : 1ULL};
        const U word[] = {p.tsf, p.soc};
        Integer e[2], f[2], back[2], forward[2];
        std::array<std::array<Integer, 5>, 5> m{};
        for (auto& row : m) row.fill(Integer::infinity());
        for (std::size_t i = 0; i < 3; ++i)
            std::copy_n(dist[i].begin(), 3, m[i].begin());
        const std::size_t ports = law.mode ? 2 : 1;
        for (std::size_t i = 0; i < ports; ++i) {
            e[i] = Integer(a[i]) * word[i];
            f[i] = -Integer(b[i]) * word[i];
            back[i] = Integer(a[i]) * slack[i] + -e[i];
            forward[i] = Integer(b[i]) * slack[i] + -f[i];
            for (std::size_t j = 0; j < 3; ++j)
                m[i+3][j] = std::min(low + dist[0][j], back[i] + dist[i+1][j]);
        }
        for (auto& row : m)
            for (std::size_t i = 0; i < ports; ++i)
                row[i+3] = std::min(row[0] + high, row[i+1] + forward[i]);
        for (std::size_t i = 0; i < ports; ++i) {
            m[i+1][i+3] = std::min(m[i+1][i+3], e[i]);
            m[i+3][i+1] = std::min(m[i+3][i+1], f[i]);
        }
        if (ports == 2) {
            const auto skew = Integer(law.mode == 3 ? 10000000 : 0) * denom;
            m[3][4] = std::min(m[3][4], skew);
            m[4][3] = std::min(m[4][3], skew);
        }
        if (m[3][3] < Integer{} || m[4][4] < Integer{} || m[3][4] + m[4][3] < Integer{})
            return false;
        for (std::size_t k = 3; k < 3 + ports; ++k) {
            m[k][k] = {};
            for (auto& row : m) {
                const auto step = row[k];
                for (std::size_t j = 0; j < 3 + ports; ++j)
                    row[j] = std::min(row[j], step + m[k][j]);
            }
        }
        if (m[0][0] < Integer{}) return false;
        for (std::size_t i = 0; i < 3; ++i)
            std::copy_n(m[i].begin(), 3, dist[i].begin());
        last = p;
        return true;
    }
    Band bound(U q, Law law) const {
        check(last.id && last.hi <= q);
        const Integer t = Integer(q) * tick;
        const Band result{(t + -dist[0][1]) * (ppm - 200) + -Integer(law.jump) * ppm * scale,
                          (t + dist[1][0]) * (ppm + 200) + Integer(law.jump + 1) * ppm * scale};
        check(!(result.high < result.low));
        return result;
    }
};

// Never project through the prefix fit. It is only a consistency check.
// Every planned expiry removes one original bracket and refits the suffix.
struct History {
    Fit prefix;
    std::array<Row, capacity> active{};
    std::size_t size = 0;
};
struct Plan {
    History next;
    std::array<Band, capacity> bands{};
    bool feasible = true;
    U ns = 0, ready = 0;

    void prepare(const History& old, const Row& p, Law law) {
        if (p.revoke() || p.q >= p.expiry()) return;
        next.prefix = old.prefix;
        for (std::size_t i = 0; i < old.size; ++i)
            if (old.active[i].expiry() > p.q) next.active[next.size++] = old.active[i];
        check(next.size < capacity);
        next.active[next.size++] = p;
        feasible = next.prefix.advance(p, law);
        if (!feasible) return;
        U start = p.q;
        for (std::size_t i = 0; i < next.size; ++i) {
            Fit recent;
            for (std::size_t j = i; j < next.size; ++j)
                check(recent.advance(next.active[j], law));
            bands[i] = recent.bound(start, law);
            start = next.active[i].expiry();
        }
    }
};

// The next receipt only terminates an exposure. Its observation never enters
// the pending fit. Ties discard the pending completion, including its prefix.
bool close_window(const Row& p, const Plan& plan, U cut, std::ostream& out) {
    const auto& h = plan.next;
    std::size_t pieces = 0;
    const bool admit = h.size && plan.ready < std::min(cut, p.expiry());
    if (admit) {
        check(plan.feasible);
        for (std::size_t i = 0; i < h.size; ++i) {
            if (plan.ready < h.active[i].expiry()) ++pieces;
            if (cut <= h.active[i].expiry()) break;
        }
    }
    out << "R " << p.id << ' ' << plan.ns << ' ' << plan.ready << ' ' << pieces << '\n';
    U start = p.q;
    for (std::size_t i = 0; i < h.size && pieces; ++i) {
        const U left = std::max(start, plan.ready);
        const U right = std::min(h.active[i].expiry(), cut);
        if (left < right) {
            const auto band = plan.bands[i].at(left - start);
            out << "P " << left << ' ' << right << ' ' << band.low.str() << ' '
                << band.high.str() << ' ' << h.size - i;
            for (std::size_t j = i; j < h.size; ++j) out << ' ' << h.active[j].id;
            for (U cap : {100, 250, 500})
                for (bool guard : {false, true})
                    out << ' ' << band.crossing(cap, guard, right - left);
            out << '\n';
            --pieces;
        }
        start = right;
    }
    check(!pieces);
    return admit;
}

// Exact bounded ASCII records. The Windows CRT in text mode would otherwise
// allow a control-Z to hide malformed trailing input.
template<std::size_t N>
std::array<U, N> record() {
    std::array<char, 192> line{};
    check(static_cast<bool>(std::cin.getline(line.data(), line.size())));
    auto len = static_cast<std::size_t>(std::cin.gcount());
    if (!std::cin.eof()) --len;
    std::string_view rest(line.data(), len);
    if (!rest.empty() && rest.back() == '\r') rest.remove_suffix(1);
    std::array<U, N> fields{};
    for (std::size_t i = 0; i < N; ++i) {
        const auto split = rest.find(' ');
        check((split == rest.npos) == (i + 1 == N));
        const auto token = rest.substr(0, split);
        if (i == 5 && token == "-1") fields[i] = UINT64_MAX;
        else {
            check(!token.empty() && (token.size() == 1 || token.front() != '0'));
            const auto end = token.data() + token.size();
            const auto parsed = std::from_chars(token.data(), end, fields[i]);
            check(parsed.ec == std::errc{} && parsed.ptr == end);
            if (i == 5) check(fields[i] <= max_tick);
        }
        if (split != rest.npos) rest.remove_prefix(split + 1);
    }
    return fields;
}

void run(std::ostream& out) {
    const auto [count, start, end, mode, jump] = record<5>();
    check(count && count <= 10000 && start < end && end <= max_tick);
    check(mode <= 3 && (jump == 25 || (mode == 1 && jump == 0)));
    History state;
    Row prior{};
    Plan pending;
    U last_hi = 0, epoch_cut = start;
    bool have_hi = false;
    for (U id = 1; id <= count; ++id) {
        const auto f = record<6>();
        const Row p{id, f[0], f[1], f[2], f[3], f[4], f[5]};
        const bool measure = p.delay == UINT64_MAX;
        const bool admit = prior.id && close_window(prior, pending, p.q, out);
        const auto mark = Clock::now();
        const U begin = measure ? std::max(p.q, pending.ready) : p.q;
        if (prior.id) check(prior.q < p.q && (prior.delay == UINT64_MAX) == measure);
        check(start <= p.q && p.q < end);
        // Epoch boundaries depend on raw timely receipts. A superseded
        // completion may bridge an epoch but contributes no fit constraint.
        if (admit) state = pending.next;
        if (p.revoke() || p.q >= epoch_cut) state = {};
        if (p.revoke()) epoch_cut = p.q;
        else {
            check(start <= p.lo && p.lo <= p.hi && p.hi <= p.q);
            check(!have_hi || last_hi < p.lo);
            have_hi = true;
            last_hi = p.hi;
            epoch_cut = p.expiry();
            if (p.q >= epoch_cut) state = {};
        }
        pending = {};
        pending.prepare(state, p, {mode, jump});
        const auto elapsed = Clock::now() - mark;
        U delay = p.delay;
        if (measure) {
            const auto ns = std::chrono::ceil<std::chrono::nanoseconds>(elapsed).count();
            check(ns >= 0);
            pending.ns = static_cast<U>(ns);
            delay = pending.ns / 100 + (pending.ns % 100 != 0) + 1;
        }
        pending.ready = later(begin, delay);
        prior = p;
    }
    check(std::cin.peek() == std::char_traits<char>::eof() && !std::cin.bad());
    close_window(prior, pending, end, out);
}
} // namespace

int main(int argc, char**) {
    using namespace station18;
    try {
        check(argc == 1);
#ifdef _WIN32
        check(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        std::ostringstream output;
        run(output);
        check(static_cast<bool>(output));
        std::cout << output.str() << std::flush;
        check(static_cast<bool>(std::cout));
        return 0;
    } catch (...) {
        std::cerr << "Invalid B14.18A replay or unavailable result\n";
        return 2;
    }
}
