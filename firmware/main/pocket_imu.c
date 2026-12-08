#include "pocket_imu.h"
#include <math.h>
#define DEG 57.295779513f
#define RAD .01745329252f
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
    ax/=g;ay/=g;az/=g;
    // Trust gravity only near 1g. Linear acceleration at ~1g remains ambiguous.
    const float trust=fmaxf(0.f,1.f-fabsf(g-1.f)/.35f);
    if(!s->valid){
        if(trust<.5f)return false;
        s->gravity_x=ax;s->gravity_y=ay;s->gravity_z=az;
        s->valid=true;
    }else{
        /* Rotate gravity in BODY coordinates by the inverse gyro rotation.
         * Independent Euler angle integration fails on combined rotations,
         * particularly near a 90-degree roll. A gravity vector uses all three
         * angular rates while deliberately keeping no absolute yaw state. */
        const float wx=gx*RAD,wy=gy*RAD,wz=gz*RAD;
        const float speed=hypotf(hypotf(wx,wy),wz);
        if(!isfinite(speed))return false;
        float x=s->gravity_x,y=s->gravity_y,z=s->gravity_z;
        if(speed>1e-7f){
            const float ux=wx/speed,uy=wy/speed,uz=wz/speed;
            const float c=cosf(speed*dt),sn=sinf(speed*dt),dot=ux*x+uy*y+uz*z;
            const float next_x=x*c+(y*uz-z*uy)*sn+ux*dot*(1.f-c);
            const float next_y=y*c+(z*ux-x*uz)*sn+uy*dot*(1.f-c);
            const float next_z=z*c+(x*uy-y*ux)*sn+uz*dot*(1.f-c);
            x=next_x;y=next_y;z=next_z;
        }
        const float correction=(1.f-expf(-dt/.92f))*trust;
        x+=(ax-x)*correction;y+=(ay-y)*correction;z+=(az-z)*correction;
        const float norm=hypotf(hypotf(x,y),z);
        if(!isfinite(norm)||norm<1e-6f)return false;
        s->gravity_x=x/norm;s->gravity_y=y/norm;s->gravity_z=z/norm;
    }
    s->pitch=atan2f(-s->gravity_x,hypotf(s->gravity_y,s->gravity_z))*DEG;
    s->roll=wrap(atan2f(s->gravity_y,s->gravity_z)*DEG);
    return true;
}
