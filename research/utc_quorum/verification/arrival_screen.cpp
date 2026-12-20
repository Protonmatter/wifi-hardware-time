// B14.10A. Isolated prefix classifier. No clock read or publication API.
#include <array>
#include <cstdint>
#include <iostream>
#include <limits>
#include <chrono>
#include <string_view>
#include <vector>

namespace {
using U = std::uint64_t;
struct Record { U kind, at, received, iface, value, companion; };
struct Decision { U index, proximity, residual, elapsed; };
enum : U { Command=1, Report, Soc, Delay, Reset };
enum : U { None, Near, Multiple, Reused };
enum : U { Unknown, Compatible, High, Low };
struct Context {
    U previous{}, latest{};
    bool consumed{};
    U anchor{}, tsf{}, soc{};
};

// The largest product is below 1.01e19 and fits unsigned 64-bit.
// Increment checks precede multiplication and protect subtraction.
U relation(const Context& c, const Record& r, U soc) {
    if (!c.anchor || r.at <= c.anchor || r.at-c.anchor > 30000000 ||
        soc <= c.soc || r.value <= c.tsf) return Unknown;
    const U t=r.value-c.tsf, s=soc-c.soc;
    if (s<=1 || t>10000000 || s>10000000) return Unknown;
    if (t>26 && (t-26)*1000000000000ULL > (s+1)*1000039*1000200) return High;
    if ((t+26)*1000000000000ULL < (s-1)*1000037*999800) return Low;
    return Compatible;
}

class Screen {
    std::array<Context,256> state{};
    Record r{};
    U width, last{}, log{}, soc{}, index{};
    bool timer{};
public:
    explicit Screen(U ms) : width(ms*10000) {}
    bool complete() const {return r.at==0;}
    // false terminates this stream, never resume a malformed group.
    bool push(const Record& e, Decision& d) {
        d={};
        if (e.kind<Command || e.kind>Reset || e.iface>=state.size() || !e.at ||
            e.at>e.received || e.received<last || (e.kind!=Soc && e.companion)) return false;
        last=e.received;
        if (e.kind==Reset) {
            if (e.iface || e.value || r.at) return false;
            state.fill(Context{});
            log=soc=0; r={}; timer=false;
            return true;
        }
        if (e.at<log) return false;
        log=e.at;
        auto& c=state[e.iface];
        if (e.kind==Command) {
            if (e.value!=4 || r.at) return false;
            c.previous=c.latest; c.latest=e.at; c.consumed=false;
        } else if (e.kind==Report) {
            if (r.at) return false;
            r=e;
        } else if (e.kind==Soc) {
            if (!r.at || timer || e.iface) return false;
            timer=true; soc=e.value;
        } else {
            if (!timer || r.iface!=e.iface || ((r.value-soc)&0xffffffffULL)!=e.value) return false;
            U mark=None;
            if (c.latest && r.at-c.latest<=width) {
                mark=(c.previous && r.at-c.previous<=width) ? Multiple :
                     (c.consumed ? Reused : Near);
                c.consumed=true;
            }
            d={++index,mark,relation(c,r,soc),e.received-r.at};
            if (mark==Near) { c.anchor=r.at; c.tsf=r.value; c.soc=soc; }
            r={}; timer=false;
        }
        return true;
    }
};

bool word(U& v) {
    std::cin >> std::ws;
    v=0;
    unsigned length=0;
    for (int c=std::cin.peek(); c>='0' && c<='9'; c=std::cin.peek()) {
        const U digit=static_cast<U>(c-'0');
        if (++length>20 || v>(std::numeric_limits<U>::max()-digit)/10) return false;
        std::cin.get();
        v=v*10+digit;
    }
    return length!=0;
}
}

int main(int argc, char** argv) {
    const bool benchmark=argc==2 && std::string_view(argv[1])=="--active-batch";
    if (argc!=1 && !benchmark) return 2;
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    U ms{}, count{};
    if (!word(ms) || (ms!=2 && ms!=20 && ms!=100) || !word(count) ||
        count==0 || count>100000) return 2;
    Screen screen(ms);
    std::vector<Record> input;
    if (benchmark && (ms!=20 || count>2000)) return 2;
    for (U i=0;i<count;++i) {
        Record e{};
        Decision d{};
        if (!word(e.kind)||!word(e.at)||!word(e.received)||!word(e.iface)||
            !word(e.value)||!word(e.companion)) return 2;
        if (benchmark) {input.push_back(e); continue;}
        if (!screen.push(e,d)) return 2;
        if (d.index)
            std::cout<<d.index<<' '<<d.proximity<<' '<<d.residual<<' '<<d.elapsed<<'\n';
    }
    std::cin>>std::ws;
    if (!screen.complete() || !std::cin.eof()) return 2;
    if (benchmark) {
        auto run=[&](U& sum) {
            Screen s(ms);
            for (const auto& e:input) {
                Decision d{};
                if (!s.push(e,d)) return false;
                if (d.index) sum+=d.index+3*d.proximity+7*d.residual+d.elapsed;
            }
            return s.complete();
        };
        U warm{},checksum{};
        if (!run(warm)) return 2;
        using Clock=std::chrono::steady_clock;
        const auto begin=Clock::now();
        for (int i=0;i<64;++i) if (!run(checksum)) return 2;
        const auto duration=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-begin);
        if (checksum!=warm*64) return 1;
        std::cout<<duration.count()<<' '<<checksum<<'\n';
    }
    return std::cout.flush() ? 0 : 2;
}
