/* B9. The build prefixes this file with the unchanged B8 source.
 * All buffers belong to the caller. No clock settings or persistent state.
 */
#define BASE_1601 UINT64_C(116444736000000000)
#define MAX_UNITS (UINT64_MAX / 100)

__declspec(dllexport) unsigned int __cdecl b9_select(
    unsigned int n, const uint64_t *raw, unsigned int words,
    uint64_t *out, unsigned int size, unsigned int hz)
{
    unsigned int j, best = 0;
    uint64_t width = UINT64_MAX, last = 0;
    const uint64_t *chosen;
    if (n > 1 || !raw || !out || words != 27 || size != 5 || hz != 10000000)
        return 0;
    /* 10 MHz makes tick ordering exactly equivalent to converted ns widths. */
    for (j = 0; j < n + 7; ++j) {
        const uint64_t *r = raw + 3 * j;
        if (r[0] < last || r[1] < r[0] || r[1] > MAX_UNITS ||
            r[2] < BASE_1601 || r[2] - BASE_1601 > MAX_UNITS)
            return 0;
        last = r[1];
        if (j >= n && r[1] - r[0] < width) {
            best = j;
            width = r[1] - r[0];
        }
    }
    chosen = raw + 3 * best;
    out[0] = best - n;
    out[1] = raw[3 * n] * 100;
    out[2] = chosen[0] * 100;
    out[3] = chosen[1] * 100;
    out[4] = (chosen[2] - BASE_1601) * 100;
    return 1;
}

__declspec(dllexport) unsigned int __cdecl b9_loop(
    unsigned int n, uint64_t *raw, unsigned int words, uint64_t *out,
    unsigned int size, unsigned int hz, unsigned int count)
{
    unsigned int j;
    if ((count != 1 && count != 32) || n > 1 || !raw || !out ||
        words != 27 * count || size != 5 * count || hz != 10000000)
        return 0;
    for (j = 0; j < count; ++j) {
        uint64_t *r = raw + 27 * j;
        if (b8_read(n, r, 27) != n + 7 ||
            !b9_select(n, r, 27, out + 5 * j, 5, hz))
            return 0;
    }
    return count;
}
