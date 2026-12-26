# Дорисовывает таджикские буквы в подмножества Unbounded и Manrope (SIL OFL): основа буквы — из самого шрифта, хвостик, черта и макрон — по толщине его штрихов
import re,base64,io,sys,copy
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools.ttLib.tables import otTables as ot
from fontTools.ttLib.tables._g_l_y_f import Glyph,GlyphComponent
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.pens.ttGlyphPen import TTGlyphPen
P=sys.argv[2] if len(sys.argv)>2 else 'web/fonts2.css'
SET={'ҳ':'х','ҷ':'ч','қ':'к','ӣ':'и','ӯ':'у','ғ':'г','Ҳ':'Х','Ҷ':'Ч','Қ':'К','Ӣ':'И','Ӯ':'У','Ғ':'Г'}
def box(f,n):
    g=f['glyf'][n]; g.recalcBounds(f['glyf']); return g.xMin,g.yMin,g.xMax,g.yMax
def uniq(v,t=6):
    o=[]
    for x in sorted(v):
        if not o or x-o[-1]>t: o.append(x)
    return o
def meas(f):
    c=f.getBestCmap(); G=f['glyf']; r={}
    for low,ge,tse in ((1,'г','ц'),(0,'Г','Ц')):
        co=G[c[ord(ge)]].getCoordinates(G)[0]; xs,ys=uniq([p[0] for p in co]),uniq([p[1] for p in co]); r[low]=dict(x0=xs[0],st=xs[1]-xs[0],th=ys[-1]-ys[-2],H=ys[-1],d=box(f,c[ord(tse)])[1])
    for k,b in SET.items():
        m=r[k.islower()]; x0,y0,x1,y1=box(f,c[ord(b)]); st,th,H,d=m['st'],m['th'],m['H'],m['d']
        if b.lower() in 'хк': tw=st*.86; R=[(x1-tw,d,x1,th*.12)]
        elif b.lower()=='ч': tw=st*.8; e=x1+st*.42; R=[(x1-st*.3,0,e,th),(e-tw,d,e,th)]
        elif b.lower() in 'иу': w=(x1-x0)*.56; cx=(x0+x1)/2; g=max(H*.1,th*.5); R=[(cx-w/2,H+g,cx+w/2,H+g+th*.8)]
        else: y=H*.46-th*.42; R=[(m['x0']-st*.42,y,m['x0']+st*2.05,y+th*.84)]
        r[k]=[tuple(round(v) for v in q) for q in R]
    return r
def patch(data,name):
    f=TTFont(io.BytesIO(data)); ax=f['fvar'].axes[0]; assert len(f['fvar'].axes)==1 and ax.axisTag=='wght'
    M={w:meas(instancer.instantiateVariableFont(TTFont(io.BytesIO(data)),{'wght':w})) for w in {ax.minValue,ax.defaultValue,ax.maxValue}}
    D=M[ax.defaultValue]; G=f['glyf']; V=f['gvar'].variations; c=f.getBestCmap(); order=list(f.getGlyphOrder()); n0=len(order); hm=f['hmtx'].metrics; base={}
    for k,b in SET.items():
        bn=c[ord(b)]; rn='tj%04X.p'%ord(k); gn='tj%04X'%ord(k)
        pen=TTGlyphPen(None)
        for a,y0,x1,y1 in D[k]: pen.moveTo((a,y0)); pen.lineTo((a,y1)); pen.lineTo((x1,y1)); pen.lineTo((x1,y0)); pen.closePath()
        g=pen.glyph(); G[rn]=g; hm[rn]=(0,min(q[0] for q in D[k])); g.recalcBounds(G); V[rn]=[]
        for w,sup in ((ax.minValue,(-1,-1,0)),(ax.maxValue,(0,1,1))):
            if w==ax.defaultValue: continue
            dl=[]
            for q,p in zip(M[w][k],D[k]): e=[q[i]-p[i] for i in range(4)]; dl+=[(e[0],e[1]),(e[0],e[3]),(e[2],e[3]),(e[2],e[1])]
            V[rn].append(TupleVariation({'wght':sup},dl+[(0,0)]*4))
        comp=[]
        for nm,fl in ((bn,0x0006),(rn,0x0006)): q=GlyphComponent(); q.glyphName=nm; q.x=q.y=0; q.flags=fl|0x0400; comp.append(q)
        h=Glyph(); h.numberOfContours=-1; h.components=comp; G[gn]=h; h.recalcBounds(G)
        extra=round(D['г' and k][0][2]-box(f,bn)[2]) if b.lower()=='ч' else 0; hm[gn]=(hm[bn][0]+extra,h.xMin)
        V[gn]=[TupleVariation(copy.deepcopy(t.axes),[None,None]+list(t.coordinates[-4:])) for t in V.get(bn,[]) if any(x is not None for x in t.coordinates[-4:])]
        for t in V[gn]: t.coordinates=[(0,0),(0,0)]+[x or (0,0) for x in t.coordinates[2:]]
        base[gn]=bn; base[rn]=None; order+=[rn,gn] if rn not in order and gn not in order else []
        for t in f['cmap'].tables:
            if t.isUnicode(): t.cmap[ord(k)]=gn
    seen=[]; [seen.append(x) for x in order if x not in seen]; f.setGlyphOrder(seen); G.glyphOrder=seen
    if 'HVAR' in f:
        T=f['HVAR'].table
        def ix(n): return T.AdvWidthMap.mapping[n] if T.AdvWidthMap else seen.index(n)
        mp={n:ix(n) for n in seen[:n0]}
        for n in seen[n0:]: mp[n]=mp[base[n]] if base[n] else 0xFFFFFFFF
        z=ot.VarIdxMap(); z.mapping=mp; T.AdvWidthMap=z
    f['maxp'].numGlyphs=len(seen); f['post'].formatType=3.0; f['post'].extraNames=[]; f['post'].mapping={}
    o=io.BytesIO(); f.flavor='woff2'; f.save(o); return o.getvalue()
s=open(P,encoding='utf8').read(); R=','.join('U+%04X'%ord(k) for k in sorted(SET))
def rep(m):
    if 'U+0400-045F' not in m[0]: return m[0]
    if 'U+04B3' in m[0]: return m[0]
    n=re.search(r"font-family:'(\w+)'",m[0])[1]; d=re.search(r'base64,([^)]+)\)',m[0])[1]; q=patch(base64.b64decode(d),n); open(n+'.woff2','wb').write(q); print(n,len(d)*3//4,'→',len(q))
    return m[0].replace(d,base64.b64encode(q).decode()).replace('U+0400-045F','U+0400-045F,'+R)
out=re.sub(r'@font-face\{[^}]*\}',rep,s); open(sys.argv[1],'w',encoding='utf8').write(out)
