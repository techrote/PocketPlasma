import {LED_BYTES} from './protocol.mjs';
import {linearBlendByte} from './terminal-sampling.mjs';

export const DEFAULT_MATRIX_LAYOUT=Object.freeze({rotation:0,mirrorX:false,mirrorY:false,serpentine:false});
export const COMMISSIONING_PATTERNS=Object.freeze([
  {id:'off',label:'All off',maxIndex:0},
  {id:'pixel',label:'Single pixel',maxIndex:63},
  {id:'rows',label:'One row',maxIndex:7},
  {id:'columns',label:'One column',maxIndex:7},
  {id:'rgb',label:'Red / green / blue',maxIndex:2},
  {id:'checker',label:'Checkerboard',maxIndex:1},
].map(pattern=>Object.freeze(pattern)));

export function validateMatrixLayout(layout=DEFAULT_MATRIX_LAYOUT){
  if(!layout||typeof layout!=='object'||Array.isArray(layout))throw new RangeError('matrix layout');
  const {rotation=0,mirrorX=false,mirrorY=false,serpentine=false}=layout;
  if(![0,90,180,270].includes(rotation)||![mirrorX,mirrorY,serpentine].every(v=>typeof v==='boolean'))throw new RangeError('matrix layout');
  return {rotation,mirrorX,mirrorY,serpentine};
}

export function mapMatrixFrame(rgb,layout=DEFAULT_MATRIX_LAYOUT){
  if(!(rgb instanceof Uint8Array)||rgb.length!==LED_BYTES)throw new RangeError('matrix frame');
  const {rotation,mirrorX,mirrorY,serpentine}=validateMatrixLayout(layout);
  const output=new Uint8Array(LED_BYTES);
  for(let y=0;y<8;y++)for(let x=0;x<8;x++){
    let column=mirrorX?7-x:x,row=mirrorY?7-y:y;
    if(rotation===90)[column,row]=[7-row,column];
    else if(rotation===180)[column,row]=[7-column,7-row];
    else if(rotation===270)[column,row]=[row,7-column];
    const source=(y*8+x)*3,target=(row*8+(serpentine&&row%2?7-column:column))*3;
    output[target]=rgb[source];output[target+1]=rgb[source+1];output[target+2]=rgb[source+2];
  }
  return output;
}

export function commissioningFrame(pattern,index=0){
  const definition=COMMISSIONING_PATTERNS.find(item=>item.id===pattern);
  if(!definition||!Number.isInteger(index)||index<0||index>definition.maxIndex)throw new RangeError('matrix test pattern');
  const output=new Uint8Array(LED_BYTES);
  for(let y=0;y<8;y++)for(let x=0;x<8;x++){
    const pixel=y*8+x;
    if(pattern==='rgb')output[pixel*3+index]=255;
    else if(pattern==='pixel'&&pixel===index||pattern==='rows'&&y===index||pattern==='columns'&&x===index||pattern==='checker'&&(x+y)%2===index){
      output[pixel*3]=output[pixel*3+1]=output[pixel*3+2]=255;
    }
  }
  return output;
}
export function dimRgb(rgb,brightness=0.18){
  if(!(rgb instanceof Uint8Array)||rgb.length!==LED_BYTES||!Number.isFinite(brightness)||brightness<0||brightness>0.25)throw new RangeError('unsafe LED frame');
  return Uint8Array.from(rgb,v=>Math.round(v*brightness));
}
export function previewFallback(motion,t){
  const rgb=new Uint8Array(LED_BYTES);
  for(let y=0;y<8;y++)for(let x=0;x<8;x++){
    const u=x/8,v=y/8,a=Math.sin(u*(9+6*motion.x)+t)+Math.sin(v*(11+5*motion.y)-t*.71);
    const b=Math.sin((u+v)*13+t*.5+a),i=(y*8+x)*3;
    rgb[i]=Math.round(128+110*Math.sin(a+t*.1));
    rgb[i+1]=Math.round(128+110*Math.sin(b+2.1));
    rgb[i+2]=Math.round(128+110*Math.sin(a+b+4.2));
  }
  return rgb;
}
export function paintPreview(canvas,rgb){
  const ctx=canvas.getContext('2d');if(!ctx)return;
  if(canvas.width!==8)canvas.width=8;
  if(canvas.height!==8)canvas.height=8;
  const image=ctx.createImageData(8,8);
  for(let i=0;i<64;i++){image.data[i*4]=rgb[i*3];image.data[i*4+1]=rgb[i*3+1];image.data[i*4+2]=rgb[i*3+2];image.data[i*4+3]=255;}
  ctx.putImageData(image,0,0);
}
export function matrixFrame(mode,motion,t,live,stale){
  if(mode==='live')return {rgb:live||previewFallback(motion,t),source:live?'live-xterm-background':'procedural fallback'};
  const rgb=new Uint8Array(LED_BYTES);
  if(mode==='motion'){
    const cx=3.5+3*motion.x,cy=3.5+3*motion.y;
    for(let y=0;y<8;y++)for(let x=0;x<8;x++){
      const k=Math.max(0,1-Math.hypot(x-cx,y-cy)/4),i=(y*8+x)*3;
      rgb[i]=Math.round(255*k*Math.max(0,motion.twist));rgb[i+1]=Math.round(190*k);rgb[i+2]=Math.round(255*k*(1-Math.max(0,motion.twist)));
    }
  }else if(mode==='palette'){
    for(let i=0;i<64;i++)for(let c=0;c<3;c++)rgb[i*3+c]=Math.round(127.5*(1+Math.sin(i/64*6.283+t+c*2.094)));
  }else if(mode==='status'){
    for(let i=0;i<64;i++){rgb[i*3]=stale?180:0;rgb[i*3+1]=stale?0:95;rgb[i*3+2]=stale?0:120;}
  }
  return {rgb,source:mode};
}
export function smoothRgb(previous,next,alpha=.45){
  if(!(next instanceof Uint8Array)||next.length!==LED_BYTES||!Number.isFinite(alpha)||alpha<0||alpha>1)throw new RangeError('LED smoothing');
  if(!previous)return next.slice();
  if(!(previous instanceof Uint8Array)||previous.length!==LED_BYTES)throw new RangeError('LED smoothing');
  // Blend in linear light using the sRGB transfer function. dimRgb remains the
  // final host brightness gate; no thermal or physical acceptance is implied.
  return Uint8Array.from(next,(v,i)=>linearBlendByte(previous[i],v,alpha));
}
