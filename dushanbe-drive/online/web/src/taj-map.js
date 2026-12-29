import { clamp, degrees, dist } from './taj-data.js';

const W=800,H=540, colors=['#546b51','#8b9561','#a99d6c','#988261','#806854','#8d8070','#9da1a1','#dce3e6','#ffffff'].map(hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)));
const units=['Город','Город','Село','Посёлок','Местность','Место','Природа','Парк','Достопримечательность','Аэропорт'];
const mix=(a,b,u)=>a+(b-a)*u;
const norm=s=>s.toLowerCase().replaceAll('ё','е').replaceAll('ҷ','ч').replaceAll('ҳ','х').replaceAll('ӯ','у').replaceAll('ғ','г').replaceAll('қ','к').replaceAll('ӣ','и');
const path=(g,q,scale,at=0)=>{
  g.moveTo(q[at]*scale,q[at+1]*scale);
  for(let i=at+2;i<q.length;i+=2)g.lineTo(q[i]*scale,q[i+1]*scale);
};
export function topography(atlas) {
  const h=atlas.raster, c=document.createElement('canvas'); c.width=W;c.height=H;
  const a=c.getContext('2d'), data=a.createImageData(W,H);
  for(let z=0;z<H;z++)for(let x=0;x<W;x++) {
    const i=z*801+x,j=4*(z*W+x), t=clamp((h[i]-180)/655,0,7.99), k=Math.floor(t);
    const sun=clamp(.98+(h[i]-h[i+1])*.00093+(h[i]-h[i+801])*.00058,.46,1.44);
    for(let n=0;n<3;n++) data.data[j+n]=mix(colors[k][n],colors[k+1][n],t-k)*sun;
    data.data[j+3]=255;
  }
  a.putImageData(data,0,0);
  const base=document.createElement('canvas');base.width=W*2;base.height=H*2;
  const g=base.getContext('2d'); g.scale(2,2);
  g.beginPath();for(const ring of atlas.info.rings)path(g,ring,.001);
  g.lineWidth=1.2;g.strokeStyle='#afc9c2';g.stroke();g.clip('evenodd');
  g.drawImage(c,0,0);
  g.beginPath();for(const r of atlas.info.rivers)path(g,r,.01);g.lineWidth=.65;g.strokeStyle='#599fbd';g.stroke();
  g.beginPath();for (const r of atlas.info.lakes)path(g,r,.01);g.fillStyle='#4092b2';g.fill();
  for (const road of atlas.info.overview) {
    if (road[0]>4)continue;
    g.beginPath();path(g,road,.01,1);g.lineWidth=road[0]<=2?1.45:.5;
    g.strokeStyle=road[0]<=2?'#ffe89e':'#f4ede4a0';g.stroke();
  }
  return base;
}

