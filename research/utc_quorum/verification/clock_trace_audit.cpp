// B14.8A. Local saved files only. Selected bytes travel on a private pipe.
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <map>
#include <string>
#include <string_view>

#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#include <evntrace.h>
#include <evntcons.h>
#endif

namespace {
using View = std::string_view;
using Count = std::uint64_t;
constexpr View labels[] = {
    "curr_qtime", "qtimer_ticks", "hwsch_global_usec", "pmm_global", "tqm_time",
    "curr_tsf1_time", "curr_tsf2_time", "tsf_1_offset", "tsf_2_offset", "calc_tsf",
    "wlan_vdev_tsf_report", "wlan_vdev_tsf_tstamp_action", "wlan_pdev_tsf_auto_report",
    "update_tsf_offsets", "tsf_alloc", "tsf_realloc", "tsf_free", "fwlog",
    "soc_timer:", "tsf_delay=", "tsf_id", "qtimer_low", "tqm_low", "tsf_fr:",
    "qtimer", "tsf1", "tsf2", "pmm_", "hwsch_", "tsf_offset", "tqm_", "tsf_sync"
};
constexpr View prefixes[] = {
    "WMI_VDEV_TSF_TSTAMP_ACTION_CMDID:", "OL: receive WMI_VDEV_TSF_REPORT_EVENTID",
    "OL: g_tsf:", "OL: set vdev-"
};
constexpr size_t entries = std::size(labels);
static_assert(entries <= 32);
unsigned fold(unsigned char c) {
    return c >= 'A' && c <= 'Z' ? c + 32u : c;
}

// Index on the first two characters. Search even across embedded NULs and
// both byte alignments, without interpreting a binary hit as a decoded field.
struct Markers {
    std::array<unsigned, 65536> starts{};
    std::array<bool, 256> first{};
    Markers() {
        for (size_t j = 0; j < entries; ++j) {
            const auto s = labels[j];
            first[fold(s[0])] = true;
            starts[fold(s[0]) * 256 + fold(s[1])] |= 1u << j;
        }
    }
    unsigned scan(View s) const {
        unsigned found = 0;
        for (size_t pos = 0; pos + 1 < s.size(); ++pos) {
            const unsigned c = fold(s[pos]);
            if (!first[c]) continue;
            const size_t step = s[pos + 1] == 0 ? 2 : 1;
            if (pos + step >= s.size()) continue;
            unsigned possible = starts[c * 256 + fold(s[pos + step])] & ~found;
            for (size_t j = 0; possible; ++j, possible >>= 1) {
                if (!(possible & 1)) continue;
                const View name = labels[j];
                if (name.size() * step > s.size() - pos) continue;
                size_t k = 0;
                for (; k < name.size(); ++k) {
                    const size_t i = pos + step * k;
                    if (fold(s[i]) != fold(name[k]) || (step == 2 && s[i + 1])) break;
                }
                if (k == name.size()) found |= 1u << j;
            }
        }
        return found;
    }
};
const Markers markers;
int family(bool target, unsigned id, unsigned version, View data) {
    if (target && id == 1 && version == 0) {
        for (int i = 0; i < 4; ++i)
            if (data.substr(0, prefixes[i].size()) == prefixes[i]) return i;
    }
    return -1;
}
int selftest() {
    for (size_t i = 0; i < entries; ++i) {
        const unsigned bit = 1u << i;
        std::string wide("X\0X", 3);
        for (const char ch : labels[i]) {
            wide += static_cast<char>(ch >= 'a' && ch <= 'z' ? ch - 32 : ch);
            wide += '\0';
        }
        if (!(markers.scan(wide) & bit) || !(markers.scan(labels[i]) & bit)) return 1;
        wide.pop_back();
        if (markers.scan(wide) & bit) return 1;
    }
    for (int i = 0; i < 4; ++i) {
        const View p = prefixes[i];
        if (family(true, 1, 0, p) != i || family(false, 1, 0, p) >= 0 ||
            family(true, 1, 1, p) >= 0 || family(true, 2, 0, p) >= 0 ||
            family(true, 1, 0, p.substr(0, p.size() - 1)) >= 0) return 1;
    }
    return markers.scan("") || markers.scan("cUrR_Qtime curr_qtime") != 1 ? 1 : 0;
}

#ifdef _WIN32
constexpr GUID wlan{0xbb6f5b93, 0x635c, 0x47be, {0x81,0x6f,0xe8,0x95,0xe7,0x70,0x64,0xa8}};
struct Key {
    GUID provider;
    unsigned id, version;
    bool operator<(const Key& b) const {
        const int n = std::memcmp(&provider, &b.provider, sizeof(GUID));
        return n ? n < 0 : (id == b.id ? version < b.version : id < b.id);
    }
};
struct Bucket {
    Count n = 0, bytes = 0, extended = 0, empty = 0;
    unsigned low = 65535, high = 0;
};
struct Audit {
    std::map<Key, Bucket> counts;
    std::array<Count, entries> hits{};
    Count events = 0, selected = 0, exported = 0;
    bool failed = false;
};
void hex(View s) {
    constexpr char digits[] = "0123456789abcdef";
    for (unsigned char c : s) std::cout << digits[c >> 4] << digits[c & 15];
}

void WINAPI record(PEVENT_RECORD e) noexcept {
    auto& a = *static_cast<Audit*>(e->UserContext);
    if (a.failed) return;
    try {
        const auto& h = e->EventHeader;
        const auto& d = h.EventDescriptor;
        const unsigned length = e->UserDataLength;
        if (++a.events > 60000000 || (length && !e->UserData)) {
            a.failed = true;
            return;
        }
        Bucket& b = a.counts[{h.ProviderId, d.Id, d.Version}];
        if (a.counts.size() > 4096) { a.failed = true; return; }
        ++b.n;
        b.low = std::min(b.low, length);
        b.high = std::max(b.high, length);
        b.bytes += length;
        b.empty += length == 0;
        b.extended += e->ExtendedDataCount != 0;
        const View bytes(length ? static_cast<const char*>(e->UserData) : "", length);
        const unsigned mask = markers.scan(bytes);
        if (mask) for (size_t j = 0; j < entries; ++j) a.hits[j] += (mask >> j) & 1u;
        const int k = family(IsEqualGUID(h.ProviderId, wlan), d.Id, d.Version, bytes);
        if (k < 0) return;
        a.exported += length;
        if (++a.selected > 50000 || a.exported > 8388608) { a.failed = true; return; }
        if (a.selected > 1) std::cout << ',';
        std::cout << '[' << k << ',' << h.TimeStamp.QuadPart << ',' << e->ExtendedDataCount << ",\"";
        hex(bytes);
        std::cout << "\"]";
    } catch (...) { a.failed = true; }
}
ULONG WINAPI buffer(PEVENT_TRACE_LOGFILEW log) {
    return static_cast<Audit*>(log->Context)->failed ? FALSE : TRUE;
}
bool local_file(wchar_t* path) {
    const std::wstring_view s(path);
    if (s.size() < 7 || s.substr(1, 2) != L":\\" || s.find(L':', 2) != s.npos ||
        s.substr(s.size() - 4) != L".etl" || s.find_first_of(L"/*?") != s.npos) return false;
    const wchar_t root[] = {s[0], L':', L'\\', 0};
    if (GetDriveTypeW(root) != DRIVE_FIXED) return false;
    WIN32_FILE_ATTRIBUTE_DATA f{};
    if (!GetFileAttributesExW(path, GetFileExInfoStandard, &f)) return false;
    return !(f.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) &&
        !f.nFileSizeHigh && f.nFileSizeLow && f.nFileSizeLow <= 2147483648u;
}
int audit(wchar_t* path) {
    if (!local_file(path)) return 2;
    Audit a;
    EVENT_TRACE_LOGFILEW log{};
    log.LogFileName = path;
    log.ProcessTraceMode = PROCESS_TRACE_MODE_EVENT_RECORD | PROCESS_TRACE_MODE_RAW_TIMESTAMP;
    log.EventRecordCallback = record;
    log.BufferCallback = buffer;
    log.Context = &a;
    TRACEHANDLE trace = OpenTraceW(&log);
    if (trace == INVALID_PROCESSTRACE_HANDLE) return 2;
    const auto header = log.LogfileHeader;
    std::cout << "{\"selected\":[";
    const auto status = ProcessTrace(&trace, 1, nullptr, nullptr);
    const auto closed = CloseTrace(trace);
    if (a.failed || status || closed || !a.events) return 2;
    std::cout << "],\"status\":[" << status << ',' << closed << "],\"header\":["
              << header.ReservedFlags << ',' << header.PerfFreq.QuadPart << ','
              << header.EventsLost << ',' << header.BuffersLost << "],\"events\":"
              << a.events << ",\"markers\":{";
    for (size_t j = 0; j < entries; ++j)
        std::cout << (j ? ",\"" : "\"") << labels[j] << "\":" << a.hits[j];
    std::cout << "},\"buckets\":[";
    bool first = true;
    for (const auto& [key, b] : a.counts) {
        std::cout << (first ? "[\"" : ",[\"");
        first = false;
        hex(View(reinterpret_cast<const char*>(&key.provider), sizeof(GUID)));
        std::cout << "\"," << key.id << ',' << key.version << ',' << b.n << ',' << b.bytes
                  << ',' << b.low << ',' << b.high << ',' << b.empty << ',' << b.extended << ']';
    }
    std::cout << "]}\n" << std::flush;
    return std::cout ? 0 : 2;
}
#endif
} // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
    if (argc != 2) return 2;
    if (std::wstring_view(argv[1]) == L"--self-test") return selftest();
    return audit(argv[1]);
}
#else
int main(int argc, char** argv) {
    return argc == 2 && View(argv[1]) == "--self-test" ? selftest() : 2;
}
#endif
