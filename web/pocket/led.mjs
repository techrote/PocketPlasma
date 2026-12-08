import {LED_BYTES} from './protocol.mjs';
import {linearBlendByte} from './terminal-sampling.mjs';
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
