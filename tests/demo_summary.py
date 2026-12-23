import json,sys
N=["A","B","X","Y","LB","RB","LT","RT","VIEW","MENU","LS","RS","UP","DOWN","LEFT","RIGHT","HOME"]
prev=None;start=None
rows=[json.loads(l) for l in open(sys.argv[1]+"/input.jsonl")]
for r in rows:
    st=(tuple(N[i] for i,b in enumerate(r["buttons"]) if b>0.1),tuple(round(a,1) for a in r["axes"]))
    if st!=prev:
        if prev is not None: print(f"{start['t']:7.2f} +{r['t']-start['t']:5.2f}s f{start['i']:05d} {' '.join(prev[0]):14s} ls{prev[1][:2]} rs{prev[1][2:]}")
        prev,start=st,r
print(rows[-1]["t"],len(rows))
