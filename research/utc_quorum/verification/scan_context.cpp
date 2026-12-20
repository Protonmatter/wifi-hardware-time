// B14.9A. File-only consumer. The pipe carries kind, QPC, ID and version.
// Never emit message bytes, buffer addresses, identifiers or absolute paths.
#include <cstdint>
#include <iostream>
#include <string_view>
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#include <evntrace.h>
#include <evntcons.h>
#endif

namespace {
using View = std::string_view;
enum Kind { none, action, report, start, callback, near_start, near_callback };
bool consume(View& s, View prefix) {
    if (s.substr(0, prefix.size()) != prefix) return false;
    s.remove_prefix(prefix.size());
    return true;
}
bool number(View& s, bool hex) {
    const auto n = s.size();
    while (!s.empty()) {
        const char c = s.front();
        if (!((c >= '0' && c <= '9') ||
              (hex && ((c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'))))) break;
        s.remove_prefix(1);
    }
    return n != s.size();
}
bool word(View s) {
    if (s.empty()) return true;
    const char c = s.front();
    return !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') ||
             (c >= 'A' && c <= 'Z') || c == '_');
}
bool anchored(View s) {
    if (!consume(s, "wmi cmd endpoint[") || !number(s, false) || !consume(s, "]: buf "))
        return false;
    consume(s, "0x");
    return number(s, true) && consume(s, ", cmd WMI_START_SCAN_CMDID") && word(s);
}
Kind kind(View raw, unsigned id, unsigned version) {
    const auto n = raw.find('\0');
    View s = raw.substr(0, n);
    const bool clean = (n == View::npos || n + 1 == raw.size()) && version == 0;
    if (clean && id == 1) {
        View t = s;
        if (consume(t, "WMI_VDEV_TSF_TSTAMP_ACTION_CMDID:")) return action;
        if (consume(t, "OL: receive WMI_VDEV_TSF_REPORT_EVENTID")) return report;
    }
    if (raw.find("WMI_START_SCAN_CMDID") != View::npos)
        return clean && id == 1 && anchored(s) ? start : near_start;
    if (raw.find("StaHandleTaskScanEvent") != View::npos) {
        if (!clean || id != 19 || !consume(s, "MP:")) return near_callback;
        const auto size = s.size();
        while (!s.empty() && (s[0] == ' ' || s[0] == '\t')) s.remove_prefix(1);
        return size != s.size() && consume(s, "StaHandleTaskScanEvent") && word(s)
            ? callback : near_callback;
    }
    return none;
}
int check() {
    constexpr View valid = "wmi cmd endpoint[12]: buf 0xFA, cmd WMI_START_SCAN_CMDID ";
    constexpr char tail[] = "wmi cmd endpoint[1]: buf a, cmd WMI_START_SCAN_CMDID\0x";
    return kind(valid, 1, 0) == start &&
        kind(valid, 19, 0) == near_start &&
        kind(valid, 1, 1) == near_start &&
        kind("wmi cmd endpoint[1]: buf a, cmd WMI_START_SCAN_CMDID", 1, 0) == start &&
        kind(View(tail, sizeof(tail)-1), 1, 0) == near_start &&
        kind("wmi cmd endpoint[]: buf a, cmd WMI_START_SCAN_CMDID", 1, 0) == near_start &&
        kind("wmi cmd endpoint[1]: buf 0x, cmd WMI_START_SCAN_CMDID", 1, 0) == near_start &&
        kind("wmi cmd endpoint[1]: buf a, cmd WMI_START_SCAN_CMDID_2", 1, 0) == near_start &&
        kind("x WMI_START_SCAN_CMDID", 1, 0) == near_start &&
        kind("MP:  StaHandleTaskScanEvent:", 19, 0) == callback &&
        kind("MP:  StaHandleTaskScanEvent:", 1, 0) == near_callback &&
        kind("MP:StaHandleTaskScanEvent", 19, 0) == near_callback &&
        kind("WMI_VDEV_TSF_TSTAMP_ACTION_CMDID:", 1, 0) == action &&
        kind("OL: receive WMI_VDEV_TSF_REPORT_EVENTID", 1, 0) == report &&
        kind("OL: receive WMI_VDEV_TSF_REPORT_EVENTID", 19, 0) == none &&
        kind("", 1, 0) == none ? 0 : 1;
}
#ifdef _WIN32
constexpr GUID wlan{0xbb6f5b93,0x635c,0x47be,{0x81,0x6f,0xe8,0x95,0xe7,0x70,0x64,0xa8}};
struct Counts {
    std::uint64_t events = 0, target = 0, selected = 0;
    std::int64_t low = INT64_MAX, high = 0;
    bool failed = false;
};
void WINAPI record(PEVENT_RECORD e) noexcept {
    auto& c = *static_cast<Counts*>(e->UserContext);
    if (c.failed) return;
    if (++c.events > 60000000 || (e->UserDataLength && !e->UserData)) {
        c.failed = true;
        return;
    }
    const auto& h = e->EventHeader;
    if (!IsEqualGUID(h.ProviderId, wlan)) return;
    ++c.target;
    if (h.TimeStamp.QuadPart < c.low) c.low = h.TimeStamp.QuadPart;
    if (h.TimeStamp.QuadPart > c.high) c.high = h.TimeStamp.QuadPart;
    if (!e->UserDataLength) return;
    const auto& d = h.EventDescriptor;
    const auto k = kind(View(static_cast<const char*>(e->UserData), e->UserDataLength),
                        d.Id, d.Version);
    if (k == none) return;
    if (++c.selected > 100000) { c.failed = true; return; }
    try {
        std::cout << k << ' ' << h.TimeStamp.QuadPart << ' ' << d.Id << ' '
                  << static_cast<unsigned>(d.Version) << '\n';
        if (!std::cout) c.failed = true;
    } catch (...) { c.failed = true; }
}
ULONG WINAPI buffer(PEVENT_TRACE_LOGFILEW log) {
    return static_cast<Counts*>(log->Context)->failed ? FALSE : TRUE;
}
int read_file(wchar_t* path) {
    const std::wstring_view s(path);
    if (s.size() < 7 || s.substr(1,2) != L":\\" || s.substr(s.size()-4) != L".etl" ||
        s.find(L':',2) != s.npos || s.find_first_of(L"/*?") != s.npos) return 2;
    const wchar_t root[] = {s[0], L':', L'\\', 0};
    WIN32_FILE_ATTRIBUTE_DATA f{};
    if (GetDriveTypeW(root) != DRIVE_FIXED || !GetFileAttributesExW(path, GetFileExInfoStandard, &f)
        || (f.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))
        || f.nFileSizeHigh || !f.nFileSizeLow || f.nFileSizeLow > 2147483648u) return 2;
    EVENT_TRACE_LOGFILEW log{};
    Counts c;
    log.LogFileName = path;
    log.ProcessTraceMode = PROCESS_TRACE_MODE_EVENT_RECORD | PROCESS_TRACE_MODE_RAW_TIMESTAMP;
    log.EventRecordCallback = record;
    log.BufferCallback = buffer;
    log.Context = &c;
    TRACEHANDLE trace = OpenTraceW(&log);
    if (trace == INVALID_PROCESSTRACE_HANDLE) return 2;
    const auto h = log.LogfileHeader;
    const auto status = ProcessTrace(&trace, 1, nullptr, nullptr);
    const auto closed = CloseTrace(trace);
    if (c.failed || status || closed || !c.events) return 2;
    std::cout << "end " << c.events << ' ' << c.target << ' ' << c.selected << ' '
              << h.ReservedFlags << ' ' << h.PerfFreq.QuadPart << ' '
              << h.EventsLost << ' ' << h.BuffersLost << ' ' << c.low << ' ' << c.high
              << '\n' << std::flush;
    return std::cout ? 0 : 2;
}
#endif
}
#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
    if (argc != 2) return 2;
    return std::wstring_view(argv[1]) == L"--self-test" ? check() : read_file(argv[1]);
}
#else
int main(int argc, char** argv) {
    return argc == 2 && View(argv[1]) == "--self-test" ? check() : 2;
}
#endif
