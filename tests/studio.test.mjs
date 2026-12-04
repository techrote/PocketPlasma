import assert from 'node:assert/strict';
import test from 'node:test';
import {MotionMapper,replayMotion,angleDelta,validateMapping} from '../web/pocket/motion.mjs';
import {COMPOSITIONS,DEFAULT_PRESET,validatePreset,MotionRecording} from '../web/pocket/studio.mjs';
import {matrixFrame,smoothRgb,dimRgb} from '../web/pocket/led.mjs';
const raw=(extra={})=>({roll:0,pitch:0,yawRate:0,boot:false,touch:0,shake:false,...extra});
test('wrapped roll, gains, dead zone and drift-free rate response',()=>{
  assert.equal(angleDelta(-179,179),2);
  const m=new MotionMapper();m.center(raw({roll:179}));
  assert.equal(m.update(raw({roll:-179}),0).motion.x,0);
  m.configure({roll:-1});assert.ok(m.update(raw({roll:-146}),50).motion.x<0);
  assert.throws(()=>m.update(raw(),49));
  assert.throws(()=>validateMapping({smoothing:0}));
  m.center(raw());m.update(raw({yawRate:200}),100);
  for(let t=150;t<1000;t+=50)m.update(raw(),t);
  assert.ok(Math.abs(m.filtered.twist)<.001);
});
test('recording deterministically reproduces calibrated motion',()=>{
  const rec=new MotionRecording();rec.start(100,{pitch:0,roll:0},{smoothing:100});
  for(let t=0;t<1000;t+=25)rec.capture(raw({roll:35*Math.sin(t/250),yawRate:50}),100+t);
  const session=rec.stop();
  assert.equal(session.frames.length,40);
  assert.deepEqual(replayMotion(session.frames,session.mapping,session.neutral),replayMotion(session.frames,session.mapping,session.neutral));
});
test('slow smoothing has less initial response than fast; both converge',()=>{
  const fast=new MotionMapper({smoothing:40}),slow=new MotionMapper({smoothing:180});
  assert.ok(fast.update(raw({roll:35}),0).motion.x>slow.update(raw({roll:35}),0).motion.x);
  for(let t=20;t<=1800;t+=20){fast.update(raw({roll:35}),t);slow.update(raw({roll:35}),t);}
  assert.ok(fast.filtered.x>.99&&slow.filtered.x>.99);
});
test('catalogue, preset validation and independent matrix modes',()=>{
  assert.equal(COMPOSITIONS.length,12);assert.equal(new Set(COMPOSITIONS.map(c=>c.name)).size,12);
  assert.equal(validatePreset(DEFAULT_PRESET).composition,0);
  assert.throws(()=>validatePreset({...DEFAULT_PRESET,composition:12}));
  const motion={x:.5,y:-.5,twist:.3,magnitude:.7},live=new Uint8Array(192).fill(255);
  assert.equal(matrixFrame('live',motion,1,live,false).source,'live-xterm-background');
  assert.equal(matrixFrame('live',motion,1,null,false).source,'procedural fallback');
  for(const mode of ['motion','palette','status'])assert.equal(matrixFrame(mode,motion,1,null,false).rgb.length,192);
  const smoothed=smoothRgb(new Uint8Array(192),live,.5);
  assert.ok(smoothed[0]>=180&&smoothed[0]<=181);
  assert.ok(Math.max(...dimRgb(smoothed))<=46);
});
