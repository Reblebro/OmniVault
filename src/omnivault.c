#include "omnivault.h"
#include "omnivault_crypto.h"

_Static_assert(sizeof(struct ov_entry) == 3u * OV_FIELD, "record format");
_Static_assert(sizeof(((struct ov_session *)0)->rows) == OV_BODY_BYTES, "vault body");

static unsigned char lower(unsigned char c)
{
    return c >= 'A' && c <= 'Z' ? (unsigned char)(c + ('a' - 'A')) : c;
}

static int contains(const char *text, const char *query)
{
    if (!*query) return 1;
    for (; *text; ++text) {
        const char *a = text, *b = query;
        while (*a && *b && lower((unsigned char)*a) == lower((unsigned char)*b)) { ++a; ++b; }
        if (!*b) return 1;
    }
    return 0;
}

static int valid_field(const char field[OV_FIELD])
{
    unsigned i = 0;
    while (i < OV_FIELD && field[i]) {
        if ((unsigned char)field[i] < 32 || (unsigned char)field[i] > 126) return 0;
        ++i;
    }
    if (!i || i == OV_FIELD) return 0;
    for (; i < OV_FIELD; ++i) if (field[i]) return 0;
    return 1;
}

int ov_validate_rows(const struct ov_entry rows[OV_ROWS])
{
    for (unsigned i=0;i<OV_ROWS;i++) {
        const struct ov_entry *e=&rows[i];
        if (!valid_field(e->name)||!valid_field(e->account)||!valid_field(e->password)) return 0;
    }
    return 1;
}

static unsigned row_matches(const struct ov_session *s, const struct ov_entry *row)
{
    return contains(row->name, s->input) || contains(row->account, s->input);
}

static void count_matches(struct ov_session *s)
{
    s->matches = 0;
    for (unsigned i = 0; i < OV_ROWS; ++i) s->matches += row_matches(s, &s->rows[i]);
}

unsigned ov_find(const struct ov_session *s, unsigned position)
{
    if (!s->unlocked) return OV_NO_ROW;
    for (unsigned i = 0; i < OV_ROWS; ++i) {
        if (row_matches(s, &s->rows[i]) && position-- == 0) return i;
    }
    return OV_NO_ROW;
}

unsigned ov_reused(const struct ov_session *s, unsigned row)
{
    if (!s->unlocked || row >= OV_ROWS) return 0;
    for (unsigned i = 0; i < OV_ROWS; ++i) {
        if (i == row) continue;
        unsigned diff = 0;
        for (unsigned j = 0; j < OV_FIELD; ++j)
            diff |= (unsigned char)s->rows[i].password[j] ^ (unsigned char)s->rows[row].password[j];
        if (!diff) return 1;
    }
    return 0;
}

unsigned ov_reuse_count(const struct ov_session *s)
{
    unsigned n = 0;
    if (s->unlocked) for (unsigned i = 0; i < OV_ROWS; ++i) n += ov_reused(s, i);
    return n;
}

void ov_lock(struct ov_session *s)
{
    ov_wipe(s, sizeof(*s));
}

void ov_edit(struct ov_session *s, unsigned char ch)
{
    const unsigned limit = s->unlocked ? 28u : OV_INPUT_MAX;
    if (ch < 32 || ch > 126 || s->used >= limit) return;
    s->input[s->used++] = (char)ch;
    s->input[s->used] = 0;
    s->selected = s->revealed = s->rejected = 0;
    if (s->unlocked) count_matches(s);
}

int ov_unlock(struct ov_session *s, const uint8_t *sealed, size_t bytes)
{
    static const uint8_t magic[8] = {'O','V','A','U','L','T','P',2};
    if (s->unlocked) return 0;
    int ok = 0;
    if (sealed && bytes == OV_BLOB_BYTES && s->used && s->used <= OV_INPUT_MAX) {
        unsigned diff = 0;
        for (unsigned i = 0; i < sizeof(magic); ++i) diff |= sealed[i] ^ magic[i];
        if (!diff) {
            uint8_t key[32];
            ov_demo_key(key,s->input,s->used,sealed+8);
            ok = ov_gcm_open((uint8_t *)s->rows,key,sealed+24,sealed,OV_HEADER_BYTES,
                             sealed+OV_HEADER_BYTES+OV_TAG_BYTES,OV_BODY_BYTES,sealed+OV_HEADER_BYTES);
            ov_wipe(key,sizeof(key));
            if (ok) ok=ov_validate_rows(s->rows);
        }
    }
    if (ok) {
        ov_wipe(s->input, sizeof(s->input));
        s->used = s->selected = s->revealed = s->rejected = 0;
        s->unlocked = 1;
        count_matches(s);
    } else {
        ov_lock(s);
        s->rejected = 1;
    }
    return ok;
}

void ov_command(struct ov_session *s, enum ov_command command)
{
    if (command == OV_LOCK) { ov_lock(s); return; }
    if (command == OV_BACKSPACE) {
        if (s->used) s->input[--s->used] = 0;
        s->selected = s->revealed = s->rejected = 0;
        if (s->unlocked) count_matches(s);
        return;
    }
    if (!s->unlocked || !s->matches) return;
    if (command == OV_ENTER) s->revealed ^= 1u;
    if (command == OV_UP || command == OV_DOWN) {
        if (command == OV_UP && s->selected) --s->selected;
        if (command == OV_DOWN && s->selected + 1 < s->matches) ++s->selected;
        s->revealed = 0;
    }
}
