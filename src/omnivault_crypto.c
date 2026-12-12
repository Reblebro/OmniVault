/* Original implementation of the fixed demo profiles from RFC 8018,
 * FIPS 197 and NIST SP 800-38D. Not a reviewed cryptographic product. */
#include "omnivault_crypto.h"
#include "update_manifest.h"

void ov_wipe(void *ptr, size_t n)
{
    volatile uint8_t *p = ptr;
    while (n--) *p++ = 0;
}

/* Passwords here are at most 40 bytes; no large-key path is needed. */
static void hmac_once(uint8_t out[32], const uint8_t pads[128],
                      const uint8_t *msg, size_t len)
{
    uint8_t inner[96], outer[96];
    for (size_t i=0;i<64;i++) { inner[i]=pads[i]; outer[i]=pads[64+i]; }
    for (size_t i=0;i<len;i++) inner[64+i]=msg[i];
    update_sha256(inner,64+len,outer+64);
    update_sha256(outer,sizeof(outer),out);
    ov_wipe(inner,sizeof(inner));
    ov_wipe(outer,sizeof(outer));
}

void ov_demo_key(uint8_t key[32], const char *pass, size_t bytes, const uint8_t salt[16])
{
    uint8_t pads[128], first[20], u[32];
    if (bytes>40) { ov_wipe(key,32); return; }
    for (size_t i=0;i<64;i++) {
        uint8_t c=i<bytes?(uint8_t)pass[i]:0;
        pads[i]=c^0x36u; pads[64+i]=c^0x5cu;
    }
    for (size_t i=0;i<16;i++) first[i]=salt[i];
    first[16]=first[17]=first[18]=0; first[19]=1;
    hmac_once(u,pads,first,sizeof(first));
    for (size_t i=0;i<32;i++) key[i]=u[i];
    for (unsigned block=1;block<OV_DEMO_ROUNDS;block++) {
        hmac_once(u,pads,u,sizeof(u));
        for (size_t i=0;i<32;i++) key[i]^=u[i];
    }
    ov_wipe(u,sizeof(u));
    ov_wipe(first,sizeof(first));
    ov_wipe(pads,sizeof(pads));
}

static uint8_t doubled(uint8_t a)
{
    return (uint8_t)((a<<1) ^ (0x1bu & (0u-(a>>7))));
}

static uint8_t gf8(uint8_t a, uint8_t b)
{
    uint8_t r=0;
    for (unsigned i=0;i<8;i++) {
        r^=(uint8_t)(a & (0u-(b&1u)));
        a=doubled(a); b>>=1;
    }
    return r;
}

static uint8_t rot8(uint8_t a,unsigned n)
{
    return (uint8_t)((a<<n)|(a>>(8u-n)));
}

static uint8_t substitute(uint8_t a)
{
    /* Inverse = a^254 including the specified zero convention. */
    uint8_t p=gf8(a,a), v=p;
    for (unsigned exponent=4;exponent<=128;exponent*=2) {
        p=gf8(p,p);
        v=gf8(v,p);
    }
    return (uint8_t)(v^rot8(v,1)^rot8(v,2)^rot8(v,3)^rot8(v,4)^0x63u);
}

static void expand_aes256(uint8_t keys[240],const uint8_t key[32])
{
    uint8_t round=1, t[4];
    for (unsigned i=0;i<32;i++) keys[i]=key[i];
    for (unsigned i=32;i<240;i+=4) {
        for (unsigned j=0;j<4;j++) t[j]=keys[i-4+j];
        if (i%32==0) {
            uint8_t old=t[0];
            t[0]=(uint8_t)(substitute(t[1])^round); t[1]=substitute(t[2]);
            t[2]=substitute(t[3]); t[3]=substitute(old); round=doubled(round);
        } else if (i%32==16) {
            for (unsigned j=0;j<4;j++) t[j]=substitute(t[j]);
        }
        for (unsigned j=0;j<4;j++) keys[i+j]=keys[i-32+j]^t[j];
    }
    ov_wipe(t,sizeof(t));
}

static void aes_block(const uint8_t keys[240],const uint8_t in[16],uint8_t out[16])
{
    uint8_t state[16], shifted[16];
    for (unsigned i=0;i<16;i++) state[i]=in[i]^keys[i];
    for (unsigned round=1;round<=14;round++) {
        for (unsigned column=0;column<4;column++)
            for (unsigned row=0;row<4;row++)
                shifted[column*4+row]=substitute(state[((column+row)&3u)*4+row]);
        if (round<14) {
            for (unsigned i=0;i<16;i+=4) {
                uint8_t a=shifted[i], b=shifted[i+1], c=shifted[i+2], d=shifted[i+3];
                uint8_t all=a^b^c^d;
                state[i]=a^all^doubled(a^b);
                state[i+1]=b^all^doubled(b^c);
                state[i+2]=c^all^doubled(c^d);
                state[i+3]=d^all^doubled(d^a);
            }
        } else for (unsigned i=0;i<16;i++) state[i]=shifted[i];
        for (unsigned i=0;i<16;i++) state[i]^=keys[round*16+i];
    }
    for (unsigned i=0;i<16;i++) out[i]=state[i];
    ov_wipe(state,sizeof(state));
    ov_wipe(shifted,sizeof(shifted));
}

