/* Compiled after the unchanged B8/B9 helpers. No clock writes.
 * Absolute Unix femtoseconds never enter a fixed-width type.
 */
__declspec(dllexport) unsigned int __cdecl b11_delta(
    uint64_t event, uint64_t a, uint64_t b, uint64_t nominal,
    uint64_t adjusted, uint64_t *out)
{
    const uint64_t scale = 1000000;
    uint64_t elapsed, product, ns, residual, fraction, rem;
    if (!out || a > b || b > event || event - a >= 1000000000 ||
        a % 100 || b % 100 || event % 100 || !nominal || !adjusted ||
        nominal > 1000000000 || adjusted > 1000000000)
        return 0;
    /* A 10 MHz grid makes every midpoint an exact multiple of 50 ns.
     * The limits above bound product below 10^18 and residual below 10^15.
     */
    elapsed = ((event - a) + (event - b)) / 2;
    product = elapsed * nominal;
    ns = product / adjusted;
    residual = (product % adjusted) * scale;
    fraction = residual / adjusted;
    rem = residual % adjusted;
    if (2 * rem > adjusted || (2 * rem == adjusted && (fraction & 1)))
        ++fraction;
    if (ns > (UINT64_MAX - fraction) / scale)
        return 0;
    *out = ns * scale + fraction;
    return 1;
}
