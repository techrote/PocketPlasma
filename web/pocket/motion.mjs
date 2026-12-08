// Six-axis mapping. Gyro Z is a rate, never an absolute heading.
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const MAX_FILTER_DT_MS=250, SHAKE_COOLDOWN_MS=1800;
export const DEFAULT_MAPPING=Object.freeze({deadzone:3,range:35,smoothing:90,curve:1,roll:1,pitch:1,twist:1});
export function validateMapping(m={}){
  if(!m||typeof m!=='object'||Array.isArray(m))throw new RangeError('mapping');
  const p={...DEFAULT_MAPPING,...m};
  for(const [k,lo,hi] of [['deadzone',0,15],['range',20,90],['smoothing',20,500],['curve',.5,3],['roll',-2,2],['pitch',-2,2],['twist',-2,2]]){
    if(!Number.isFinite(p[k])||p[k]<lo||p[k]>hi)throw new RangeError(k);
  }
  return Object.fromEntries(Object.keys(DEFAULT_MAPPING).map(k=>[k,p[k]]));
}
export function angleDelta(a,b){return (((a-b+180)%360)+360)%360-180;}
export function validateMapperState(state){
  if(!state||Array.isArray(state)||state.schema!=='pocket-mapper-state-v1'||!state.filtered||Array.isArray(state.filtered)
      ||!['x','y','twist'].every(key=>Number.isFinite(state.filtered[key])&&Math.abs(state.filtered[key])<=1)
      ||!Number.isFinite(state.filtered.magnitude)||state.filtered.magnitude<0||state.filtered.magnitude>1
      ||!(state.sampleAgeMs===null||Number.isFinite(state.sampleAgeMs)&&state.sampleAgeMs>=0&&state.sampleAgeMs<=MAX_FILTER_DT_MS)
      ||!Number.isFinite(state.shakeCooldownMs)||state.shakeCooldownMs<0||state.shakeCooldownMs>SHAKE_COOLDOWN_MS
      ||typeof state.bootHeld!=='boolean'||typeof state.shakeHeld!=='boolean'
      ||!Number.isInteger(state.touch)||state.touch<0||state.touch>3)throw new RangeError('initial mapper state');
  return {schema:'pocket-mapper-state-v1',
    filtered:Object.fromEntries(['x','y','twist','magnitude'].map(key=>[key,state.filtered[key]])),
    sampleAgeMs:state.sampleAgeMs,shakeCooldownMs:state.shakeCooldownMs,
    bootHeld:state.bootHeld,shakeHeld:state.shakeHeld,touch:state.touch};
}
const axis=(deg,p)=>Math.sign(deg)*Math.pow(clamp((Math.abs(deg)-p.deadzone)/(p.range-p.deadzone),0,1),p.curve);
export class MotionMapper{
  constructor(mapping){this.mapping=validateMapping(mapping);this.neutral={pitch:0,roll:0};this.lastShake=-Infinity;this.idle();}
  configure(mapping){this.mapping=validateMapping(mapping);}
  snapshot(now){
    if(!Number.isFinite(now)||now<0||this.last!==null&&now<this.last||now<this.lastShake)throw new RangeError('snapshot time');
    // The filter already caps long sample gaps at 250ms. The remaining shake
    // cooldown is enough to preserve event timing without serializing a host
    // performance-clock origin or an Infinity sentinel.
    return validateMapperState({schema:'pocket-mapper-state-v1',filtered:this.filtered,
      sampleAgeMs:this.last===null?null:Math.min(MAX_FILTER_DT_MS,now-this.last),
      shakeCooldownMs:Math.max(0,SHAKE_COOLDOWN_MS-(now-this.lastShake)),
      bootHeld:this.bootHeld,shakeHeld:this.shakeHeld,touch:this.touch});
  }
  restoreState(value,now=0){
    if(!Number.isFinite(now)||now<0)throw new RangeError('restore time');
    const state=validateMapperState(value);
    this.filtered={...state.filtered};
    this.last=state.sampleAgeMs===null?null:now-state.sampleAgeMs;
    this.lastShake=now-(SHAKE_COOLDOWN_MS-state.shakeCooldownMs);
    this.bootHeld=state.bootHeld;this.shakeHeld=state.shakeHeld;this.touch=state.touch;
  }
  center(p){
    if(!p||![p.pitch,p.roll].every(value=>Number.isFinite(value)&&Math.abs(value)<=180))throw new RangeError('neutral');
    this.neutral={pitch:p.pitch,roll:p.roll};
    this.filtered={x:0,y:0,twist:0,magnitude:0};this.last=null;
  }
  update(p,now){
    if(!p||![p.pitch,p.roll,p.yawRate,now].every(Number.isFinite))throw new RangeError('IMU not finite');
    if(Math.abs(p.pitch)>180||Math.abs(p.roll)>180||Math.abs(p.yawRate)>4000||now<0)throw new RangeError('IMU out of range');
    if(this.last!==null&&now<this.last)throw new RangeError('nonmonotonic motion time');
    const recenter=!!p.boot&&!this.bootHeld;this.bootHeld=!!p.boot;
    if(recenter)this.center(p);
    const map=this.mapping;
    const x=clamp(axis(angleDelta(p.roll,this.neutral.roll),map)*map.roll,-1,1);
    const y=clamp(axis(angleDelta(p.pitch,this.neutral.pitch),map)*map.pitch,-1,1);
    const twist=clamp(p.yawRate/200*map.twist,-1,1);
    const desired={x,y,twist,magnitude:clamp(Math.hypot(x,y),0,1)};
    const dt=this.last===null?40:clamp(now-this.last,0,MAX_FILTER_DT_MS),a=1-Math.exp(-dt/map.smoothing);
    this.last=now;
    for(const k of Object.keys(desired))this.filtered[k]+=(desired[k]-this.filtered[k])*a;
    const touch=p.touch&3,previous=!!(touch&1)&&!(this.touch&1),next=!!(touch&2)&&!(this.touch&2);
    this.touch=touch;
    const rising=!!p.shake&&!this.shakeHeld;this.shakeHeld=!!p.shake;
    const shake=rising&&now-this.lastShake>=SHAKE_COOLDOWN_MS;if(shake)this.lastShake=now;
    return {motion:{...this.filtered},recenter,previous,next,shake};
  }
  idle(){this.filtered={x:0,y:0,twist:0,magnitude:0};this.last=null;this.touch=0;this.shakeHeld=false;this.bootHeld=false;return {...this.filtered};}
}
export function replayMotion(frames,mapping,neutral={pitch:0,roll:0},initialState){
  if(!Array.isArray(frames)||frames.length>18000)throw new RangeError('replay size');
  const m=new MotionMapper(mapping);m.center(neutral);
  if(initialState!==undefined)m.restoreState(initialState);
  return frames.map(({sample,ms})=>m.update(sample,ms));
}
