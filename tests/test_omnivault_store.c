#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "omnivault_store.h"
#include "omnivault_fixture.h"

struct disk {
 uint8_t raw[12][STATE_SECTOR];
 unsigned writes, flushes, fail_write, fail_flush;
 unsigned deny_reads;
};
static int read_page(void *ctx,uint64_t sector,void *out){
 struct disk *d=ctx;
 if(sector>=12||d->deny_reads)return 0;
 memcpy(out,d->raw[sector],STATE_SECTOR);return 1;
}
static int write_page(void *ctx,uint64_t sector,const void *in){
 struct disk *d=ctx;
 assert(sector>=OV_STORE_FIRST&&sector<=OV_STORE_LAST);
 ++d->writes;
 if(d->writes==d->fail_write){memcpy(d->raw[sector],in,83);return 0;}
 memcpy(d->raw[sector],in,STATE_SECTOR);return 1;
}
static int flush(void *ctx){struct disk*d=ctx;return ++d->flushes!=d->fail_flush;}

int main(void){
 struct disk d={0}, prior;
 const struct state_io io={&d,read_page,write_page,flush};
 struct ov_session s;ov_lock(&s);
 for(const char *p="DEMO";*p;p++)ov_edit(&s,(unsigned char)*p);
 assert(ov_unlock(&s,ov_demo_blob,sizeof(ov_demo_blob)));
 struct ov_entry rows[OV_ROWS]; memcpy(rows,s.rows,sizeof(rows)); ov_lock(&s);
 struct ov_store st;
 uint8_t rng[OV_RANDOM_BYTES];
 for(unsigned i=0;i<sizeof(rng);i++)rng[i]=(uint8_t)(i+1);
 assert(ov_store_load(&io,&st,rows)==OV_STORE_BLOCKED&&!st.writable&&!d.writes);
 ov_store_marker(d.raw[0]);
 assert(ov_store_load(&io,&st,rows)==OV_STORE_EMPTY&&st.writable);
 uint8_t zeros[OV_RANDOM_BYTES]={0};
 assert(!ov_store_save(&io,&st,rows,zeros)&&!d.writes);
 assert(ov_store_save(&io,&st,rows,rng)&&st.generation==1&&d.writes==2);
 for(unsigned i=0;i<2*STATE_SECTOR-10;i++) assert(memcmp((const uint8_t*)&d.raw+8*STATE_SECTOR+i,"AETHER LAB",10));
 prior=d;
 snprintf(rows[0].password,OV_FIELD,"%s","ROTATED-TEST");
 memset(rows[0].password+13,0,OV_FIELD-13);
 assert(!ov_store_save(&io,&st,rows,rng)&&d.writes==2); /* repeat pair */
 rng[0]=199;
 struct ov_entry restored[OV_ROWS];
 /* The second physical sector of an inactive slot has reached disk, its
    first sector has been torn. Reopen must leave the prior slot unchanged. */
 d.fail_write=4;
 assert(!ov_store_save(&io,&st,rows,rng)&&!st.writable);
 assert(memcmp(d.raw[8],prior.raw[8],2*STATE_SECTOR)==0);
 assert(ov_store_load(&io,&st,restored)==OV_STORE_FALLBACK&&!st.writable&&st.generation==1);
 assert(strcmp(restored[0].password,"DEMO-ONLY-72")==0);
 assert(!ov_store_save(&io,&st,rows,rng));
 d=prior;
 assert(ov_store_load(&io,&st,restored)==OV_STORE_LOADED&&st.writable);
 d.raw[11][511]^=1; /* observed after opening */
 assert(!ov_store_save(&io,&st,rows,rng)&&!st.writable&&d.writes==2);
 d=prior;
 assert(ov_store_load(&io,&st,restored)==OV_STORE_LOADED);
 d.fail_flush=d.flushes+1;
 assert(!ov_store_save(&io,&st,rows,rng)&&!st.writable);
 assert(!memcmp(d.raw[8],prior.raw[8],2*STATE_SECTOR));
 d=prior;
 assert(ov_store_load(&io,&st,restored)==OV_STORE_LOADED);
 assert(ov_store_save(&io,&st,rows,rng)&&st.generation==2);
 assert(ov_store_load(&io,&st,restored)==OV_STORE_LOADED&&st.generation==2);
 assert(strcmp(restored[0].password,"ROTATED-TEST")==0);
 memcpy(d.raw[10],d.raw[8],2*STATE_SECTOR);
 assert(ov_store_load(&io,&st,restored)==OV_STORE_BLOCKED&&!st.writable);
 d=prior;d.deny_reads=1;
 assert(ov_store_load(&io,&st,restored)==OV_STORE_BLOCKED&&!st.writable);
 puts("PASS: dedicated marker, entropy and salt/nonce reuse refusal, torn write, flush failure, stale snapshot, latest save, equal generation conflict and read failure");
}
