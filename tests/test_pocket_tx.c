#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../firmware/main/pocket_tx.h"

static void drain(pp_text_tx_t *tx,char *out,size_t *used,size_t budget){
    const uint8_t *bytes;
    size_t available=pp_text_tx_peek(tx,&bytes);
    if(available>budget)available=budget;
    memcpy(out+*used,bytes,available);*used+=available;
    assert(pp_text_tx_consume(tx,available));
}
int main(void){
    pp_text_tx_t tx;pp_text_tx_init(&tx);
    const char *hello="{\"type\":\"hello\"}\n",*first="{\"seq\":1}\n";
    assert(!pp_text_tx_offer(&tx,"unterminated",12,false));
    assert(!pp_text_tx_offer(&tx,NULL,1,false));
    assert(!pp_text_tx_consume(&tx,1));
    assert(pp_text_tx_offer(&tx,hello,strlen(hello),true));
    assert(pp_text_tx_offer(&tx,first,strlen(first),false));
    char output[1024]={0};size_t used=0;
    while(tx.completed<1)drain(&tx,output,&used,3);
    assert(strcmp(output,hello)==0);
    drain(&tx,output,&used,4); /* First IMU is partly inside the USB stream. */
    char latest[64];
    for(int sequence=2;sequence<=200;sequence++){
        const int n=snprintf(latest,sizeof(latest),"{\"seq\":%d}\n",sequence);
        assert(pp_text_tx_offer(&tx,latest,(size_t)n,false));
    }
    assert(tx.pending_length==strlen(latest));
    assert(tx.replaced==198);
    while(tx.length){
        /* Busy CDC writes of zero bytes must not lose or duplicate state. */
        assert(pp_text_tx_consume(&tx,0));
        drain(&tx,output,&used,5);
    }
    output[used]=0;
    char expected[128];snprintf(expected,sizeof(expected),"%s%s%s",hello,first,latest);
    assert(strcmp(output,expected)==0&&tx.completed==3);
    pp_text_tx_init(&tx);
    assert(pp_text_tx_offer(&tx,first,strlen(first),false));
    assert(pp_text_tx_offer(&tx,latest,strlen(latest),false));
    const uint8_t *bytes;assert(pp_text_tx_peek(&tx,&bytes)==strlen(latest));
    assert(memcmp(bytes,latest,strlen(latest))==0&&tx.replaced==1);
    puts("PocketPlasma telemetry TX tests passed: partial writes, priority Hello and latest IMU");
    return 0;
}
