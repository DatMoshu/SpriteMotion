"""Wardrobe: browse local 3D client models, dress the animated UO character, save outfits and export sprites.

    python tools/wardrobe/run.py [--port 8776] [--folder "D:/.../Models"] [--no-browser]

Everything stays on this computer: models are only read from the chosen folder, and converted files, outfits and exports go
to SPRITEMOTION_WORK_ROOT/wardrobe. Works without any model folder too, with the bundled CC0 starter items.
"""
import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, unquote, urlsplit
import webbrowser

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from wardrobe import LAYERS, Wardrobe                                   # noqa: E402

_spec = importlib.util.spec_from_file_location('local_guard', ROOT/'common/local_guard.py')
local_guard = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(local_guard)
SHARED = {'fit-rules.mjs': ROOT/'common/web/fit-rules.mjs', 'history.mjs': ROOT/'tools/fit-lab/web/history.mjs'}
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.glb': 'model/gltf-binary', '.png': 'image/png',
         '.gif': 'image/gif', '.json': 'application/json', '.vd': 'application/octet-stream'}
PICK = "import tkinter,tkinter.filedialog as d;r=tkinter.Tk();r.withdraw();r.attributes('-topmost',True);print(d.askdirectory(title='Choose the Models folder of the 3D client',mustexist=True))"


def handler(wardrobe):
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args): pass
        def list_directory(self, path): self.send_error(404)

        def reply(self, code, body, kind='application/json', cache=False):
            if not isinstance(body, bytes): body = json.dumps(body).encode()
            self.send_response(code); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'private, max-age=31536000, immutable' if cache else 'no-store'); self.end_headers()
            if self.command != 'HEAD': self.wfile.write(body)

        def file(self, base, relative, cache=False):
            path = (Path(base)/relative).resolve()
            if not path.is_relative_to(Path(base).resolve()) or not path.is_file(): return self.reply(404, {'error': 'Not found'})
            self.reply(200, path.read_bytes(), TYPES.get(path.suffix, 'application/octet-stream'), cache)

        def guarded(self, work, require_origin=False):
            if not local_guard.is_local(self.headers, self.server.server_port, require_origin): return self.reply(403, {'error': 'Local requests only.'})
            try: work()
            except FileExistsError as error: self.reply(409, {'error': str(error)})
            except (ValueError, KeyError, TypeError) as error: self.reply(400, {'error': str(error) if isinstance(error, ValueError) else 'The request was incomplete.'})
            except (ConnectionError, BrokenPipeError): pass
            except OSError as error: self.reply(500, {'error': str(error)})

        def do_GET(self): self.guarded(self.get)
        do_HEAD = do_GET

        def get(self):
            url = urlsplit(self.path); path, query = unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()}
            if path == '/api/state':
                state = wardrobe.library.state(); del state['items']
                return self.reply(200, {'library': state, 'starters': list(wardrobe.starters.values()), 'layers': LAYERS['layers'], 'draw_order': LAYERS['draw_order'], 'outfits': wardrobe.outfits(), 'thumbs': [p.stem for p in (wardrobe.home/'thumbs').glob('*.png')], 'player': wardrobe.ensure_player()})
            if path == '/api/library': return self.reply(200, wardrobe.library.state(int(query.get('since', 0))))
            if path.startswith('/api/job/'): return self.reply(200, wardrobe.job(path[9:]))
            if path == '/api/outfits': return self.reply(200, wardrobe.outfits())
            if path.startswith('/api/outfit/'): return self.reply(200, wardrobe.load(path[12:]))
            if path.startswith('/media/model/'): return self.reply(200, wardrobe.preview(path[13:].removesuffix('.glb'), query.get('motion')), TYPES['.glb'])
            if path.startswith('/media/thumb/'): return self.file(wardrobe.home/'thumbs', path[13:])
            if path.startswith('/media/fitted/'): return self.file(wardrobe.player/'items', path[14:], cache=True)
            if path.startswith('/media/player/'): return self.file(wardrobe.player, path[14:])
            if path.startswith('/media/export/'):
                name, _, rest = path[14:].partition('/'); return self.file(wardrobe.home/'exports'/name/'finished', rest)
            if path[1:] in SHARED: return self.file(SHARED[path[1:]].parent, path[1:])
            self.file(HERE/'web', path.lstrip('/') or 'index.html')

        @local_guard.reads_body
        def do_POST(self): self.guarded(self.post, require_origin=True)

        def post(self):
            path = urlsplit(self.path).path; size = int(self.headers.get('Content-Length', 0))
            if not 0 < size <= 1_000_000: raise ValueError('The request is empty or too large.')
            raw = self.rfile.read(size)
            if path.startswith('/api/thumb/'):
                name = path[11:]; wardrobe.entry(name)
                if raw[:8] != b'\x89PNG\r\n\x1a\n' or size > 200_000: raise ValueError('A thumbnail must be a small PNG.')
                folder = wardrobe.home/'thumbs'; folder.mkdir(parents=True, exist_ok=True); (folder/f'{name}.png').write_bytes(raw); return self.reply(200, {})
            if self.headers.get_content_type() != 'application/json': raise ValueError('Expected JSON.')
            data = json.loads(raw)
            if not isinstance(data, dict): raise ValueError('Expected a JSON object.')
            if path == '/api/library/open': return self.reply(200, {k: v for k, v in wardrobe.open(data['folder']).items() if k != 'items'})
            if path == '/api/library/pick':
                chosen = subprocess.run([sys.executable, '-c', PICK], capture_output=True, text=True).stdout.strip()
                return self.reply(200, {'folder': chosen})
            if path == '/api/equip': return self.reply(200, wardrobe.equip(data))
            if path == '/api/outfit': return self.reply(200, wardrobe.save(data['outfit'], bool(data.get('replace'))))
            if path == '/api/export': return self.reply(202, wardrobe.export(data))
            if path == '/api/reveal':
                folder = (wardrobe.home/'exports'/str(data['name'])/'finished').resolve()
                if not folder.is_relative_to((wardrobe.home/'exports').resolve()) or not folder.is_dir(): raise ValueError('Export the outfit first.')
                if os.name == 'nt': os.startfile(folder)
                else: subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)])
                return self.reply(200, {'folder': str(folder)})
            self.reply(404, {'error': 'Not found'})
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=8776); parser.add_argument('--folder', help='Models folder of the 3D client'); parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args(); wardrobe = Wardrobe()
    if args.folder:
        try: wardrobe.open(args.folder)
        except ValueError as error: raise SystemExit(str(error))
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler(wardrobe)); url = f'http://127.0.0.1:{args.port}/'
    print(f'Wardrobe: {url} | data {wardrobe.home}', flush=True)
    if not args.no_browser: webbrowser.open(url)
    server.serve_forever()


if __name__ == '__main__': main()
