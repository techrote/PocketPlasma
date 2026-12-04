/* Appended to the staged PlasmaTerm browser module. */
(() => {
  function sampleRgb(cell){
    // Upstream compile_palette emits ESC[48;2;r;g;bm followed by spaces.
    // Read BACKGROUND, never the default foreground of a blank glyph.
    const mode=cell?.getBgColorMode?.(),code=cell?.getBgColor?.();
    if(mode===0x3000000&&Number.isInteger(code))return [(code>>>16)&255,(code>>>8)&255,code&255];
    if(mode===0x2000000&&Number.isInteger(code)&&code>=16&&code<=231){
      const n=code-16,cube=[0,95,135,175,215,255];
      return [cube[Math.floor(n/36)],cube[Math.floor(n%36/6)],cube[n%6]];
    }
    if(mode===0x2000000&&code>=232&&code<=255)return Array(3).fill(8+10*(code-232));
    return null;
  }
  function sampleGrid(width,height){
    if(!runtimeReady||!metrics.presentedFrames||terminalWriting)return null;
    const buffer=terminal.buffer.active,out=new Uint8Array(width*height*3);let valid=0;
    for(let y=0;y<height;y++){
      const line=buffer.getLine(buffer.viewportY+Math.min(terminal.rows-1,Math.floor((y+.5)*terminal.rows/height)));
      for(let x=0;x<width;x++){
        const rgb=sampleRgb(line?.getCell(Math.min(terminal.cols-1,Math.floor((x+.5)*terminal.cols/width))));
        if(rgb){out.set(rgb,(y*width+x)*3);valid++;}
      }
    }
    return valid>=width*height/2?out:null;
  }
  window.__pocketPlasmaBridge=Object.freeze({
    get ready(){return runtimeReady;},
    motion(data){
      if(!runtimeReady||!data||!['x','y','twist','magnitude'].every(k=>typeof data[k]==='number'&&Number.isFinite(data[k])&&Math.abs(data[k])<=1))return false;
      worker.postMessage({type:'pocketMotion',motion:data});return true;
    },
    composition(mode,intensity,scale){
      if(!runtimeReady||!Number.isInteger(mode)||mode<0||mode>=12||!Number.isFinite(intensity)||intensity<0||intensity>2||!Number.isFinite(scale)||scale<.5||scale>2)return false;
      worker.postMessage({type:'pocketComposition',mode,intensity,scale});return true;
    },
    command(action){
      const key={randomize:'P',next:'I',previous:'K'}[action];
      if(!key||!runtimeReady)return false;
      worker.postMessage({type:'pocketCommand',key});return true;
    },
    sampleLed(){return sampleGrid(8,8);},
    capture(){
      const width=Math.min(320,terminal.cols),height=Math.min(240,terminal.rows);
      const rgb=sampleGrid(width,height);return rgb?{width,height,rgb}:null;
    }
  });
})();
