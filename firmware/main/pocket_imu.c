#include "pocket_imu.h"
#include <math.h>
#define DEG 57.295779513f
static float wrap(float value){
    float w=fmodf(value+180.f,360.f);
    if(w<0.f)w+=360.f;
    return w-180.f;
}
float pp_angle_delta(float target,float current){return wrap(target-current);}
void pp_imu_reset(pp_imu_state_t *s){*s=(pp_imu_state_t){0};}
bool pp_imu_update(pp_imu_state_t *s,float ax,float ay,float az,
                   float gx,float gy,float gz,float dt,float *gravity){
    if(!isfinite(ax)||!isfinite(ay)||!isfinite(az)||!isfinite(gx)||!isfinite(gy)||!isfinite(gz)||!isfinite(dt))
        return false;
    const float g=sqrtf(ax*ax+ay*ay+az*az);
    if(!isfinite(g)||g<.1f||g>16.f)return false;
    *gravity=g;
    if(dt<=0.f||dt>.2f)pp_imu_reset(s);
    const float p=atan2f(-ax,hypotf(ay,az))*DEG,r=atan2f(ay,az)*DEG;
    // Trust gravity only near 1g. Linear acceleration at ~1g remains ambiguous.
    const float trust=fmaxf(0.f,1.f-fabsf(g-1.f)/.35f);
    if(!s->valid){
        if(trust<.5f)return false;
        s->pitch=p;s->roll=r;s->valid=true;
        return true;
    }
    // Gravity-referenced complementary filter. Wrapped residual prevents a false
    // 360-degree correction. No magnetometer and no absolute yaw estimate.
    const float correction=(1.f-expf(-dt/.92f))*trust;
    const float predicted_pitch=wrap(s->pitch+gy*dt);
    const float predicted_roll=wrap(s->roll+gx*dt);
    s->pitch=wrap(predicted_pitch+correction*pp_angle_delta(p,predicted_pitch));
    s->roll=wrap(predicted_roll+correction*pp_angle_delta(r,predicted_roll));
    return true;
}