function mark(g,x,y,r,c) {
  g.beginPath();g.arc(x,y,r,0,2*Math.PI);g.fillStyle=c;g.fill();g.lineWidth=1.4;g.strokeStyle='#102535';g.stroke();
}
const main=new Set(['Душанбе','Худжанд','Истаравшан','Пенджикент','Хорог','Куляб','Бохтар','Мургаб','Гарм','Исфара','Нурек']);
export class Picker {
  constructor(root,atlas,sites,start,back) {
    this.root=root;this.atlas=atlas;this.base=topography(atlas);
    this.towns=atlas.places.filter(p=>p.kind<2);
    this.counts=null;this.scope='city';
    this.all=[...sites,...atlas.fields,...atlas.places];
    const q=s=>root.querySelector(s);
    this.canvas=q('.tj-atlas');this.search=q('.tj-search');this.list=q('.tj-list');
    this.name=q('.tj-name');this.go=q('.tj-go');this.info=q('.tj-info');this.scopes=[...root.querySelectorAll('[data-scope]')];
    this.scopes.forEach(b=>b.onclick=()=>{
      this.scope=b.dataset.scope;
      this.population(this.counts);
      this.paint();
    });
    this.search.oninput=()=>this.filter(true);
    this.search.onkeydown=e=>{if(e.key==='Enter')this.search.blur()};
    this.go.onclick=()=>start(this.selected);
    q('.tj-close').onclick=back;
    this.tabs=[...root.querySelectorAll('[data-cat]')];
    this.tabs.forEach(b=>b.onclick=()=>{this.search.value='';this.tab=b.dataset.cat;this.filter(true)});
    this.canvas.onclick=e=>{
      const rect=this.canvas.getBoundingClientRect(), u=(e.clientX-rect.left)/rect.width,v=(e.clientY-rect.top)/rect.height;
      const x=(this.rot?v:u)*W*1000,z=(this.rot?1-u:v)*H*1000;
      const at={x,z};
      let closest=null,d=11500;
      for(const p of this.results)if(dist(at,p)<d){closest=p;d=dist(at,p);}
      if(closest)this.select(closest);
      else if(this.atlas.border.inside(x,z)) this.select({name:'Точка на карте',kind:10,x,z});
    };
    this.tab='towns';this.filter(true);
  }
  room(p) {
    if(this.scope==='country')return 'tj';
    if(p.roomId==null) {
      const town=p.kind<2?p:this.towns.find(c=>c.name===p.city) ||
        this.towns.reduce((a,b)=>dist(p,a)<dist(p,b)?a:b);
      p.roomId='c'+this.towns.indexOf(town);
    }
    return p.roomId;
  }
  label(room) {
    if(room==='tj')return 'Весь Таджикистан';
    const i=Number(room.slice(1)),name=this.towns[i].name;
    return this.towns.some((p,k)=>p.name===name && i!==k)?name+' №'+(i+1):name;
  }
  number(room) {
    return this.counts?(this.counts[room]||0)+' в сети':'…';
  }
  annotate(b) {
    const p=b.place,small=b.lastChild;
    small.textContent=p.kind===9?p.alias:p.kind<=1 && this.scope==='city'?this.number(this.room(p)):units[p.kind];
    small.classList.toggle('live',!!(this.counts && p.kind<=1 && this.scope==='city' && this.counts[this.room(p)]));
  }
  population(counts) {
    this.counts=counts;
    for(const b of this.scopes) {
      const on=b.dataset.scope===this.scope;
      b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on));
    }
    for(const b of this.list.children)this.annotate(b);
    if(!this.selected)return;
    const p=this.selected,room=this.room(p);
    this.info.textContent=(room==='tj'?'Общий мир':'Комната «'+this.label(room)+'»')+' · '+this.number(room)+' · ≈ '+Math.round(this.atlas.height(p.x,p.z))+' м';
    this.go.textContent=p.kind===9?'К самолёту  →':room==='tj'?'В общий мир  →':'Войти в город  →';
  }
  filter(reset) {
    const word=norm(this.search.value.trim());
    this.results=this.all.filter(p=>word ? norm(p.name+' '+p.alias).includes(word) :
      this.tab==='towns'?p.kind<=1:this.tab==='ports'?p.kind===9:this.tab==='sites'?p.kind===8 || (p.kind===5 && /крепост|музей|мавзол|саразм|сарез/i.test(p.name)):p.kind>=2&&p.kind<=7);
    if (!word && this.tab==='towns') this.results.sort((a,b)=>(b.name==='Душанбе')-(a.name==='Душанбе') || (main.has(b.name)-main.has(a.name)));
    this.tabs.forEach(b=>b.classList.toggle('active',!word && b.dataset.cat===this.tab));
    this.list.replaceChildren();this.list.scrollTop=0;
    const more=()=>{
      const i=this.list.querySelectorAll('button').length;
      for(const p of this.results.slice(i,i+60)) {
        const b=document.createElement('button'), text=document.createElement('span'),small=document.createElement('small');
        text.textContent=p.name; small.textContent=p.kind===9?p.alias:units[p.kind];
        b.append(text,small);b.onclick=()=>this.select(p);b.place=p;this.annotate(b);this.list.append(b);
      }
    };
    more();
    this.list.onscroll=()=>{if(this.list.scrollTop+this.list.clientHeight+5>=this.list.scrollHeight)more()};
    if (!this.results.length) this.list.textContent='По этому запросу ничего не найдено';
    if(reset && this.results.length)this.select(this.results[0]);else this.paint();
  }
  select(p) {
    this.selected=p;this.name.textContent=p.name;
    for (const b of this.list.children)b.classList.toggle('active',b.place===p);
    const [lon,lat]=degrees(p);
    this.name.title=lat.toFixed(4)+'° с. ш.   '+lon.toFixed(4)+'° в. д.';
    this.population(this.counts);
    this.paint();
  }
  paint() {
    const c=this.canvas, g=c.getContext('2d'), sel=this.selected;
    g.clearRect(0,0,c.width,c.height);g.drawImage(this.base,0,0);
    g.save();g.scale(2,2);g.font='bold 15px system-ui';g.lineJoin='round';
    const labels=[];
    for(const p of this.atlas.places) if(main.has(p.name) && p.kind<2) {
      const x=p.x*.001,y=p.z*.001;
      mark(g,x,y,3.9,'white');
      const text=p.name, u=x+(text==='Мургаб'?-70:7),v=y-5;
      if (labels.some(([a,b])=>Math.abs(a-u)<80&&Math.abs(b-v)<17))continue;
      labels.push([u,v]);g.lineWidth=3;g.strokeStyle='#0b202f';g.fillStyle='white';g.strokeText(text,u,v);g.fillText(text,u,v);
    }
    for(const p of this.results) if(p!==sel)mark(g,p.x*.001,p.z*.001,p.kind>=8?4.2:2.3,p.kind>=8?'#ffbd62':'#fff6cf');
    if(this.peers)for(const p of this.peers.values())mark(g,p.x*.001,p.z*.001,5,'#52ecff');
    if(this.pos)mark(g,this.pos.x*.001,this.pos.z*.001,6,'#52ecff');
    if(sel) {
      const x=sel.x*.001,y=sel.z*.001;
      mark(g,x,y,17,'#c7ff453d');mark(g,x,y,8,'#c6f53a');
      g.strokeStyle='white';g.lineWidth=1.7;g.stroke();
    }
    g.restore();
  }
}
