#include <stdint.h>
#include <stddef.h>

/* Ultra-fast 64-bit FNV-1a hash for chunk/dedup fingerprinting */
uint64_t fast_fnv1a_64(const uint8_t *data, size_t len) {
    uint64_t h = 14695981039346656037ULL;
    for (size_t i = 0; i < len; ++i) {
        h ^= (uint64_t)data[i];
        h *= 1099511628211ULL;
    }
    return h;
}

/* Case-insensitive ASCII substring search; returns 1 if needle found, 0 otherwise */
int fast_icontains_ascii(const uint8_t *hay, size_t hay_len, const uint8_t *ndl, size_t ndl_len) {
    if (ndl_len == 0) return 1;
    if (hay_len < ndl_len) return 0;
    size_t limit = hay_len - ndl_len;
    for (size_t i = 0; i <= limit; ++i) {
        size_t j = 0;
        while (j < ndl_len) {
            uint8_t a = hay[i + j];
            uint8_t b = ndl[j];
            if (a >= 'A' && a <= 'Z') a += 32;
            if (b >= 'A' && b <= 'Z') b += 32;
            if (a != b) break;
            ++j;
        }
        if (j == ndl_len) return 1;
    }
    return 0;
}

