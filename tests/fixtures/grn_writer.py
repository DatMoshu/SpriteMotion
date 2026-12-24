"""Writes minimal Granny 1 files, so the reader and the Wardrobe are tested without any game data."""
import struct


def _chunks(items):
    head = 0x60+20; base = head; body = b''; table = b''; offset = 16+12*len(items)
    for kind, data in items: table += struct.pack('<3I', kind, offset, 0); body += data; offset += len(data)
    header = bytearray(head); struct.pack_into('<II', header, 0x40, 0xCA5E0000, 1); struct.pack_into('<I', header, 0x60+8, base)
    return bytes(header)+struct.pack('<4I', len(items), 0, 0, 0)+table+body


def write(path, bones, triangles=(), texture='', tracks=()):
    """bones: [(name, parent, xyz)]; triangles: [(three points, bone index)]; tracks: [(bone index, times, positions)]."""
    texts = ['__ObjectName', *(b[0] for b in bones), *([texture] if texture else [])]
    raw = b'\0'.join(t.encode('latin-1') for t in texts)+b'\0'; raw += b'\0'*(-len(raw) % 4)
    items = [(0x0200, struct.pack('<II', len(texts), len(raw))+raw)]
    for i in range(len(bones)): items += [(0x0F00, b''), (0x0F01, struct.pack('<4i', 0, 0, i+1, 0))]
    items += [(0x0B00, struct.pack('<i', i+1)) for i in range(len(bones))]
    items.append((0x0C02, struct.pack(f'<{len(bones)}i', *range(1, len(bones)+1))))
    for i, (_, parent, xyz) in enumerate(bones): items.append((0x0506, struct.pack('<i16f', i if parent < 0 else parent, *xyz, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 1)))
    if triangles:
        points = [p for t, _ in triangles for p in t]; n = len(triangles)
        items += [(0x0C0A, struct.pack('<i', i)) for i in range(len(bones))]
        items.append((0x0801, b''.join(struct.pack('<3f', *p) for p in points)))
        items.append((0x0901, b''.join(struct.pack('<6i', 3*i, 3*i+1, 3*i+2, 0, 0, 0) for i in range(n))))
        items.append((0x0702, struct.pack('<iii', len(points), len(bones)-1, 0)+b''.join(struct.pack('<Iif', 1, b, 1.) for _, b in triangles for _ in range(3))))
        items.append((0x0803, struct.pack('<i', 0)+b''.join(struct.pack('<3f', i % 2, i // 2 % 2, 0) for i in range(3*n))))
        items.append((0x0E06, struct.pack('<i', n)+b''.join(struct.pack('<4i', 0, 3*i, 3*i+1, 3*i+2) for i in range(n))))
    for bone, times, positions in tracks:
        k = len(times); head = [bone+1, 0, 0, 0, 0, 0, k, 1, 0, 0, 0, 0, 0]
        items.append((0x1204, struct.pack('<13i', *head)+struct.pack(f'<{k+1}f', *times, 0.)+b''.join(struct.pack('<3f', *p) for p in positions)+struct.pack('<4f', 0, 0, 0, 1)))
    path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(_chunks(items)); return path
