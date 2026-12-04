import {DEFAULT_MAPPING,validateMapping} from './motion.mjs';
const names=['Original plasma','Spectral tides','Cellular interference','Vortex garden','Kaleidoscope','Julia orbit','Ripple basin','Gravity lenses','Woven turbulence','Echo lattice','Solar filaments','Polar aurora'];
export const COMPOSITIONS=Object.freeze(names.map((name,id)=>Object.freeze({id,name,mapping:Object.freeze({...DEFAULT_MAPPING,smoothing:id===3?55:id===9?180:90,curve:id===5?1.5:1})})));
export const DEFAULT_PRESET=Object.freeze({composition:0,intensity:1,scale:1,mapping:DEFAULT_MAPPING,led:'live',shake:'composition'});
export function validatePreset(p){
  if(!p||!Number.isInteger(p.composition)||p.composition<0||p.composition>=COMPOSITIONS.length)throw new RangeError('composition');
  if(!Number.isFinite(p.intensity)||p.intensity<0||p.intensity>2||!Number.isFinite(p.scale)||p.scale<.5||p.scale>2)throw new RangeError('parameters');
  if(!['live','motion','palette','status'].includes(p.led)||!['composition','palette','randomize','off'].includes(p.shake))throw new RangeError('mode');
  return {composition:p.composition,intensity:p.intensity,scale:p.scale,mapping:validateMapping(p.mapping),led:p.led,shake:p.shake};
}
export function loadPreset(storage){try{return validatePreset(JSON.parse(storage.getItem('pocket-studio-v2')));}catch{return validatePreset(DEFAULT_PRESET);}}
export class MotionRecording{
  constructor(){this.frames=[];this.started=null;this.active=false;}
  start(now,neutral,mapping){this.frames=[];this.started=now;this.active=true;this.neutral={...neutral};this.mapping=validateMapping(mapping);}
  capture(sample,now){
    if(!this.active)return;
    if(this.frames.length>=18000||now-this.started>600000){this.active=false;return;}
    this.frames.push({ms:Math.max(0,now-this.started),sample:{...sample}});
  }
  stop(){this.active=false;return {schema:'pocket-motion-v1',neutral:this.neutral,mapping:this.mapping,frames:this.frames};}
}
export function download(name,blob){
  const a=document.createElement('a'),url=URL.createObjectURL(blob);a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
