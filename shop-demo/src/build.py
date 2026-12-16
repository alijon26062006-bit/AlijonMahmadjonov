import re,sys,os
S=os.path.dirname(os.path.abspath(__file__))
ICONS={'box':'package','code':'code-xml','dash':'layout-dashboard','zap':'zap','gift':'gift','head':'headphones','globe':'globe','shield':'shield','pad':'gamepad-2','key':'key-round','music':'music','tablet':'tablet','send':'send','plus':'plus','redo':'refresh-cw','menu':'menu','close':'x','up':'arrow-up','arrow':'arrow-right','chev':'chevron-right','check':'check','pin':'pin','copy':'copy','info':'info','alert':'circle-alert','lock':'lock','clock':'clock','search':'search','listp':'list-plus','help':'circle-help','chevl':'chevron-left','msg':'message-square-text','eye':'eye','eyeoff':'eye-off','trash':'trash-2','doc':'file-text','boxs':'package-search','warn':'triangle-alert','undo':'undo-2','house':'house','bag':'shopping-bag','swap':'arrow-right-left','wallet':'wallet','gem':'gem','clip':'clipboard-list','card':'credit-card','chartl':'chart-line','user':'user','gear':'settings','logout':'log-out','bell':'bell','moon':'moon','back':'arrow-left','grid2':'layout-grid','userplus':'user-plus','plug':'plug','grid':'layout-grid','trend':'trending-up','star':'star','compare':'git-compare','rocket':'rocket','compass':'compass','book':'book-text','chart':'chart-column','down':'chevron-down','shake':'handshake','cart':'shopping-cart','cloud':'cloud-upload','bulb':'lightbulb','users':'users','bank':'landmark','receipt':'receipt','dl':'download','shieldc':'shield-check','hist':'history','ban':'ban','upload':'upload','img':'image','filter':'filter','ext':'external-link','unlock':'lock-open','edit':'pencil','login':'log-in','lifebuoy':'life-buoy','scroll':'scroll-text','sliders':'sliders-horizontal','okc':'circle-check','xc':'circle-x','table':'table'}
sym=[]
used=set(re.findall(r"#i-([a-z0-9]+)|ico\('([a-z0-9]+)'\)|data-icons=\"([a-z0-9 ]+)\"",open(os.path.join(S,sys.argv[2])).read())) if len(sys.argv)>2 else None
if used is not None: used={w for t in used for g in t for w in g.split()}
for k,f in ICONS.items():
    if used is not None and k not in used: continue
    s=open(os.path.join(os.environ.get('LUCIDE_DIR',f'{S}/lucide'),'package/icons',f+'.svg')).read()
    inner=re.search(r'<svg[^>]*>(.*)</svg>',s,re.S).group(1)
    inner=re.sub(r'\s+',' ',inner).strip()
    sym.append(f'  <symbol id="i-{k}" viewBox="0 0 24 24">{inner}</symbol>')
sprite='<!-- Icons: Lucide (ISC License) -->\n<svg width="0" height="0" style="position:absolute" aria-hidden="true">\n'+'\n'.join(sym)+'\n</svg>'
src=open(os.path.join(S,sys.argv[2]) if len(sys.argv)>2 else f'{S}/index.src.html').read()
out=src.replace('{{SPRITE}}',sprite)
# FAQ for search engines (FAQPage), always the same questions and answers as on the page
def _faq_ld(html):
    import json, html as H
    qa=[]
    for q,a in re.findall(r'<button class="faq-q"[^>]*><span>(.*?)</span>.*?<div class="faq-a"[^>]*>(.*?)</div></div>',html,re.S):
        a=re.sub(r'<span data-sup-tg[^>]*>.*?</span>','',a,flags=re.S)  # shown only when the shop's Telegram is set
        t=lambda x:H.unescape(re.sub(r'\s+',' ',re.sub(r'<[^>]+>','',x))).strip()
        qa.append({"@type":"Question","name":t(q),"acceptedAnswer":{"@type":"Answer","text":t(a)}})
    if not qa: return ''
    return '<script type="application/ld+json">'+json.dumps({"@context":"https://schema.org","@type":"FAQPage","mainEntity":qa},ensure_ascii=False)+'</script>'
out=out.replace('{{FAQ_LD}}',_faq_ld(out))
open(sys.argv[1],'w').write(out)
print('built',len(out))
