#include "pocket_protocol.h"
#include <string.h>
uint16_t pp_crc16(const uint8_t *data,size_t length){
  uint16_t crc=0xffff;
  for(size_t i=0;i<length;i++){
    crc^=(uint16_t)data[i]<<8;
    for(int b=0;b<8;b++)crc=(crc&0x8000u)?(uint16_t)((crc<<1)^0x1021u):(uint16_t)(crc<<1);
  }
  return crc;
}
void pp_parser_init(pp_led_parser_t *p){memset(p,0,sizeof(*p));}

/* Keep the earliest possible header after a damaged candidate. Never throw
 * away a following frame merely because the preceding packet was truncated.
 * Header-looking RGB bytes are considered only after framing/CRC failure. */
static bool possible_header(const uint8_t *b,size_t size){
  const uint8_t header[]={0xa5,0x5a,1,0x4c,0,0,192,0};
  for(size_t i=0;i<size&&i<sizeof(header);i++){
    if(i==4||i==5)continue; /* sequence bytes */
    if(b[i]!=header[i])return false;
  }
  return true;
}
static void recover(pp_led_parser_t *p){
  for(size_t start=1;start<p->length;start++){
    const size_t retained=p->length-start;
    if(possible_header(p->buffer+start,retained)){
      memmove(p->buffer,p->buffer+start,retained);
      p->length=retained;
      return;
    }
  }
  p->length=0;
}
bool pp_parser_byte(pp_led_parser_t *p,uint8_t value,uint8_t rgb[PP_RGB_BYTES]){
  if(p->length==0&&value!=0xa5)return false;
  if(p->length==1&&value!=0x5a){p->length=value==0xa5?1:0;return false;}
  p->buffer[p->length++]=value;
  if(p->length<=8&&!possible_header(p->buffer,p->length)){
    p->discarded++;recover(p);return false;
  }
  if(p->length<PP_FRAME_LEN)return false;
  const uint8_t *b=p->buffer;
  const uint16_t want=pp_crc16(b+2,PP_FRAME_LEN-4);
  const uint16_t got=(uint16_t)b[PP_FRAME_LEN-2]|((uint16_t)b[PP_FRAME_LEN-1]<<8);
  if(want!=got){p->discarded++;recover(p);return false;}
  p->length=0;
  const uint16_t seq=(uint16_t)b[4]|((uint16_t)b[5]<<8);
  if(p->have_sequence){const uint16_t delta=(uint16_t)(seq-p->last_sequence);
    if(delta==0||delta>=32768u){p->discarded++;return false;}}
  p->last_sequence=seq;p->have_sequence=true;
  memcpy(rgb,b+8,PP_RGB_BYTES);p->accepted++;return true;
}
