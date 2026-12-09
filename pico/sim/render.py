import sys; sys.path.insert(0,'sim'); sys.path.insert(1,'.')
import random; random.getrandbits
import eyes_demo as e
from PIL import Image
tiles=[]
for m,(px,py,o) in zip(e.MOODS+("blink",),[(0,0,1),(0,0,1),(0,0,1),(0,6,1),(0,0,1),(0,0,1),(0,0,0.4)]):
    scr=Image.new("RGB",(320,240))
    for i,ex in enumerate(e.EYES_X):
        e.draw_eye(px,py,o,m if m!="blink" else "neutral",i==1)
        scr.paste(e.fb.img,(ex-70,120-70))
    tiles.append(scr)
sheet=Image.new("RGB",(320*4+30,240*2+10),(60,60,60))
for i,t in enumerate(tiles): sheet.paste(t,((i%4)*330,(i//4)*250))
sheet.save("eyes_preview.png"); print("ok")
