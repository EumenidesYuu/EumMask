import hashlib
import numpy as np
import detector as d
import wechat as w

def read(h,rule):
    if w.g.IsIconic(h) or not w.g.IsWindowVisible(h):raise ValueError('请还原微信')
    box=w.g.GetWindowRect(h)
    dpi=w.u.GetDpiForWindow(h)
    img=w.capture(h,box)
    if box!=w.g.GetWindowRect(h):raise ValueError('窗口移动中')
    if rule is None:
        if img[::6,::6].std()<4:raise ValueError('未取得画面，请还原微信重试')
        return w.Frame(box,box,'',dpi,[],img)
    if rule['dpi']!=dpi or tuple(rule['size'])!=img.shape[:2]:raise ValueError('窗口大小变化，请重新校准')
    if not d.similar(img,rule['tx'],rule['ty'],rule['title'],2):return None
    x,y,W,H=map(int,rule['area'])
    return w.Frame(box,(box[0]+x,box[1]+y,box[0]+x+W,box[1]+y+H),rule['group'],dpi,[],img[y:y+H,x:x+W])

def calibrate(f,title,area,av,nick):
    tx,ty,tw,th=title
    x,y,W,H=area
    ax,ay,aw,ah=av
    nx,ny,nw,nh=nick
    if not (tw>=12 and th>=7 and th<=70*f.dpi/96 and ty+th<=y and tx>=x-10 and tx+tw<=x+W and W>=180 and H>=100 and x+W<=f.img.shape[1] and y+H<=f.img.shape[0]):
        raise ValueError('群名应在消息区上方')
    title_img=d.cut(f.img,*title)
    if not (x<=ax<nx and nx+nw<=x+W and y<=ay and ay+ah<=y+H and y<=ny and ny+nh<=y+H):raise ValueError('头像昵称应在消息区内')
    key=hashlib.sha256(title_img.tobytes()).hexdigest()
    crop=w.Frame(f.box,f.view,key,f.dpi,[(0,max(0,ay-y-3),W,H)],f.img[y:y+H,x:x+W])
    rule=d.calibrate(crop,(ax-x,ay-y,aw,ah),(nx-x,ny-y,nw,nh))
    rule.update(title=title_img,tx=tx,ty=ty,size=f.img.shape[:2],area=area)
    return rule

def detect(f,rule):
    img=f.img
    H,W=img.shape[:2]
    unit=f.dpi/96
    x=rule['x']
    aw=rule['avatar'].shape[1]
    # Use the gutter and the unoccupied areas to estimate the background.
    bg=np.median(img[::3,max(0,x-7):x+1],axis=(0,1))
    ink=np.max(np.abs(img[:,max(0,x-3):W-12].astype(np.int16)-bg.astype(np.int16)),axis=2)>8
    blank=ink.sum(axis=1)<=1
    gap=max(4,round(6*unit))
    cuts=np.flatnonzero(np.convolve(blank.astype(int),np.ones(gap,dtype=int),'valid')==gap)
    column=img[:,x:x+aw]
    if not column.size:return []
    occupied=(np.max(np.abs(column.astype(np.int16)-bg.astype(np.int16)),axis=2)>10).sum(axis=1)>aw*.33
    starts=np.flatnonzero(occupied & ~np.r_[False,occupied[:-1]])
    result=[]
    for t in d.candidates(img,rule):
        start=max(0,t)
        minimum=t+rule['y']+len(rule['avatar'])
        ends=cuts[cuts>=minimum]
        stop=int(ends[0])+2 if len(ends) else H
        others=starts[starts>=minimum+3]
        if len(others):stop=min(stop,int(others[0])-2)
        if stop>start and (not result or result[-1][3]<=start):result.append((0,start,W,stop))
    return result

