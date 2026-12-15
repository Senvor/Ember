"""Draws the Ember flame logo and icon sizes into assets/. Run: python scripts/make_logo.py"""
from PIL import Image, ImageDraw, ImageFilter, ImageChops
S=2048
def bez(p0,p1,p2,p3,n=60):
    out=[]
    for i in range(n+1):
        t=i/n;u=1-t
        out.append((u**3*p0[0]+3*u*u*t*p1[0]+3*u*t*t*p2[0]+t**3*p3[0],
                    u**3*p0[1]+3*u*u*t*p1[1]+3*u*t*t*p2[1]+t**3*p3[1]))
    return out
def path(segs):
    pts=[]
    for s in segs: pts+=bez(*s)
    return [(x*S/1000,y*S/1000) for x,y in pts]
# Outer flame: wide rounded base, main tip leaning right, small tongue on the left.
outer=path([
 ((500,960),(300,960),(170,830),(175,660)),     # bottom-left curve
 ((175,660),(180,520),(260,430),(300,350)),     # left side up
 ((300,350),(330,440),(370,480),(410,500)),     # dip into tongue notch
 ((410,500),(390,360),(450,180),(600,40)),      # up to main tip
 ((600,40),(600,200),(720,300),(780,420)),      # right side down
 ((780,420),(850,540),(830,700),(820,740)),
 ((820,740),(790,880),(680,960),(500,960)),     # bottom-right
])
inner=path([
 ((505,915),(410,915),(355,850),(365,770)),
 ((365,770),(375,690),(450,650),(500,560)),   # core tip, leaning like the outer one
 ((500,560),(520,640),(600,680),(625,760)),
 ((625,760),(650,850),(600,915),(505,915)),
])
def mask(poly):
    m=Image.new("L",(S,S),0);ImageDraw.Draw(m).polygon(poly,fill=255);return m
def vgrad(top,bot):
    g=Image.new("RGB",(1,S))
    for y in range(S):
        t=y/(S-1);g.putpixel((0,y),tuple(int(a+(b-a)*t) for a,b in zip(top,bot)))
    return g.resize((S,S))
def render(size, core=True):
    img=Image.new("RGBA",(S,S),(0,0,0,0))
    om=mask(outer)
    img.paste(vgrad((255,176,32),(255,90,20)),(0,0),om)   # gold tip -> ember orange base
    if core:
        img.paste(vgrad((255,236,170),(255,196,64)),(0,0),mask(inner))
    box=img.getbbox(); w=box[2]-box[0]; h=box[3]-box[1]; side=int(max(w,h)*1.06)
    sq=Image.new("RGBA",(side,side),(0,0,0,0))
    sq.alpha_composite(img.crop(box),((side-w)//2,(side-h)//2))
    out=sq.resize((size,size),Image.LANCZOS)
    if size<=64:  # small icons go soft when shrunk; sharpen the edges back up
        rgb=out.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1,percent=160,threshold=0))
        a=out.getchannel("A").point(lambda v:0 if v<40 else (255 if v>200 else v))
        out=rgb.convert("RGBA");out.putalpha(a)
    return out
def write_ico(path, images):
    """A Windows .ico with one hand-rendered image per size. Sizes under 256 are
    stored as classic 32-bit BMPs (what LoadImage, the taskbar and old shell code
    read best); 256 is PNG, as Windows expects. Pillow would store them all as PNG."""
    import io, struct
    blobs = []
    for size in sorted(images):
        im = images[size].convert("RGBA")
        if size >= 256:
            b = io.BytesIO(); im.save(b, "PNG"); blobs.append((size, b.getvalue())); continue
        w = h = size
        hdr = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
        px = im.tobytes("raw", "BGRA")
        rows = [px[y * w * 4:(y + 1) * w * 4] for y in range(h)][::-1]   # bottom-up
        stride = ((w + 31) // 32) * 4
        alpha = im.getchannel("A").load()
        mask = b""
        for y in range(h - 1, -1, -1):
            bits = bytearray(stride)
            for x in range(w):
                if alpha[x, y] == 0:
                    bits[x // 8] |= 0x80 >> (x % 8)
            mask += bytes(bits)
        blobs.append((size, hdr + b"".join(rows) + mask))
    out = struct.pack("<HHH", 0, 1, len(blobs))
    off = 6 + 16 * len(blobs)
    for size, data in blobs:
        d = 0 if size >= 256 else size
        out += struct.pack("<BBBBHHII", d, d, 0, 0, 1, 32, len(data), off)
        off += len(data)
    with open(path, "wb") as f:
        f.write(out + b"".join(d for _, d in blobs))


if __name__ == "__main__":
    import os; os.chdir(os.path.join(os.path.dirname(__file__), "..", "assets"))
    os.makedirs("icons",exist_ok=True)
    big=render(1024); big.save("logo.png")
    render(256).save("logo-256.png"); render(64).save("logo-64.png")
    # every size Windows asks for at 100-200% scaling, so it never rescales
    SIZES=(16,20,24,32,40,48,64,96,128,256)
    for s in SIZES: render(s, core=s>=24).save(f"icons/icon-{s}.png")
    write_ico("logo.ico", {s: render(s, core=s>=24) for s in SIZES})
    # macOS app icon: every size the Finder and Dock use (incl. @2x), drawn separately
    icns = [render(s) for s in (16, 32, 64, 128, 256, 512, 1024)]
    icns[-1].save("logo.icns", append_images=icns[:-1])
    sheet=Image.new("RGBA",(900,300),(27,27,27,255))
    sheet.alpha_composite(render(256),(10,20))
    x=300
    for s in (128,64,32,24,16):
        r=render(s,core=s>=24); sheet.alpha_composite(r,(x,150-s//2)); x+=s+30
    sheet.save("sheet.png")
