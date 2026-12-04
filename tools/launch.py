"""Serve only the staged site over loopback; optional explicit ASCIIomium path."""
import argparse
import http.server
import subprocess
import threading
import webbrowser
from pathlib import Path

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--site',type=Path,default=Path(__file__).resolve().parents[1]/'build'/'site')
    cli.add_argument('--asciiomium',type=Path)
    cli.add_argument('--no-open',action='store_true')
    args=cli.parse_args()
    site=args.site.resolve()
    if not (site/'web'/'index.html').is_file():cli.error('site is not staged; run tools/prepare.py first')
    # SimpleHTTPRequestHandler uses the platform MIME database; explicitly cover modules and WASM.
    class SiteHandler(http.server.SimpleHTTPRequestHandler):
        extensions_map={**http.server.SimpleHTTPRequestHandler.extensions_map,'.mjs':'text/javascript','.js':'text/javascript','.wasm':'application/wasm'}
        def __init__(self,*a,**kw):super().__init__(*a,directory=str(site),**kw)
        def list_directory(self,path):
            self.send_error(403,'Directory listing disabled');return None
    with http.server.ThreadingHTTPServer(('127.0.0.1',8000),SiteHandler) as server:
        url='http://127.0.0.1:8000/web/'
        print('PocketPlasma:',url,flush=True)
        child=None
        if args.asciiomium:
            exe=args.asciiomium.resolve()
            if not exe.is_file():cli.error('ASCIIomium executable not found')
            child=subprocess.Popen([str(exe),'--url',url,'--width','1280','--height','800','--fps','15','--cef-fps','30','--colors','1024'])
        elif not args.no_open:
            threading.Thread(target=webbrowser.open,args=(url,),daemon=True).start()
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            if child and child.poll() is None:child.terminate()
if __name__=='__main__':main()
