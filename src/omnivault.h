#ifndef VORAMNIA_OMNIVAULT_H
#define VORAMNIA_OMNIVAULT_H
#include <stddef.h>
#include <stdint.h>

#define OV_ROWS 5
#define OV_FIELD 32
#define OV_INPUT_MAX 40
#define OV_HEADER_BYTES 36u
#define OV_TAG_BYTES 16u
#define OV_BODY_BYTES (OV_ROWS * OV_FIELD * 3u)
#define OV_BLOB_BYTES (OV_HEADER_BYTES + OV_TAG_BYTES + OV_BODY_BYTES)
#define OV_NO_ROW OV_ROWS

enum ov_badge { OV_DEMO_ONLY, OV_SAVE_READY, OV_SAVE_DIRTY, OV_SAVE_OK, OV_SAVE_RECOVERED, OV_SAVE_UNAVAILABLE };
struct ov_entry { char name[OV_FIELD], account[OV_FIELD], password[OV_FIELD]; };
struct ov_session {
    struct ov_entry rows[OV_ROWS];
    char input[OV_INPUT_MAX + 1];
    unsigned used, selected, matches;
    unsigned unlocked, revealed, rejected;
    enum ov_badge badge;
};

enum ov_command { OV_UP, OV_DOWN, OV_ENTER, OV_BACKSPACE, OV_LOCK };

int ov_validate_rows(const struct ov_entry rows[OV_ROWS]);
void ov_lock(struct ov_session *s);
void ov_edit(struct ov_session *s, unsigned char ch);
unsigned ov_find(const struct ov_session *s, unsigned position);
unsigned ov_reused(const struct ov_session *s, unsigned row);
unsigned ov_reuse_count(const struct ov_session *s);
int ov_unlock(struct ov_session *s, const uint8_t *sealed, size_t bytes);
void ov_command(struct ov_session *s, enum ov_command command);
#endif
