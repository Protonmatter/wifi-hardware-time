// B14.15A. Aggregate marker counts only, using a saved ETL in file mode.
#include <array>
#include <cstdint>
#include <iostream>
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
constexpr View labels[] = {
    "soc_timer:", "tsf_delay=", "qtimer", "qtime", "soc_timer", "soc_time",
    "q_timer", "qmaster", "qslave", "mac_timer", "audio_sync", "time_sync",
    "timesync", "tsf_sync", "tsf_capture", "capture_tsf", "tbtt_qtime",
    "global_timestamp", "rx_timestamp", "tx_timestamp", "hw_timestamp",
    "hardware_timestamp", "cross_timestamp", "crosstimestamp", "mgmt_rx_reo",
    "tsf_id", "timestamp1", "timestamp2", "soc_before", "soc_after",
    "qtime_before", "qtime_after"
};
constexpr size_t n = std::size(labels);
static_assert(n == 32);
unsigned fold(unsigned char c) {
    return c >= 'A' && c <= 'Z' ? c + 32u : c;
}
struct Search {
    std::array<unsigned, 256> first{};
    Search() {
        for (size_t j = 0; j < n; ++j) first[fold(labels[j][0])] |= 1u << j;
    }
    // Non-overlapping spelling of the fixed labels. A hit can also be
    // a prefix of another label (qtime/qtimer). No field decoding here.
    std::array<unsigned, n> count(View data) const {
        std::array<unsigned, n> result{};
        for (size_t i = 0; i + 1 < data.size(); ++i) {
            auto bits = first[fold(data[i])];
            if (!bits) continue;
            const size_t step = data[i+1] ? 1 : 2;
            if (step >= data.size() - i) continue;
            for (size_t j = 0; bits; ++j, bits >>= 1) {
                if (!(bits & 1u)) continue;
                const auto name = labels[j];
                if (name.size()*step > data.size()-i) continue;
                size_t k = 0;
                for (; k < name.size(); ++k) {
                    const size_t pos = i + step*k;
                    if (fold(data[pos]) != fold(name[k]) ||
                        (step == 2 && data[pos+1] != 0)) break;
                }
                if (k == name.size()) ++result[j];
            }
        }
        return result;
    }
};
const Search search;

struct Totals {
    std::uint64_t events{};
    std::array<std::uint64_t, n> hits{};
    std::uint64_t repeat_qtime{}, repeat_soc{}, together{}, context{};
    bool failed{};
    void add(View s) {
        const auto v = search.count(s);
        ++events;
        for (size_t j = 0; j < n; ++j) hits[j] += v[j] != 0;
        repeat_qtime += v[3] > 1;
        repeat_soc += v[4] > 1;
        together += v[3] && v[4];
    }
};

int selftest() {
    for (size_t j = 0; j < n; ++j) {
        std::string wide;
        for (const char c : labels[j]) {
            wide.push_back(c);
            wide.push_back(0);
        }
        if (search.count(labels[j])[j] != 1 || search.count(wide)[j] != 1 ||
            search.count("!" + wide)[j] != 1 ||
            search.count(View(wide).substr(0,wide.size()-1))[j]) return 1;
    }
    Totals a;
    a.add("SOC_TIMER: qtime QtIme");
    a.add("soc_timer SOC_TIMER");
    if (a.together != 1 || a.repeat_qtime != 1 || a.repeat_soc != 1 ||
        a.hits[3] != 1 || a.hits[4] != 2) return 1;
    std::cout << '[';
    for (size_t j = 0; j < n; ++j)
        std::cout << (j ? ",\"" : "\"") << labels[j] << '"';
    std::cout << "]\n";
    return 0;
}

#ifdef _WIN32
constexpr GUID wlan{0xbb6f5b93, 0x635c, 0x47be, {0x81,0x6f,0xe8,0x95,0xe7,0x70,0x64,0xa8}};
void WINAPI receive(PEVENT_RECORD record) {
    auto& a = *static_cast<Totals*>(record->UserContext);
    if (record->UserDataLength && !record->UserData) { a.failed = true; return; }
    const auto before = a.hits[12];
    a.add(record->UserDataLength
              ? View(static_cast<const char*>(record->UserData), record->UserDataLength)
              : View{});
    // Follow-up on the three timesync hits. No payload leaves this process.
    if (before != a.hits[12] && !IsEqualGUID(record->EventHeader.ProviderId,wlan) &&
        !record->EventHeader.EventDescriptor.Id && record->UserDataLength == 176)
        ++a.context;
}
int audit(wchar_t* path) {
    const std::wstring_view s(path);
    if (s.size() < 7 || s.substr(1, 2) != L":\\" || s.find(L':', 2) != s.npos ||
        s.substr(s.size()-4) != L".etl" || s.find_first_of(L"/*?") != s.npos) return 2;
    const wchar_t drive[] = {s[0], L':', L'\\', 0};
    WIN32_FILE_ATTRIBUTE_DATA f{};
    if (GetDriveTypeW(drive) != DRIVE_FIXED ||
        !GetFileAttributesExW(path, GetFileExInfoStandard, &f) ||
        (f.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) ||
        f.nFileSizeHigh || !f.nFileSizeLow || f.nFileSizeLow > 2147483648u) return 2;
    Totals total;
    EVENT_TRACE_LOGFILEW log{};
    log.LogFileName = path;
    log.ProcessTraceMode = PROCESS_TRACE_MODE_EVENT_RECORD | PROCESS_TRACE_MODE_RAW_TIMESTAMP;
    log.EventRecordCallback = receive;
    log.Context = &total;
    TRACEHANDLE handle = OpenTraceW(&log);
    if (handle == INVALID_PROCESSTRACE_HANDLE) return 2;
    const auto h = log.LogfileHeader;
    const auto status = ProcessTrace(&handle,1,nullptr,nullptr);
    const auto closed = CloseTrace(handle);
    if (status || closed || total.failed || !total.events) return 2;
    std::cout << "{\"header\":[" << h.ReservedFlags << ',' << h.PerfFreq.QuadPart
              << ',' << h.EventsLost << ',' << h.BuffersLost << "],\"events\":"
              << total.events << ",\"context\":" << total.context << ",\"hits\":{";
    for (size_t j = 0; j < n; ++j)
        std::cout << (j ? ",\"" : "\"") << labels[j] << "\":" << total.hits[j];
    std::cout << ",\"repeat_qtime\":" << total.repeat_qtime
              << ",\"repeat_soc_timer\":" << total.repeat_soc
              << ",\"soc_with_qtime\":" << total.together << "}}\n" << std::flush;
    return std::cout ? 0 : 2;
}
#endif
} // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
    if (argc != 2) return 2;
    return std::wstring_view(argv[1]) == L"--self-test" ? selftest() : audit(argv[1]);
}
#else
int main(int argc, char** argv) {
    return argc == 2 && View(argv[1]) == "--self-test" ? selftest() : 2;
}
#endif
