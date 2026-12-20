/* B8: fixed read-only Windows batch. No IOCTL, shared state or timer settings.
 * Selectors: 0 none, 1 one, 2 two, 3 counter, 4/5 delayed wall/counter at
 * 1 ms, 6/7 delayed wall/counter at 5 ms. Return the number of triples.
 * Each triple contains QPC before, QPC after, FILETIME or middle QPC.
 */
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0602
#include <windows.h>
#include <stdint.h>

__declspec(dllexport) unsigned int __cdecl b8_compiler(void)
{
    return _MSC_FULL_VER;
}

static int triple(uint64_t *out, int counter_only)
{
    LARGE_INTEGER before, after, middle;
    FILETIME wall;
    uint64_t value;
    if (!QueryPerformanceCounter(&before))
        return 0;
    if (counter_only) {
        if (!QueryPerformanceCounter(&middle))
            return 0;
        value = (uint64_t)middle.QuadPart;
    } else {
        GetSystemTimePreciseAsFileTime(&wall);
        value = ((uint64_t)wall.dwHighDateTime << 32) | wall.dwLowDateTime;
    }
    if (!QueryPerformanceCounter(&after) || before.QuadPart > after.QuadPart)
        return 0;
    out[0] = (uint64_t)before.QuadPart;
    out[1] = (uint64_t)after.QuadPart;
    out[2] = value;
    return 1;
}

__declspec(dllexport) unsigned int __cdecl b8_read(
    unsigned int arm, uint64_t *data, unsigned int words)
{
    static const unsigned int count[8] = {0,1,2,1,1,1,1,1};
    static const DWORD delays[8] = {0,0,0,0,1,1,5,5};
    unsigned int j;
    if (arm >= 8 || data == NULL || words != 27)
        return 0;
    for (j = 0; j < count[arm]; ++j) {
        if (!triple(data + 3 * j, arm == 3 || arm == 5 || arm == 7))
            return 0;
    }
    if (delays[arm] != 0)
        Sleep(delays[arm]);
    for (; j < count[arm] + 7; ++j) {
        if (!triple(data + 3 * j, 0))
            return 0;
    }
    return j;
}
