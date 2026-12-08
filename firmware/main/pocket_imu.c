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
static void correct_gravity(float *x,float *y,float *z,float ax,float ay,float az,float gain){
    const float px=*x,py=*y,pz=*z;
    const float dot=fmaxf(-1.f,fminf(1.f,px*ax+py*ay+pz*az));
    const float cx=py*az-pz*ay,cy=pz*ax-px*az,cz=px*ay-py*ax;
    const float sine=hypotf(hypotf(cx,cy),cz);
    if(sine<1e-6f&&dot>=0.f){
        // Nearly aligned vectors need no ill-conditioned tangent division.
        *x+=(ax-px)*gain;*y+=(ay-py)*gain;*z+=(az-pz)*gain;
        return;
    }
    float tx,ty,tz;
    if(sine>=1e-6f){
        // (predicted x measured) x predicted points along the shortest arc.
        tx=cy*pz-cz*py;
        ty=cz*px-cx*pz;
        tz=cx*py-cy*px;
    }else{
        // Antipodes have no unique correction arc. Cross with the least-aligned
        // basis axis for a deterministic, well-conditioned perpendicular path.
        if(fabsf(px)<=fabsf(py)&&fabsf(px)<=fabsf(pz)){tx=0;ty=pz;tz=-py;}
        else if(fabsf(py)<=fabsf(pz)){tx=-pz;ty=0;tz=px;}
        else{tx=py;ty=-px;tz=0;}
    }
    // Normalize both paths: near-antipodal float cancellation can make the
    // computed cross product slightly non-perpendicular to the prediction.
    const float norm=hypotf(hypotf(tx,ty),tz);
    tx/=norm;ty/=norm;tz/=norm;
    // Apply the existing complementary gain to angular error. Normalized
    // linear interpolation stalls forever at exactly opposite directions.
    const float angle=atan2f(sine,dot)*gain,c=cosf(angle),sn=sinf(angle);
    *x=px*c+tx*sn;*y=py*c+ty*sn;*z=pz*c+tz*sn;
}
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
        const float predicted_norm=hypotf(hypotf(x,y),z);
        if(!isfinite(predicted_norm)||predicted_norm<1e-6f)return false;
        x/=predicted_norm;y/=predicted_norm;z/=predicted_norm;
        const float correction=(1.f-expf(-dt/.92f))*trust;
        if(correction>0.f)correct_gravity(&x,&y,&z,ax,ay,az,correction);
        const float norm=hypotf(hypotf(x,y),z);
        if(!isfinite(norm)||norm<1e-6f)return false;
        s->gravity_x=x/norm;s->gravity_y=y/norm;s->gravity_z=z/norm;
    }
    s->pitch=atan2f(-s->gravity_x,hypotf(s->gravity_y,s->gravity_z))*DEG;
    s->roll=wrap(atan2f(s->gravity_y,s->gravity_z)*DEG);
    return true;
}
