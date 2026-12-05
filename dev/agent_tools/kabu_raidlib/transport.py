"""Native TBC world session, adapted from the local validated harness.

Only the dedicated KBAGENT account is created/updated; world traffic is local8086.
Authentication payloads/session keys are never written to the evidence stream.
"""
from pathlib import Path
import hashlib
import hmac
import json
import os
import re
import select
import socket
import struct
import time
import zlib

ACCOUNT, NAME = "KBAGENT", "Kabagent"
ROOT = Path(__file__).resolve().parents[3]

def load_opcodes():
    text = (ROOT / "src/game/Server/Opcodes.h").read_text(encoding="utf-8")
    op = {name: int(value, 16) for name, value in re.findall(
        r"^\s*(\w+)\s*=\s*(0x[0-9A-Fa-f]+)", text, re.M)}
    return op, {value: name for name, value in op.items()}

class Client:
    def __init__(self, base, host, database, callback):
        self.base, self.callback = base, callback
        self.sock = self.db = self.packet_log = None
        self.op, self.rev = load_opcodes()
        self.key = os.urandom(39) + b'\x7f'
        self.db = database.connect('tbcrealmd')
        with self.db.cursor() as q:
            q.execute('SELECT id,username FROM account WHERE username=%s', (ACCOUNT,))
            account = q.fetchone()
            if not account:
                q.execute("INSERT INTO account (username,gmlevel,sessionkey,v,s,expansion,locale,os,platform) VALUES (%s,3,%s,'1','1',1,'enUS','Win','x86')",
                          (ACCOUNT, self.key[::-1].hex().upper()))
                self.account = q.lastrowid
            else:
                self.account = account['id']
                q.execute('SELECT guid,name,online FROM tbccharacters.characters WHERE account=%s', (self.account,))
                chars = q.fetchall()
                assert all(x['name'] == NAME and not x['online'] for x in chars), 'Fixture account not idle/owned'
                q.execute("UPDATE account SET sessionkey=%s,gmlevel=3,expansion=1,locale='enUS',os='Win',platform='x86' WHERE id=%s AND username=%s",
                          (self.key[::-1].hex().upper(), self.account, ACCOUNT))
        address = host
        self.sock = socket.create_connection((address, 8086), timeout=5)
        self.sock.settimeout(5)
        self.buffer = bytearray()
        self.pending = None
        self.crypt = False
        self.send_i = self.send_j = self.recv_i = self.recv_j = 0
        self.crypt_key = hmac.new(bytes.fromhex('38A78315F8922530719867B18C04E2AA'), self.key, hashlib.sha1).digest()
        self.packets = []
        self.guid = 0
        self.position = None
        self.packet_log = (self.base / 'packets.jsonl').open('a', encoding='utf-8', buffering=1)
        challenge = self.wait_for('SMSG_AUTH_CHALLENGE')
        seed = struct.unpack('<I', challenge)[0]
        client_seed = struct.unpack('<I', os.urandom(4))[0]
        digest = hashlib.sha1(ACCOUNT.encode() + struct.pack('<III', 0, client_seed, seed) + self.key).digest()
        # One well-formed addon record, per the actual TBC addon reader.
        addon = b'ZuljinRepro\0' + struct.pack('<IIB', 0x4C1C776D, 0, 1)
        payload = struct.pack('<II', 8606, 0) + ACCOUNT.encode() + b'\0' + struct.pack('<I', client_seed) + digest
        payload += struct.pack('<I', len(addon)) + zlib.compress(addon)
        self.send('CMSG_AUTH_SESSION', payload, private=True)
        self.crypt = True
        auth = self.wait_for('SMSG_AUTH_RESPONSE')
        assert auth[0] == 0x0C, 'Native auth failed: ' + str(auth[0])
        self.send('CMSG_CHAR_ENUM')
        characters = self.wait_for('SMSG_CHAR_ENUM')
        if not characters[0]:
            self.send('CMSG_CHAR_CREATE', NAME.encode() + b'\0' + bytes([2, 1, 0, 0, 0, 0, 0, 0, 0]))
            created = self.wait_for('SMSG_CHAR_CREATE')
            assert created[0] == 0x2F, 'Character create failed: ' + str(created[0])
            self.send('CMSG_CHAR_ENUM'); characters = self.wait_for('SMSG_CHAR_ENUM')
        assert characters[0] == 1, 'Fixture must own exactly one character'
        self.guid = struct.unpack_from('<Q', characters, 1)[0]
        self.send('CMSG_PLAYER_LOGIN', struct.pack('<Q', self.guid))
        self.wait_for('SMSG_LOGIN_VERIFY_WORLD', timeout=30)
        self.emit('ready', account=self.account, guid=self.guid, name=NAME, server='existing local WSL:8086', bot=False)

    def emit(self, kind, **data):
        event = dict(time=time.time(), kind=kind, **data)
        with (self.base / 'events.jsonl').open('a', encoding='utf-8') as out:
            out.write(json.dumps(event, ensure_ascii=False) + '\n')

    def send(self, name, payload=b'', private=False):
        header = bytearray(struct.pack('>H', len(payload) + 4) + struct.pack('<I', self.op[name]))
        if self.crypt:
            for i in range(6):
                val = ((header[i] ^ self.crypt_key[self.send_i % 20]) + self.send_j) & 255
                header[i] = val; self.send_j = val; self.send_i += 1
        self.sock.sendall(header + payload)
        if not private:
            self.packet_log.write(json.dumps(dict(time=time.time(), direction='C2S', opcode=name, payload=payload.hex())) + '\n')

    def pump(self, timeout=.1):
        if not select.select([self.sock], [], [], timeout)[0]: return
        data = self.sock.recv(65536)
        if not data: raise EOFError('Local server closed test connection')
        self.buffer.extend(data)
        while True:
            if self.pending is None:
                if len(self.buffer) < 4: return
                header = bytearray(self.buffer[:4]); del self.buffer[:4]
                if self.crypt:
                    for i in range(4):
                        original = header[i]
                        header[i] = ((original - self.recv_j) & 255) ^ self.crypt_key[self.recv_i % 20]
                        self.recv_j = original; self.recv_i += 1
                size = struct.unpack_from('>H', header)[0] - 2
                opcode = struct.unpack_from('<H', header, 2)[0]
                assert 0 <= size < 65536, 'Malformed server packet'
                self.pending = (size, opcode)
            size, opcode = self.pending
            if len(self.buffer) < size: return
            payload = bytes(self.buffer[:size]); del self.buffer[:size]; self.pending = None
            name = self.rev.get(opcode, hex(opcode))
            self.packet_log.write(json.dumps(dict(time=time.time(), direction='S2C', opcode=name, payload=payload.hex())) + '\n')
            self.callback(name, payload)
            self.packets.append((name, payload))
            if len(self.packets) > 4000: self.packets = self.packets[-2000:]
            self.on_packet(name, payload)

    def wait_for(self, name, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for i, (op, payload) in enumerate(self.packets):
                if op == name:
                    self.packets.pop(i); return payload
            self.pump(.1)
        raise TimeoutError(name)

    def on_packet(self, name, payload):
        if name in ('SMSG_NEW_WORLD', 'SMSG_LOGIN_VERIFY_WORLD'):
            world = struct.unpack_from('<Iffff', payload)
            self.position = world
            self.emit('world', position=world)
            if name == 'SMSG_NEW_WORLD': self.send('MSG_MOVE_WORLDPORT_ACK')
        elif name == 'SMSG_MESSAGECHAT':
            fragments = re.findall(rb'[^\x00-\x1f]{5,}', payload)
            text = [x.decode('utf-8', errors='replace') for x in fragments]
            if text: self.emit('chat', text=text)
        elif name == 'MSG_MOVE_TELEPORT_ACK':
            # Server teleport order is packed mover GUID, order counter, MovementInfo.
            mask = payload[0]; at = 1; raw = bytearray(8)
            for i in range(8):
                if mask & (1 << i): raw[i] = payload[at]; at += 1
            guid = struct.unpack('<Q', raw)[0]
            counter = struct.unpack_from('<I', payload, at)[0]
            at += 4
            _, _, _, x, y, z, o = struct.unpack_from('<IBIffff', payload, at)
            old_map = self.position[0] if self.position else 0
            self.position = (old_map, x, y, z, o)
            self.send('MSG_MOVE_TELEPORT_ACK', struct.pack('<QII', guid, counter, int(time.monotonic()*1000)&0xffffffff))
            self.emit('near_teleport', position=self.position)

    def action(self, action):
        if 'chat' in action:
            self.send('CMSG_MESSAGECHAT', struct.pack('<II', 1, 0) + action['chat'].encode() + b'\0')
            self.emit('command', text=action['chat'])
        elif 'select' in action:
            self.send('CMSG_SET_SELECTION', struct.pack('<Q', int(action['select'])))
        elif 'packet' in action:
            self.send(action['packet'], bytes.fromhex(action.get('payload', '')))
        elif 'move' in action:
            x,y,z,o = action['move']; flags = action.get('flags', 1)
            self.send(action.get('opcode', 'MSG_MOVE_HEARTBEAT'),
                      struct.pack('<IBIffffI', flags, 0, int(time.monotonic()*1000)&0xffffffff, x,y,z,o,0))
            self.position = (self.position[0],x,y,z,o)
        elif action.get('quit'):
            raise KeyboardInterrupt

    def close(self):
        if getattr(self,"sock",None) is not None and getattr(self,"guid",0) and getattr(self,"crypt",False):
            try:
                self.send('CMSG_LOGOUT_REQUEST')
                self.wait_for('SMSG_LOGOUT_COMPLETE',timeout=25)
                self.emit('logout_complete',guid=self.guid)
            except (OSError,EOFError,TimeoutError) as error:
                self.emit('logout_pending',error=type(error).__name__+': '+str(error))
        for name in ("sock", "db", "packet_log"):
            resource = getattr(self, name, None)
            if resource is not None:
                try:
                    resource.close()
                except (OSError, RuntimeError):
                    pass
                setattr(self, name, None)
