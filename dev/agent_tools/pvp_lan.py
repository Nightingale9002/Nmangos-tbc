"""Single peer LAN coordinator for the offline subset. No remote shell or file upload."""
import argparse
import hashlib
import hmac
import http.server
import ipaddress
import json
import math
import secrets
import time
import zipfile
from pathlib import Path


FILES = ['pvp_duel.exe', 'pvp-sub.json', 'gurubashi.json']
PORT = 18461


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=True), encoding='ascii')
    # A Windows reader may briefly hold the destination without FILE_SHARE_DELETE.
    for attempt in range(5):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05)


def load(path):
    return json.loads(path.read_text(encoding='ascii'))


def package(root, bundle, host, peer, computer):
    if not all(ipaddress.IPv4Address(addr).is_private for addr in [host, peer]):
        raise ValueError('Private network required')
    if (root / 'config.json').exists():
        raise FileExistsError('Use a separate directory for each pairing')
    settings = dict(host=host, peer=peer, computer=computer.lower(), port=PORT,
                    key=secrets.token_hex(32), expires=int(time.time()) + 86400,
                    hashes=[hashlib.sha256((bundle / f).read_bytes()).hexdigest() for f in FILES])
    with zipfile.ZipFile(root / 'PvP-Worker.zip', 'x', zipfile.ZIP_DEFLATED) as out:
        out.write(root / 'PvP-Worker.exe', 'PvP-Worker.exe')
        out.writestr('config.json', json.dumps(settings))
        for f in FILES:
            out.write(bundle / f, f)
    save(root / 'config.json', settings)


def enqueue(root, rounds, seed):
    if not 1 <= rounds <= 1000 or not 0 <= seed <= 2000000000:
        raise ValueError('Invalid batch')
    task = root / 'task.json'
    if task.exists() and not (root / (load(task)['id'] + '.json')).exists():
        raise ValueError('Previous batch pending')
    job = dict(id=secrets.token_hex(8), rounds=rounds, seed=seed)
    save(task, job)
    print(job)


def check_result(job, output):
    lines = [json.loads(line) for line in output.splitlines()]
    n = job['rounds']
    summary = lines[-1]
    if len(lines) != n + 1 or summary['rounds'] != n or summary['completed'] != n:
        raise ValueError('Incomplete batch')
    if summary['mode'] != 'subset-unvalidated' or not all(
            math.isfinite(summary[k]) and summary[k] > 0 for k in ('seconds', 'completed_per_second')):
        raise ValueError('Invalid timing')
    for i, row in enumerate(lines[:-1]):
        if (row['seed'] != job['seed'] + i or not 0 <= row['ms'] < 180000 or row['ms'] % 50
                or not row['winner_guid'] or len(row['hp']) != 2 or min(row['hp']) != 0
                or max(row['hp']) <= 0 or row['hits'] < 1):
            raise ValueError('Invalid round')
    return summary


