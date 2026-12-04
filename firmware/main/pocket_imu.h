#pragma once
#include <stdbool.h>
typedef struct {
    bool valid;
    float pitch,roll;
} pp_imu_state_t;
void pp_imu_reset(pp_imu_state_t *state);
float pp_angle_delta(float target,float current);
bool pp_imu_update(pp_imu_state_t *state,float ax,float ay,float az,
                   float gx,float gy,float gz,float dt,float *gravity);
