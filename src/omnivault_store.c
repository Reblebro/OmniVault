/* Original disposable-VM storage format. Public DEMO password by design. */
#include "omnivault_store.h"
#include "omnivault_crypto.h"
#include "update_manifest.h"

enum { AD=44, TAG=16, USED=AD+TAG+OV_BODY_BYTES };
static const uint8_t media_magic[8]={'O','V','D','E','M','O','0','2'};
static const uint8_t slot_magic[8]={'O','V','S','A','V','E','0','2'};
_Static_assert(OV_STORE_LAST<STATE_DISK_SECTORS && USED>STATE_SECTOR && USED<=OV_SLOT_BYTES,"slot shape");

static void copy(void *out,const void *in,size_t n)
{
    uint8_t *dest=out; const uint8_t *src=in;
    for(size_t i=0;i<n;i++) dest[i]=src[i];
}
static unsigned different(const uint8_t *a,const uint8_t *b,size_t n)
{
    unsigned diff=0;
    for(size_t i=0;i<n;i++) diff|=a[i]^b[i];
    return diff;
}
static unsigned nonzero(const uint8_t *a,size_t n)
{
    unsigned diff=0;
    for(size_t i=0;i<n;i++) diff|=a[i];
    return diff;
}
static uint64_t lsb(const uint8_t *p)
{
    uint64_t x=0;
    for(unsigned i=0;i<8;i++) x|=(uint64_t)p[i]<<(8*i);
    return x;
}

void ov_store_marker(uint8_t section[STATE_SECTOR])
{
    for(unsigned i=0;i<STATE_SECTOR;i++) section[i]=0;
    copy(section,media_magic,sizeof(media_magic));
    for(unsigned i=0;i<8;i++) section[8+i]=(uint8_t)((uint64_t)STATE_DISK_SECTORS>>(i*8u));
}

int ov_store_media(const struct state_io *io)
{
    uint8_t sector[STATE_SECTOR], expected[STATE_SECTOR];
    ov_store_marker(expected);
    return io&&io->read&&io->read(io->ctx,0,sector)&&!different(sector,expected,sizeof(sector));
}
static int snapshot(const struct state_io *io,uint8_t slots[2][OV_SLOT_BYTES])
{
    if(!ov_store_media(io)) return 0;
    for(unsigned slot=0;slot<2;slot++)
        for(unsigned page=0;page<2;page++)
            if(!io->read(io->ctx,OV_STORE_FIRST+2u*slot+page,slots[slot]+STATE_SECTOR*page))return 0;
    return 1;
}
static unsigned decode(const uint8_t slot[OV_SLOT_BYTES],struct ov_entry rows[OV_ROWS],uint64_t *generation)
{
    if(!nonzero(slot,OV_SLOT_BYTES)) return 0; /* blank */
    if(different(slot,slot_magic,8)||!lsb(slot+8)||nonzero(slot+USED,OV_SLOT_BYTES-USED)) return 2;
    uint8_t key[32];
    ov_demo_key(key,"DEMO",4,slot+16);
    const int ok=ov_gcm_open((uint8_t*)rows,key,slot+32,slot,AD,slot+AD+TAG,OV_BODY_BYTES,slot+AD);
    ov_wipe(key,sizeof(key));
    if(!ok||!ov_validate_rows(rows))return 2;
    *generation=lsb(slot+8);
    return 1;
}
enum ov_store_result ov_store_load(const struct state_io *io,struct ov_store *view,
                                  struct ov_entry rows[OV_ROWS])
{
    uint8_t slots[2][OV_SLOT_BYTES];
    struct ov_entry decoded[2][OV_ROWS];
    uint64_t generation[2]={0,0};
    enum ov_store_result result=OV_STORE_BLOCKED;
    ov_wipe(view,sizeof(*view));
    if(!snapshot(io,slots)) return result;
    unsigned a=decode(slots[0],decoded[0],&generation[0]), b=decode(slots[1],decoded[1],&generation[1]);
    if(a==0&&b==0){ view->writable=1; result=OV_STORE_EMPTY; }
    else if((a==1||b==1)&&!(a==1&&b==1&&generation[0]==generation[1])) {
        unsigned best=b==1&&(a!=1||generation[1]>generation[0]);
        copy(rows,decoded[best],OV_BODY_BYTES);
        view->slot=best; view->generation=generation[best];
        view->writable=a!=2&&b!=2&&view->generation!=UINT64_MAX;
        result=a==2||b==2?OV_STORE_FALLBACK:OV_STORE_LOADED;
    }
    if(result>=0) update_sha256((const uint8_t*)&slots,sizeof(slots),view->disk_hash);
    ov_wipe(decoded,sizeof(decoded));
    return result;
}

int ov_store_save(const struct state_io *io,struct ov_store *view,
                 const struct ov_entry rows[OV_ROWS],const uint8_t random[OV_RANDOM_BYTES])
{
    uint8_t slots[2][OV_SLOT_BYTES], hash[32], key[32], newer[OV_SLOT_BYTES];
    ov_wipe(newer,sizeof(newer));
    if(!view->writable||!io||!io->write||!io->flush||view->generation==UINT64_MAX||view->slot>1||!ov_validate_rows(rows))return 0;
    if(!snapshot(io,slots))goto failed;
    update_sha256((const uint8_t*)&slots,sizeof(slots),hash);
    if(different(hash,view->disk_hash,sizeof(hash)))goto failed;
    if(!nonzero(random,OV_RANDOM_BYTES))return 0;
    for(unsigned i=0;i<2;i++)
        if(!different(random,slots[i]+16,OV_RANDOM_BYTES))return 0;

    unsigned dest=view->generation?(view->slot^1u):0u;
    uint64_t generation=view->generation+1;
    copy(newer,slot_magic,sizeof(slot_magic));
    for(unsigned i=0;i<8;i++) newer[8+i]=(uint8_t)(generation>>(8*i));
    copy(newer+16,random,OV_RANDOM_BYTES);
    ov_demo_key(key,"DEMO",4,newer+16);
    const int ok=ov_gcm_seal(newer+AD+TAG,newer+AD,key,newer+32,newer,AD,(const uint8_t*)rows,OV_BODY_BYTES);
    ov_wipe(key,sizeof(key));
    if(!ok)goto failed;

    /* Only modify the other slot. Authenticate generation along with data.
       A torn write can never displace the last valid slot. */
    const uint64_t base=OV_STORE_FIRST+2u*dest;
    if(!io->write(io->ctx,base+1,newer+STATE_SECTOR)||!io->flush(io->ctx))goto failed;
#ifdef VORAMNIA_OMNIVAULT_POWER_CUT
    extern void vault_cut_test(void);
    if(generation>1)vault_cut_test();
#endif
    if(!io->write(io->ctx,base,newer)||!io->flush(io->ctx))goto failed;
    if(!io->read(io->ctx,base,slots[dest])||!io->read(io->ctx,base+1,slots[dest]+STATE_SECTOR)||
       different(newer,slots[dest],OV_SLOT_BYTES))goto failed;
    update_sha256((const uint8_t*)&slots,sizeof(slots),view->disk_hash);
    view->slot=dest; view->generation=generation;
    return 1;
failed:
    /* An I/O failure is an uncertain commit; do not attempt another write
       until a new session authenticates the disk again. */
    view->writable=0;
    return 0;
}
