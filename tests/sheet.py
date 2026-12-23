"""sheet.py DATA_DIR OUT.jpg COLS idx idx ... (or a:b:step)"""
import sys,cv2,numpy as np
d,out,cols=sys.argv[1],sys.argv[2],int(sys.argv[3]); ids=[]
for a in sys.argv[4:]:
    ids+=list(range(*map(int,a.split(":")))) if ":" in a else [int(a)]
w=2000//cols; h=w*9//16; T=[]
for i in ids:
    im=cv2.resize(cv2.imread(f"{d}/frames/{i:05d}.jpg"),(w,h),interpolation=cv2.INTER_AREA); cv2.putText(im,str(i),(6,22),0,.7,(0,255,255),2); T.append(im)
while len(T)%cols: T.append(np.zeros((h,w,3),np.uint8))
cv2.imwrite(out,np.vstack([np.hstack(T[k:k+cols]) for k in range(0,len(T),cols)]),[1,85])
