#ifndef OMNIVAULT_STORE_H
#define OMNIVAULT_STORE_H
#include "omnivault.h"
#include "state.h"

#define OV_STORE_FIRST 8u
#define OV_STORE_LAST 11u
#define OV_SLOT_BYTES (2u * STATE_SECTOR)
#define OV_RANDOM_BYTES 28u
/* Synthetic VM disk only. Never points at the ordinary Voramnia state disk. */
struct ov_store {
    uint64_t generation;
    uint8_t disk_hash[32];
    unsigned slot, writable;
};
enum ov_store_result { OV_STORE_BLOCKED=-1, OV_STORE_EMPTY=0, OV_STORE_LOADED=1, OV_STORE_FALLBACK=2 };
int ov_store_media(const struct state_io *io);
enum ov_store_result ov_store_load(const struct state_io *io,struct ov_store *view,
                                  struct ov_entry rows[OV_ROWS]);
int ov_store_save(const struct state_io *io,struct ov_store *view,
                  const struct ov_entry rows[OV_ROWS],const uint8_t random[OV_RANDOM_BYTES]);
void ov_store_marker(uint8_t section[STATE_SECTOR]);
#endif
