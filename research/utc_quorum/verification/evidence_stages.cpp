// B14.11A. Ordered diagnostic previews from a finite, generated input pipe.
// No device, wall clock, publication or runtime authority.
#include <array>
#include <cstdint>
#include <iostream>
#include <limits>

namespace {
using U = std::uint64_t;
enum : U { Command=1, Report, Timer, Residue, Reset };
enum : U { Absent, Unique, Multiple, Reused };
enum : U { Unknown, Compatible, Excess, Deficit };
struct Item { U kind, log, seen, id, word, extra; };
struct Slot {
    U prior{}, latest{}, at{}, tsf{}, soc{};
    bool used{};
};
bool take(U& value) {
    std::cin >> std::ws;
    value=0;
    int len=0;
    for (int c=std::cin.peek();c>='0' && c<='9';c=std::cin.peek()) {
        const U digit=static_cast<U>(c-'0');
        if (++len>20 || value>(std::numeric_limits<U>::max()-digit)/10) return false;
        value=value*10+digit;
        std::cin.get();
    }
    return len!=0;
}

U compare(const Slot& s, const Item& r, U timer) {
    if (!s.at || r.log<=s.at || r.log-s.at>30000000 || r.word<=s.tsf || timer<=s.soc)
        return Unknown;
    const U dt=r.word-s.tsf, ds=timer-s.soc;
    if (dt>10000000 || ds<2 || ds>10000000) return Unknown;
    // Each product is below 1.01e19. Guard unsigned subtraction first.
    if (dt>26 && (dt-26)*1000000000000ULL > (ds+1)*1000039*1000200) return Excess;
    if ((dt+26)*1000000000000ULL < (ds-1)*1000037*999800) return Deficit;
    return Compatible;
}

class Stages {
    std::array<Slot,256> slots{};
    Item report{};
    U width, last{}, last_log{}, index{}, proximity{}, signal{}, timer{};
    bool companion{};
public:
    explicit Stages(U ms) : width(ms*10000) {}
    bool complete() const { return !report.log; }

    bool push(const Item& e) {
        if (!e.kind || e.kind>Reset || !e.log || e.log>e.seen || last>e.seen ||
            e.id>=slots.size() || (e.kind!=Timer && e.extra)) return false;
        last=e.seen;
        if (e.kind==Reset) {
            if (report.log || e.id || e.word) return false;
            slots.fill(Slot{});
            last_log=0;
            return true;
        }
        if (e.log<last_log) return false;
        last_log=e.log;
        auto& s=slots[e.id];
        if (e.kind==Command) {
            if (report.log || e.word!=4) return false;
            s.prior=s.latest; s.latest=e.log; s.used=false;
            return true;
        }
        if (e.kind==Report) {
            if (report.log) return false;
            report=e;
            ++index;
            proximity=Absent;
            signal=Unknown;
            if (s.latest && e.log-s.latest<=width)
                proximity=(s.prior && e.log-s.prior<=width) ? Multiple : (s.used? Reused: Unique);
        } else if (e.kind==Timer) {
            if (!report.log || companion || e.id) return false;
            timer=e.word;
            companion=true;
            signal=compare(slots[report.id],report,timer);
        } else {
            if (!companion || e.id!=report.id || ((report.word-timer)&0xffffffffULL)!=e.word)
                return false;
            // This is the only commit to candidate consumption and rate history.
            if (proximity!=Absent) s.used=true;
            if (proximity==Unique) {s.at=report.log; s.tsf=report.word; s.soc=timer;}
        }
        std::cout<<index<<' '<<e.kind<<' '<<proximity<<' '<<signal<<' '<<e.seen-report.log<<'\n';
        if (e.kind==Residue) { report={}; companion=false; }
        return true;
    }
};
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    U width{},count{};
    if (!take(width) || (width!=2 && width!=20 && width!=100) ||
        !take(count) || count==0 || count>100000) return 2;
    Stages state(width);
    for (U i=0;i<count;++i) {
        Item e{};
        if (!take(e.kind)||!take(e.log)||!take(e.seen)||!take(e.id)||
            !take(e.word)||!take(e.extra)||!state.push(e)) return 2;
    }
    std::cin>>std::ws;
    return state.complete() && std::cin.eof() && std::cout.flush() ? 0:2;
}
