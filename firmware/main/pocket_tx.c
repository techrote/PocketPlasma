#include "pocket_tx.h"
#include <string.h>

void pp_text_tx_init(pp_text_tx_t *tx){memset(tx,0,sizeof(*tx));}

bool pp_text_tx_offer(pp_text_tx_t *tx,const char *record,size_t size,bool priority){
    if(!record||size==0||size>PP_TEXT_CAPACITY||record[size-1]!='\n')return false;
    if(tx->length==0||(!tx->priority&&tx->offset==0)){
        if(tx->length)tx->replaced++;
        memcpy(tx->active,record,size);
        tx->length=size;tx->offset=0;tx->priority=priority;
        return true;
    }
    if(tx->pending_length&&tx->pending_priority&&!priority){
        tx->replaced++;return false;
    }
    if(tx->pending_length)tx->replaced++;
    memcpy(tx->pending,record,size);
    tx->pending_length=size;tx->pending_priority=priority;
    return true;
}

size_t pp_text_tx_peek(const pp_text_tx_t *tx,const uint8_t **bytes){
    *bytes=tx->active+tx->offset;
    return tx->length-tx->offset;
}

bool pp_text_tx_consume(pp_text_tx_t *tx,size_t written){
    if(written>tx->length-tx->offset)return false;
    if(tx->length==0)return written==0;
    tx->offset+=written;
    if(tx->offset==tx->length){
        tx->completed++;
        tx->length=tx->pending_length;tx->offset=0;
        tx->priority=tx->pending_priority;
        if(tx->pending_length)memcpy(tx->active,tx->pending,tx->pending_length);
        tx->pending_length=0;tx->pending_priority=false;
    }
    return true;
}
