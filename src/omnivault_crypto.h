#ifndef OMNIVAULT_CRYPTO_H
#define OMNIVAULT_CRYPTO_H
#include <stddef.h>
#include <stdint.h>
void ov_wipe(void*, size_t);
/* Fixed profile for synthetic, non-production preview data. */
#define OV_DEMO_ROUNDS 600000u
void ov_demo_key(uint8_t key[32], const char *pass, size_t bytes, const uint8_t salt[16]);
int ov_gcm_open(uint8_t *out, const uint8_t key[32], const uint8_t nonce[12],
                const uint8_t *header, size_t header_size, const uint8_t *cipher,
                size_t cipher_size, const uint8_t tag[16]);
int ov_gcm_seal(uint8_t *out, uint8_t tag[16], const uint8_t key[32], const uint8_t nonce[12],
                const uint8_t *header, size_t header_size, const uint8_t *plain, size_t plain_size);
#endif
