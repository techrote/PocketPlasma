#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include "../firmware/main/pocket_protocol.h"
static void make(uint16_t seq,uint8_t out[PP_FRAME_LEN]){
  out[0]=0xa5;out[1]=0x5a;out[2]=1;out[3]=0x4c;
  out[4]=(uint8_t)seq;out[5]=(uint8_t)(seq>>8);out[6]=192;out[7]=0;
  for(int i=0;i<192;i++)out[i+8]=(uint8_t)i;
  uint16_t c=pp_crc16(out+2,PP_FRAME_LEN-4);
  out[200]=(uint8_t)c;out[201]=(uint8_t)(c>>8);
}
static int feed(pp_led_parser_t *p,const uint8_t *data,size_t size,uint8_t *rgb){
  int accepted=0;
  for(size_t i=0;i<size;i++){
    accepted+=pp_parser_byte(p,data[i],rgb);
    assert(p->length<PP_FRAME_LEN);
  }
  return accepted;
}
static void recovery(void){
  uint8_t damaged[PP_FRAME_LEN],next[PP_FRAME_LEN],rgb[PP_RGB_BYTES];
  /* Every single-byte deletion and insertion must recover the very next
   * intact frame, not wait for an additional historic packet. */
  for(size_t at=0;at<PP_FRAME_LEN;at++){
    pp_led_parser_t p;pp_parser_init(&p);make(1,damaged);make(2,next);
    (void)feed(&p,damaged,at,rgb);
    (void)feed(&p,damaged+at+1,PP_FRAME_LEN-at-1,rgb);
    assert(feed(&p,next,PP_FRAME_LEN,rgb)==1&&p.last_sequence==2);
    pp_parser_init(&p);make(1,damaged);
    (void)feed(&p,damaged,at,rgb);
    (void)pp_parser_byte(&p,0xff,rgb);
    (void)feed(&p,damaged+at,PP_FRAME_LEN-at,rgb);
    assert(feed(&p,next,PP_FRAME_LEN,rgb)==1&&p.last_sequence==2);
  }
  for(size_t cut=1;cut<PP_FRAME_LEN;cut++){
    pp_led_parser_t p;pp_parser_init(&p);make(1,damaged);make(2,next);
    assert(feed(&p,damaged,cut,rgb)==0);
    assert(feed(&p,next,PP_FRAME_LEN,rgb)==1&&p.last_sequence==2);
  }
  /* Payload magic is data in a correctly framed packet. */
  pp_led_parser_t p;pp_parser_init(&p);make(40,next);
  for(size_t at=8;at<190;at+=8){next[at]=0xa5;next[at+1]=0x5a;}
  const uint16_t crc=pp_crc16(next+2,PP_FRAME_LEN-4);
  next[200]=(uint8_t)crc;next[201]=(uint8_t)(crc>>8);
  assert(feed(&p,next,PP_FRAME_LEN,rgb)==1);
  assert(rgb[0]==0xa5&&rgb[1]==0x5a);
  /* Deterministic noisy framing, bounded storage, and sequence wrap. */
  uint32_t random=0x5a17u;
  for(uint32_t round=0;round<10000;round++){
    for(unsigned n=0;n<23;n++){
      random=random*1664525u+1013904223u;
      (void)pp_parser_byte(&p,(uint8_t)(random>>24),rgb);
      assert(p.length<PP_FRAME_LEN);
    }
    make((uint16_t)(41u+round),next);
    assert(feed(&p,next,PP_FRAME_LEN,rgb)==1);
  }
}
int main(void){
  assert(pp_crc16((const uint8_t*)"123456789",9)==0x29b1);
  pp_led_parser_t p;pp_parser_init(&p);
  uint8_t frame[PP_FRAME_LEN],rgb[PP_RGB_BYTES];make(65535,frame);
  int complete=0;
  for(unsigned i=0;i<PP_FRAME_LEN;i++)complete+=pp_parser_byte(&p,frame[i],rgb);
  assert(complete==1&&rgb[0]==0&&rgb[191]==191);
  for(unsigned i=0;i<PP_FRAME_LEN;i++)assert(!pp_parser_byte(&p,frame[i],rgb));
  make(0,frame);
  for(unsigned i=0;i<PP_FRAME_LEN-1;i++)assert(!pp_parser_byte(&p,frame[i],rgb));
  assert(pp_parser_byte(&p,frame[PP_FRAME_LEN-1],rgb));
  make(1,frame);frame[19]^=1;
  for(unsigned i=0;i<PP_FRAME_LEN;i++)assert(!pp_parser_byte(&p,frame[i],rgb));
  assert(p.accepted==2&&p.discarded==2);
  recovery();
  puts("PocketPlasma native parser tests passed: corruption recovery + 10000 noisy frames");return 0;
}
