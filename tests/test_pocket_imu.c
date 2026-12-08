#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "../firmware/main/pocket_imu.h"
#define RAD .01745329252f
static void roll_sample(pp_imu_state_t *s,float angle,float rate,float scale,float dt){
    float g=0;
    assert(pp_imu_update(s,0.f,scale*sinf(angle*RAD),scale*cosf(angle*RAD),rate,0.f,0.f,dt,&g));
}
static void compound_rotation(void){
    /* A board rolled 90 degrees then rotated around its BODY Z axis changes
     * gravity-referenced pitch. Gyro Z is not an absolute heading, but ignoring
     * its cross-axis contribution to tilt produces a large tracking error. */
    pp_imu_state_t state;pp_imu_reset(&state);
    roll_sample(&state,90.f,0.f,1.f,.02f);
    for(int i=1;i<=40;i++){
        const float angle=i*1.8f*RAD;
        float gravity=0;
        assert(pp_imu_update(&state,sinf(angle),cosf(angle),0.f,
                             0.f,0.f,90.f,.02f,&gravity));
    }
    const float error=fabsf(pp_angle_delta(state.pitch,-72.f));
    printf("synthetic cross-axis tilt error %.4f deg\n",error);
    assert(error<.5f);
    assert(fabsf(pp_angle_delta(state.roll,90.f))<.5f);
    /* A sampling interruption reinitializes from current trustworthy gravity. */
    roll_sample(&state,25.f,0.f,1.f,.5f);
    assert(fabsf(pp_angle_delta(state.roll,25.f))<.01f);
    assert(fabsf(state.pitch)<.01f);
}
static double direction_error(const float a[3],const float b[3]){
    const double x=(double)a[1]*b[2]-(double)a[2]*b[1];
    const double y=(double)a[2]*b[0]-(double)a[0]*b[2];
    const double z=(double)a[0]*b[1]-(double)a[1]*b[0];
    const double dot=(double)a[0]*b[0]+(double)a[1]*b[1]+(double)a[2]*b[2];
    return atan2(hypot(hypot(x,y),z),dot)*180.0/3.14159265358979323846;
}
static void correction_recovery(const float initial[3],const float target[3],float dt){
    pp_imu_state_t s;pp_imu_reset(&s);
    float g;
    assert(pp_imu_update(&s,initial[0],initial[1],initial[2],0,0,0,dt,&g));
    const double initial_error=direction_error(initial,target);
    double previous=initial_error,elapsed=0;
    while(elapsed<5.0){
        const float before[3]={s.gravity_x,s.gravity_y,s.gravity_z};
        assert(pp_imu_update(&s,target[0],target[1],target[2],0,0,0,dt,&g));
        const float after[3]={s.gravity_x,s.gravity_y,s.gravity_z};
        const double error=direction_error(after,target);
        elapsed+=dt;
        // Trustworthy stationary gravity should relax angular error with the
        // existing time constant, including from an upside-down estimate.
        assert(fabs(error-initial_error*exp(-elapsed/.92))<.025);
        assert(error<=previous+.001);
        assert(direction_error(before,after)<=180.0*(1-exp(-dt/.92))+.001);
        assert(fabs(hypot(hypot(after[0],after[1]),after[2])-1)<2e-6);
        assert(isfinite(s.pitch)&&isfinite(s.roll));
        previous=error;
    }
    assert(previous<.8);
}
static void full_sphere_correction(void){
    const float directions[][3]={{0,0,1},{0,0,-1},{1,0,0},{0,1,0},
        {.80178373f,.53452248f,.26726124f},{-.57735027f,.57735027f,-.57735027f}};
    const float intervals[]={.005f,.02f,.033f,.1f,.2f};
    for(unsigned i=0;i<sizeof(directions)/sizeof(directions[0]);i++){
        const float opposite[3]={-directions[i][0],-directions[i][1],-directions[i][2]};
        for(unsigned j=0;j<sizeof(intervals)/sizeof(intervals[0]);j++)
            correction_recovery(directions[i],opposite,intervals[j]);
    }
    const float upright[3]={0,0,1};
    // Both sides of the antipode, from tiny roundoff-scale offsets to 5 degrees.
    const float offsets[]={-5.f,-.1f,-.0000573f,.0000573f,.1f,5.f};
    for(unsigned i=0;i<sizeof(offsets)/sizeof(offsets[0]);i++){
        const float target[3]={sinf(offsets[i]*RAD),0,-cosf(offsets[i]*RAD)};
        correction_recovery(upright,target,.02f);
    }
    // This non-axis pair is just beyond the antipodal fallback threshold.
    // Float cancellation makes the cross product imperfectly perpendicular;
    // normalizing the tangent must retain the requested angular correction.
    pp_imu_state_t boundary;pp_imu_reset(&boundary);float boundary_g;
    const float a[3]={-.6313656152f,-.3826570886f,.6745005652f};
    const float b[3]={.6313647763f,.3826572519f,-.6745012578f};
    assert(pp_imu_update(&boundary,a[0],a[1],a[2],0,0,0,.2f,&boundary_g));
    const float before[3]={boundary.gravity_x,boundary.gravity_y,boundary.gravity_z};
    assert(pp_imu_update(&boundary,b[0],b[1],b[2],0,0,0,.2f,&boundary_g));
    const float after[3]={boundary.gravity_x,boundary.gravity_y,boundary.gravity_z};
    assert(fabs(direction_error(after,b)-direction_error(before,b)*exp(-.2/.92))<.0001);
    // A spherical fallback must not bypass the accelerometer trust gate.
    pp_imu_state_t s;pp_imu_reset(&s);float g;
    assert(pp_imu_update(&s,0,0,1,0,0,0,.02f,&g));
    for(int i=0;i<250;i++)assert(pp_imu_update(&s,0,0,-2,0,0,0,.02f,&g));
    const float unchanged[3]={s.gravity_x,s.gravity_y,s.gravity_z};
    assert(direction_error(unchanged,upright)<.001);
    assert(pp_imu_update(&s,0,0,-1.175f,0,0,0,.02f,&g));
    const float partial[3]={s.gravity_x,s.gravity_y,s.gravity_z};
    assert(fabs(direction_error(unchanged,partial)-180*(1-exp(-.02/.92))*.5)<.001);
    // A timing discontinuity still reinitializes instead of applying a long
    // extrapolation/correction, using the existing trustworthy-gravity gate.
    assert(pp_imu_update(&s,0,0,-1,0,0,0,.5f,&g));
    const float restarted[3]={s.gravity_x,s.gravity_y,s.gravity_z},down[3]={0,0,-1};
    assert(direction_error(restarted,down)<.001);
    puts("synthetic full-sphere correction: 30 antipodal and 6 near-antipodal recoveries passed");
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
    compound_rotation();
    full_sphere_correction();
    return 0;
}
