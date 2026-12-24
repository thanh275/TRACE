from pathlib import Path
import struct,zlib,math
out=Path('apps/desktop/src-tauri/icons')
out.mkdir(exist_ok=True)
def size(n):return struct.pack('>I',n)
def chunk(k,v):return size(len(v))+k+v+size(zlib.crc32(k+v))
def png(n):
    b=bytearray()
    pts=[(20,68),(40,68),(52,35),(72,93),(84,54),(106,54)]
    for iy in range(n):
        b.append(0)
        for ix in range(n):
            x,y=(ix+.5)*128/n,(iy+.5)*128/n
            a=math.hypot(max(0,abs(x-64)-33),max(0,abs(y-64)-33))
            color=(12,round(26+(120-y)/7),45,255) if a<23 else (0,0,0,0)
            for (u,v),(w,h) in zip(pts,pts[1:]):
                t=min(1,max(0,((x-u)*(w-u)+(y-v)*(h-v))/((w-u)**2+(h-v)**2)))
                if math.hypot(x-u-t*(w-u),y-v-t*(h-v))<4: color=(100,239,199,255)
            b.extend(color)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',size(n)+size(n)+bytes([8,6,0,0,0]))+chunk(b'IDAT',zlib.compress(b))+chunk(b'IEND',b'')
def ic(k,v):return k+size(len(v)+8)+v
l=png(256)
(out/'icon.png').write_bytes(l)
(out/'AppIcon.icns').write_bytes(ic(b'icns',ic(b'ic07',png(128))+ic(b'ic08',l)+ic(b'ic09',png(512))))
