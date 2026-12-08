// Six-axis mapping. Gyro Z is a rate, never an absolute heading.
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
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
const axis=(deg,p)=>Math.sign(deg)*Math.pow(clamp((Math.abs(deg)-p.deadzone)/(p.range-p.deadzone),0,1),p.curve);
export class MotionMapper{
  constructor(mapping){this.mapping=validateMapping(mapping);this.neutral={pitch:0,roll:0};this.lastShake=-Infinity;this.idle();}
  configure(mapping){this.mapping=validateMapping(mapping);}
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
    const dt=this.last===null?40:clamp(now-this.last,0,250),a=1-Math.exp(-dt/map.smoothing);
    this.last=now;
    for(const k of Object.keys(desired))this.filtered[k]+=(desired[k]-this.filtered[k])*a;
    const touch=p.touch&3,previous=!!(touch&1)&&!(this.touch&1),next=!!(touch&2)&&!(this.touch&2);
    this.touch=touch;
    const rising=!!p.shake&&!this.shakeHeld;this.shakeHeld=!!p.shake;
    const shake=rising&&now-this.lastShake>=1800;if(shake)this.lastShake=now;
    return {motion:{...this.filtered},recenter,previous,next,shake};
  }
  idle(){this.filtered={x:0,y:0,twist:0,magnitude:0};this.last=null;this.touch=0;this.shakeHeld=false;this.bootHeld=false;return {...this.filtered};}
}
export function replayMotion(frames,mapping,neutral={pitch:0,roll:0}){
  if(!Array.isArray(frames)||frames.length>18000)throw new RangeError('replay size');
  const m=new MotionMapper(mapping);m.center(neutral);
  return frames.map(({sample,ms})=>m.update(sample,ms));
}
