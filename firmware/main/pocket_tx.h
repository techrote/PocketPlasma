#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define PP_TEXT_CAPACITY 256u

/* One active record plus one newest waiting record. A partially transmitted
 * line is finished before another begins, so a short CDC write cannot splice
 * two JSON objects together. A Hello is kept ahead of replaceable IMU data. */
typedef struct {
    uint8_t active[PP_TEXT_CAPACITY], pending[PP_TEXT_CAPACITY];
    size_t length, offset, pending_length;
    bool priority, pending_priority;
    uint32_t completed, replaced;
} pp_text_tx_t;

void pp_text_tx_init(pp_text_tx_t *tx);
bool pp_text_tx_offer(pp_text_tx_t *tx,const char *record,size_t size,bool priority);
size_t pp_text_tx_peek(const pp_text_tx_t *tx,const uint8_t **bytes);
bool pp_text_tx_consume(pp_text_tx_t *tx,size_t written);
