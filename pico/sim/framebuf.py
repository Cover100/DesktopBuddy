from PIL import Image, ImageDraw
RGB565=1
def unswap(c):
    c=((c&0xFF)<<8)|(c>>8); return ((c>>11)<<3,((c>>5)&63)<<2,(c&31)<<3)
class FrameBuffer:
    def __init__(s,buf,w,h,f): s.img=Image.new("RGB",(w,h)); s.d=ImageDraw.Draw(s.img)
    def fill(s,c): s.d.rectangle([0,0,*s.img.size],fill=unswap(c))
    def fill_rect(s,x,y,w,h,c): 
        if w>0 and h>0: s.d.rectangle([x,y,x+w-1,y+h-1],fill=unswap(c))
    def ellipse(s,x,y,rx,ry,c,f=False): s.d.ellipse([x-rx,y-ry,x+rx,y+ry],fill=unswap(c))
    def poly(s,x,y,a,c,f=False): s.d.polygon([(x+a[i],y+a[i+1]) for i in range(0,len(a),2)],fill=unswap(c))
