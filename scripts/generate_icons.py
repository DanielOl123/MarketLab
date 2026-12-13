"""Generate MarketLab launcher icons using Python's standard library only."""
import struct, zlib, math
from pathlib import Path
out=Path(__file__).resolve().parents[1]/"static"/"icons"
out.mkdir(parents=True,exist_ok=True)
BG=(16,21,29); GREEN=(112,217,191); WHITE=(231,237,245)
def rounded(x,y,x0,y0,x1,y1,r):
    cx=max(x0+r,min(x,x1-r));cy=max(y0+r,min(y,y1-r))
    return (x-cx)**2+(y-cy)**2<=r*r
def pixel(x,y):
    if rounded(x,y,114,368,398,380,6):return WHITE
    for cx,top,bottom,bodytop,bodybottom in [(146,233,344,257,322),(256,177,301,198,278),(366,115,241,139,219)]:
        if rounded(x,y,cx-7,top-7,cx+7,bottom+7,7) or rounded(x,y,cx-25,bodytop,cx+25,bodybottom,8):return GREEN
    return BG
def chunk(kind,data):
    return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
def generate(n):
    raw=bytearray()
    for y in range(n):
        raw.append(0)
        for x in range(n):
            samples=[pixel((x+dx)*512/n,(y+dy)*512/n) for dx in (.25,.75) for dy in (.25,.75)]
            raw.extend(sum(p[k] for p in samples)//4 for k in range(3))
    png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',n,n,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw,9))+chunk(b'IEND',b'')
    (out/f'icon-{n}.png').write_bytes(png)
for size in (192,512):generate(size)
print('MARKETLAB ICONS: 192 and 512 px generated')
