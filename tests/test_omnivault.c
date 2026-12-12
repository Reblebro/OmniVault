#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "omnivault.h"
#include "omnivault_fixture.h"

static void word(struct ov_session *s,const char *p)
{
    while(*p) ov_edit(s,(unsigned char)*p++);
}
static void assert_cleared(const struct ov_session *s)
{
    for(unsigned i=0;i<sizeof(s->rows);i++) assert(((const uint8_t*)s->rows)[i]==0);
    for(unsigned i=0;i<sizeof(s->input);i++) assert(s->input[i]==0);
    assert(!s->used&&!s->unlocked&&!s->revealed&&!s->matches&&!s->selected);
}
int main(void)
{
    struct ov_session s;
    ov_lock(&s);
    assert_cleared(&s);
    assert(ov_find(&s,0)==OV_NO_ROW && ov_reuse_count(&s)==0);
    word(&s,"incorrect");
    assert(!ov_unlock(&s,ov_demo_blob,sizeof(ov_demo_blob)) && s.rejected);
    assert_cleared(&s);
    word(&s,"DEMO");
    assert(!ov_unlock(&s,ov_demo_blob,sizeof(ov_demo_blob)-1) && s.rejected);
    assert_cleared(&s);
    const unsigned damage[]={5,12,30,OV_HEADER_BYTES,OV_HEADER_BYTES+OV_TAG_BYTES,OV_BLOB_BYTES-1};
    for(unsigned i=0;i<sizeof(damage)/sizeof(*damage);i++) {
        uint8_t blob[OV_BLOB_BYTES];
        memcpy(blob,ov_demo_blob,sizeof(blob)); blob[damage[i]]^=1;
        word(&s,"DEMO"); assert(!ov_unlock(&s,blob,sizeof(blob)) && s.rejected);
        assert_cleared(&s);
    }
    word(&s,"DEMO"); assert(ov_unlock(&s,ov_demo_blob,sizeof(ov_demo_blob)));
    assert(s.matches==5 && s.unlocked && !s.used && !s.revealed);
    for(unsigned i=0;i<sizeof(s.input);i++) assert(s.input[i]==0);
    assert(ov_reuse_count(&s)==2);
    assert(ov_reused(&s,0) && ov_reused(&s,3) && !ov_reused(&s,OV_NO_ROW));
    assert(strcmp(s.rows[0].password,"DEMO-ONLY-72")==0);
    ov_command(&s,OV_ENTER); assert(s.revealed);
    ov_command(&s,OV_DOWN); assert(!s.revealed && ov_find(&s,s.selected)==1);
    ov_command(&s,OV_UP); assert(!s.revealed && ov_find(&s,s.selected)==0);
    word(&s,"oMnI"); assert(s.matches==1 && ov_find(&s,0)==3 && ov_find(&s,1)==OV_NO_ROW);
    ov_command(&s,OV_ENTER); assert(s.revealed);
    word(&s,"zzz"); assert(s.matches==0 && !s.revealed && ov_find(&s,0)==OV_NO_ROW);
    ov_command(&s,OV_ENTER); assert(!s.revealed);
    for(unsigned i=0;i<100;i++) ov_edit(&s,'x');
    assert(s.used==28 && !s.input[s.used]);
    for(unsigned i=0;i<100;i++) ov_command(&s,OV_BACKSPACE);
    assert(!s.used && s.matches==5 && !s.revealed);
    ov_command(&s,OV_LOCK); assert_cleared(&s);
    puts("PASS: correct/wrong unlock, six damage positions, truncation, reuse, search, masking, bounded input, lock wipe");
}
