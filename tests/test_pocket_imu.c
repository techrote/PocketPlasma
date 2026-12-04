#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "../firmware/main/pocket_imu.h"
#define RAD .01745329252f
static void roll_sample(pp_imu_state_t *s,float angle,float rate,float scale,float dt){
    float g=0;
    assert(pp_imu_update(s,0.f,scale*sinf(angle*RAD),scale*cosf(angle*RAD),rate,0.f,0.f,dt,&g));
}
int main(void){
    pp_imu_state_t s;pp_imu_reset(&s);
    roll_sample(&s,0.f,0.f,1.f,.02f);
    for(int i=1;i<=50;i++)roll_sample(&s,i*1.8f,90.f,1.f,.02f);
    const float tracking=fabsf(pp_angle_delta(s.roll,90.f));
    assert(tracking<.5f);
    pp_imu_reset(&s);roll_sample(&s,0.f,0.f,1.f,.033f);
    float fixed=0.f;
    for(int i=0;i<30;i++){roll_sample(&s,60.f,0.f,2.f,.033f);fixed=.965f*fixed+.035f*60.f;}
    const float adaptive=fabsf(s.roll);
    assert(adaptive<.01f&&fixed>30.f);
    for(int i=0;i<300;i++)roll_sample(&s,0.f,1.f,1.f,.033f);
    const float bias=fabsf(s.roll);
    assert(bias<1.1f);
    pp_imu_reset(&s);roll_sample(&s,179.f,0.f,1.f,.02f);
    roll_sample(&s,-179.f,100.f,1.f,.02f);
    assert(fabsf(pp_angle_delta(s.roll,-179.f))<.1f);
    float g;
    assert(!pp_imu_update(&s,NAN,0,1,0,0,0,.03f,&g));
    pp_imu_reset(&s);assert(!pp_imu_update(&s,0,0,2,0,0,0,.03f,&g));
    printf("synthetic roll tracking error %.4f deg; 2g false tilt fixed %.3f adaptive %.3f; static 1dps bias %.3f deg\n",tracking,fixed,adaptive,bias);
    return 0;
}