class Handler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *args):
        pass

    def do_POST(self):
        cfg, root = self.server.settings, self.server.root
        if self.path != '/batch' or self.client_address[0] != cfg['peer']:
            return self.send_error(403)
        try:
            size = int(self.headers['Content-Length'])
            if not 1 <= size <= 256000:
                raise ValueError('Bad length')
            body = self.rfile.read(size)
            key = bytes.fromhex(cfg['key'])
            mac = hmac.digest(key, b'worker:' + body, 'sha256').hex()
            if not hmac.compare_digest(mac, self.headers.get('X-Mac', '')):
                return self.send_error(403)
            msg = json.loads(body)
            if msg['computer'].lower() != cfg['computer'] or msg['hashes'] != cfg['hashes']:
                return self.send_error(409)
            if 'capabilities' in msg:
                info = msg['capabilities']
                flags = {'x64', 'msvc', 'cmake', 'python', 'git', 'dotnet', 'mysql'}
                sizes = {'cpus', 'memoryGB', 'largestFreeGB'}
                if (not isinstance(info, dict) or set(info) != flags | sizes
                        or any(type(info[k]) is not bool for k in flags)
                        or any(type(info[k]) is not int or not 0 <= info[k] <= 1000000 for k in sizes)):
                    return self.send_error(400)
                save(root / 'capabilities.json', dict(checked=time.time(), info=info))
                self.send_response(204)
                self.end_headers()
                return
            if 'replay' in msg:
                expected = load(root / 'parity_manifest.json')
                if msg.get('inputs') != expected['inputs']:
                    return self.send_error(409)
                data = json.loads(msg['replay'])
                casts, samples = data['casts'], data['samples']
                if ([r['command'] for r in casts] != expected['timeline']
                        or len(samples) != expected['timeline'][-1][0] // 50 + 71
                        or any(s['ms'] != i * 50 or len(s['units']) != 2
                               for i, s in enumerate(samples))):
                    return self.send_error(400)
                receipt = root / 'parity_remote.json'
                if receipt.exists():
                    previous = load(receipt)
                    if previous['inputs'] != msg['inputs'] or previous['replay'] != data:
                        return self.send_error(409)
                else:
                    save(receipt, dict(peer=cfg['peer'], received=time.time(),
                                      inputs=expected['inputs'], replay=data))
                self.send_response(204)
                self.end_headers()
                return
            task = root / 'task.json'
            job = load(task) if task.exists() else None
            result = root / (job['id'] + '.json') if job else None
            ack = ''
            if msg['id']:
                if not job or msg['id'] != job['id']:
                    if not (len(msg['id']) == 16 and all(c in '0123456789abcdef' for c in msg['id'])
                            and (root / (msg['id'] + '.json')).exists()):
                        return self.send_error(409)
                elif not result.exists():
                    try:
                        summary = check_result(job, msg['output'])
                    except (ValueError, KeyError, TypeError, IndexError):
                        summary = {'error': 'Invalid or failed batch'}
                    save(result, dict(job=job, summary=summary, output=msg['output'],
                                      peer=cfg['peer'], received=time.time()))
                    print(job['id'], summary, flush=True)
                ack = msg['id']
            pending = job if job and not result.exists() else None
            save(root / 'status.json', dict(computer=msg['computer'], peer=cfg['peer'],
                                             seen=time.time(), pending=pending))
            reply = json.dumps(dict(nonce=msg['nonce'], ack=ack, job=pending)).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(reply)))
            self.send_header('X-Mac', hmac.digest(key, b'host:' + reply, 'sha256').hex())
            self.end_headers()
            self.wfile.write(reply)
        except (KeyError, ValueError, TypeError, AttributeError, IndexError):
            self.send_error(400)


def serve(root, parity_dir=None):
    settings = load(root / 'config.json')
    receipt = root / 'parity_remote.json'
    if parity_dir:
        from pvp_parity import compare
        manifest = load(root / 'parity_manifest.json')
        paths = [parity_dir.parent/'pvp_duel.exe', parity_dir/'fixture.json', parity_dir/'script.json']
        if manifest['inputs'] != [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]:
            raise ValueError("Coordinator and requested replay have different inputs")
    with http.server.HTTPServer((settings['host'], settings['port']), Handler) as server:
        server.settings, server.root = settings, root
        server.timeout = 3
        print('Waiting for', settings['computer'], flush=True)
        while time.time() < settings['expires'] and not (root / 'stop').exists():
            server.handle_request()
            if parity_dir and receipt.exists():
                # Only inspect a paired receipt. Never launch the simulator on this host.
                try:
                    if not (parity_dir / 'comparison.json').exists():
                        compare(parity_dir, receipt)
                    print('Replay comparison available. Diagnostic only.', flush=True)
                except (ValueError, KeyError, IndexError, TypeError, OSError) as error:
                    print('Replay comparison failed:', type(error).__name__, flush=True)
                parity_dir = None


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    modes = parser.add_subparsers(dest='mode', required=True)
    pack = modes.add_parser('package')
    pack.add_argument('bundle', type=Path)
    pack.add_argument('host')
    pack.add_argument('peer')
    pack.add_argument('computer')
    queue = modes.add_parser('queue')
    queue.add_argument('rounds', type=int)
    queue.add_argument('seed', type=int)
    modes.add_parser('serve').add_argument('--parity-dir', type=Path)
    args = parser.parse_args()
    if args.mode == 'package':
        package(args.root, args.bundle, args.host, args.peer, args.computer)
    elif args.mode == 'queue':
        enqueue(args.root, args.rounds, args.seed)
    else:
        serve(args.root, args.parity_dir)