/* Multiply using GCM's big-endian bit convention. */
static void gf128(uint8_t acc[16],const uint8_t h[16])
{
    uint8_t v[16], z[16]={0};
    for(unsigned i=0;i<16;i++) v[i]=h[i];
    for(unsigned bit=0;bit<128;bit++){
        unsigned mask=0u-((acc[bit/8]>>(7u-bit%8))&1u);
        for(unsigned j=0;j<16;j++) z[j]^=(uint8_t)(v[j]&mask);
        unsigned bottom=v[15]&1u;
        for(unsigned j=15;j>0;j--) v[j]=(uint8_t)((v[j]>>1)|(v[j-1]<<7));
        v[0]=(uint8_t)((v[0]>>1)^(0xe1u&(0u-bottom)));
    }
    for(unsigned j=0;j<16;j++) acc[j]=z[j];
    ov_wipe(v,sizeof(v)); ov_wipe(z,sizeof(z));
}

static void ghash(uint8_t acc[16],const uint8_t h[16],const uint8_t *p,size_t len)
{
    while(len) {
        size_t n=len<16?len:16;
        for(size_t i=0;i<n;i++) acc[i]^=p[i];
        gf128(acc,h);
        p+=n; len-=n;
    }
}

static void derive_h(uint8_t h[16], const uint8_t keys[240])
{
    for(unsigned i=0;i<16;i++) h[i]=0;
    aes_block(keys,h,h);
}

static void make_tag(uint8_t tag[16],const uint8_t keys[240],const uint8_t nonce[12],
                     const uint8_t *ad,size_t alen,const uint8_t *cipher,size_t clen)
{
    uint8_t h[16], ctr[16]={0}, acc[16]={0}, lengths[16];
    derive_h(h,keys);
    for(unsigned i=0;i<12;i++) ctr[i]=nonce[i];
    ctr[15]=1;
    ghash(acc,h,ad,alen); ghash(acc,h,cipher,clen);
    for(unsigned i=0;i<8;i++) {
        lengths[7-i]=(uint8_t)((uint64_t)(alen*8u)>>(8u*i));
        lengths[15-i]=(uint8_t)((uint64_t)(clen*8u)>>(8u*i));
    }
    ghash(acc,h,lengths,sizeof(lengths));
    aes_block(keys,ctr,tag);
    for(unsigned i=0;i<16;i++) tag[i]^=acc[i];
    ov_wipe(h,sizeof(h)); ov_wipe(ctr,sizeof(ctr)); ov_wipe(acc,sizeof(acc));
}

static void counter_xor(uint8_t *out,const uint8_t keys[240],const uint8_t nonce[12],
                        const uint8_t *in,size_t len)
{
    uint8_t ctr[16]={0}, stream[16];
    for(unsigned i=0;i<12;i++) ctr[i]=nonce[i];
    ctr[15]=1;
    for(size_t pos=0;pos<len;pos+=16) {
        ++ctr[15]; /* Frame limit is 64 blocks, so no carry is needed. */
        aes_block(keys,ctr,stream);
        for(unsigned i=0;i<16&&pos+i<len;i++) out[pos+i]=in[pos+i]^stream[i];
    }
    ov_wipe(ctr,sizeof(ctr)); ov_wipe(stream,sizeof(stream));
}

int ov_gcm_open(uint8_t *out,const uint8_t key[32],const uint8_t nonce[12],
                const uint8_t *header,size_t header_size,const uint8_t *cipher,
                size_t cipher_size,const uint8_t tag[16])
{
    if (header_size>1024||cipher_size>1024) return 0;
    uint8_t keys[240], expected[16];
    expand_aes256(keys,key);
    make_tag(expected,keys,nonce,header,header_size,cipher,cipher_size);
    unsigned mismatch=0;
    for(unsigned i=0;i<16;i++) mismatch|=expected[i]^tag[i];
    if(!mismatch) counter_xor(out,keys,nonce,cipher,cipher_size);
    ov_wipe(keys,sizeof(keys)); ov_wipe(expected,sizeof(expected));
    return !mismatch;
}

int ov_gcm_seal(uint8_t *out,uint8_t tag[16],const uint8_t key[32],const uint8_t nonce[12],
                const uint8_t *header,size_t header_size,const uint8_t *plain,size_t plain_size)
{
    if (header_size>1024||plain_size>1024) return 0;
    uint8_t keys[240];
    expand_aes256(keys,key);
    counter_xor(out,keys,nonce,plain,plain_size);
    make_tag(tag,keys,nonce,header,header_size,out,plain_size);
    ov_wipe(keys,sizeof(keys));
    return 1;
}
