"""Create the original opaque 1024x1024 app icon, without external packages."""
from pathlib import Path
import struct, zlib, json
n=1024
def inside(x,y,a,b,c,d,w):
    vx,vy=c-a,d-b
    t=max(0,min(1,((x-a)*vx+(y-b)*vy)/(vx*vx+vy*vy)))
    return (x-a-t*vx)**2+(y-b-t*vy)**2<=w*w
segments=[(265,700,340,420,24),(340,420,512,280,24),(512,280,684,420,24),(684,420,759,700,24),(265,700,759,700,24),(340,580,684,580,18),(418,580,512,430,15),(512,430,606,580,15)]
rows=[]
for y in range(n):
    row=bytearray([0])
    for x in range(n):
        c=(12+y//48,26+y//32,46+y//28)
        if any(inside(x,y,*s) for s in segments): c=(80,224,201)
        elif (x-512)**2+(y-280)**2<=39**2: c=(242,250,249)
        row.extend(c)
    rows.append(row)
def chunk(k,d):
    return struct.pack(">I",len(d))+k+d+struct.pack(">I",zlib.crc32(k+d)&0xffffffff)
p=Path(__file__).resolve().parent.parent/"Resources/Assets.xcassets/AppIcon.appiconset"
p.mkdir(parents=True,exist_ok=True)
(p.parent/"Contents.json").write_text(json.dumps({"info":{"author":"xcode","version":1}}))
(p/"Contents.json").write_text(json.dumps({"images":[{"filename":"AppIcon.png","idiom":"universal","platform":"ios","size":"1024x1024"}],"info":{"author":"xcode","version":1}}))
(p/"AppIcon.png").write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",n,n,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows),9))+chunk(b"IEND",b""))
