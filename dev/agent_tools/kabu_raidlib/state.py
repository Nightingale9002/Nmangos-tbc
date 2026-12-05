"""Incremental TBC state decoding, adapted from the existing local harness.

Creates reset omitted fields to native zero, removals clear visibility, and every
teleport clears the current visible set. Old observations are never visibility.
"""
import collections
import struct
import time
import zlib


class Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def get(self, fmt):
        values = struct.unpack_from("<" + fmt, self.data, self.at)
        self.at += struct.calcsize("<" + fmt)
        return values[0] if len(values) == 1 else values

    def skip(self, count):
        self.at += count
        if self.at > len(self.data):
            raise ValueError("truncated packet")

    def guid(self):
        mask = self.get("B")
        return sum(self.get("B") << (i * 8) for i in range(8) if mask & (1 << i))


def movement(r):
    flags, pos = r.get("B"), None
    if flags & 0x20:
        mf = r.get("I")
        r.skip(5)
        pos = r.get("ffff")
        if mf & 0x200:
            r.skip(28)
        if mf & (0x200000 | 0x2000000):
            r.skip(4)
        r.skip(4)
        if mf & 0x1000:
            r.skip(16)
        if mf & 0x4000000:
            r.skip(4)
        r.skip(32)
        if mf & 0x8000000:
            sf = r.get("I")
            if sf & 0x40000:
                r.skip(4)
            elif sf & 0x20000:
                r.skip(8)
            elif sf & 0x10000:
                r.skip(12)
            r.skip(12)
            nodes = r.get("I")
            r.skip(nodes * 12 + 12)
    elif flags & 0x40:
        pos = r.get("ffff")
    if flags & 8:
        r.skip(4)
    if flags & 16:
        r.skip(4)
    if flags & 4:
        r.guid()
    if flags & 2:
        r.skip(4)
    return pos


def entry(guid):
    return (guid >> 24) & 0xFFFFFF


class State:
    def __init__(self):
        self.objects, self.visible = {}, set()
        self.damage = collections.deque(maxlen=50000)
        self.errors = collections.Counter()
        self.ready = {}
        self.world = None
        self.group = None

    def feed(self, name, data, at=None):
        at = time.time() if at is None else at
        try:
            if name in ("SMSG_NEW_WORLD", "SMSG_LOGIN_VERIFY_WORLD"):
                self.world = struct.unpack_from("<Iffff", data)
                self.visible.clear()
            elif name == "SMSG_DESTROY_OBJECT":
                self.visible.discard(struct.unpack_from("<Q", data)[0])
            elif name in ("SMSG_UPDATE_OBJECT", "SMSG_COMPRESSED_UPDATE_OBJECT"):
                if name == "SMSG_COMPRESSED_UPDATE_OBJECT":
                    expected = struct.unpack_from("<I", data)[0]
                    data = zlib.decompress(data[4:])
                    if len(data) != expected:
                        raise ValueError("decompressed size mismatch")
                self.updates(data, at)
            elif name == "MSG_RAID_READY_CHECK_CONFIRM":
                guid, ready = struct.unpack_from("<QB", data)
                self.ready[guid] = (bool(ready), at)
            elif name == "SMSG_GROUP_LIST":
                # Group::SendUpdateTo sends every other member, omitting self.
                if data == bytes(24):
                    self.group = None
                else:
                    r = Reader(data)
                    raid, battleground, subgroup, flags = r.get("BBBB")
                    guid, count = r.get("Q"), r.get("I")
                    members = {}
                    for _ in range(count):
                        end = data.index(b"\0", r.at)
                        member_name = data[r.at:end].decode("utf-8")
                        r.at = end + 1
                        member = r.get("Q")
                        status, member_group, member_flags = r.get("BBB")
                        members[member] = dict(name=member_name, status=status,
                                              subgroup=member_group, flags=member_flags)
                    leader = r.get("Q")
                    if count:
                        r.skip(11)  # loot method, master, threshold, difficulty
                    if r.at != len(data):
                        raise ValueError("group packet trailing bytes")
                    self.group = dict(guid=guid, leader=leader, raid=raid,
                                      members=members, observed_at=at)
            elif name == "SMSG_SPELLNONMELEEDAMAGELOG":
                r = Reader(data)
                dst, src, spell, amount = r.guid(), r.guid(), r.get("I"), r.get("I")
                self.damage.append((at, src, dst, spell, amount))
            elif name == "SMSG_ATTACKERSTATEUPDATE":
                r = Reader(data)
                r.skip(4)
                src, dst, amount = r.guid(), r.guid(), r.get("I")
                self.damage.append((at, src, dst, 0, amount))
            elif name == "SMSG_PERIODICAURALOG":
                r = Reader(data)
                dst, src, spell, count = r.guid(), r.guid(), r.get("I"), r.get("I")
                if count != 1:
                    raise ValueError("unsupported periodic aura count")
                aura = r.get("I")
                if aura in (3, 89):
                    self.damage.append((at, src, dst, spell, r.get("I")))
        except (ValueError, IndexError, struct.error, zlib.error) as error:
            self.errors[name + ": " + str(error)] += 1

    def updates(self, data, at):
        r = Reader(data)
        count = r.get("I")
        r.skip(1)
        for _ in range(count):
            kind = r.get("B")
            if kind in (4, 5):
                for _ in range(r.get("I")):
                    guid = r.guid()
                    if kind == 4:
                        self.visible.discard(guid)
                    else:
                        self.visible.add(guid)
                continue
            guid, pos = r.guid(), None
            if kind in (2, 3):
                typ, pos = r.get("B"), movement(r)
                self.objects[guid] = dict(guid=guid, fields={}, type=typ, created_at=at)
                self.visible.add(guid)
            elif kind == 1:
                pos = movement(r)
            elif kind != 0:
                raise ValueError("unsupported object update " + str(kind))
            obj = self.objects.setdefault(guid, dict(guid=guid, fields={}))
            if pos:
                obj["pos"] = pos
            obj["updated_at"] = at
            if kind == 1:
                continue
            n = r.get("B")
            mask = r.data[r.at:r.at + n * 4]
            r.skip(n * 4)
            obj["fields"].update({i * 8 + j: r.get("I") for i, b in enumerate(mask)
                                  for j in range(8) if b & (1 << j)})
        if r.at != len(data):
            raise ValueError("object packet trailing bytes")

    def row(self, guid):
        obj = self.objects.get(guid, {})
        f = obj.get("fields", {})
        auras = {f.get(i, 0) for i in range(48, 104)}
        return dict(guid=guid, visible=guid in self.visible, level=f.get(34),
                    hp=f.get(22, 0), maxhp=f.get(28, 0), mana=f.get(23, 0),
                    maxmana=f.get(29, 0), combat=bool(f.get(46, 0) & 0x80000),
                    dead=not f.get(22, 0) or bool(f.get(236, 0) & 0x10)
                    or bool(auras & {27827, 8326}), pos=obj.get("pos"),
                    owner=f.get(12, 0) | (f.get(13, 0) << 32))

    def actors(self, creature_entry, visible=True):
        return [guid for guid, obj in self.objects.items() if entry(guid) == creature_entry
                and obj.get("type") == 3 and (not visible or guid in self.visible)]
