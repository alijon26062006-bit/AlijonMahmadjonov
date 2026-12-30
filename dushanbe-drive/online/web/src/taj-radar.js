// Cache only the static roads. Player, peers and aircraft always use live positions.
import { clamp } from './taj-data.js';

const SCALE=.66, PAD=64;

export class Radar {
  constructor(canvas) {
    this.image=document.createElement('canvas');
    this.image.width=canvas.width+2*PAD;
    this.image.height=canvas.height+2*PAD;
    this.ctx=this.image.getContext('2d');
    this.bounds=new WeakMap();
    this.cells=[];
  }
  roads(g,world,p) {
    // Keep exactly the same 780 m selection, including long runs crossing
    // cell edges. Comparing live paths also handles unloading and revisiting
    // a different room with the same cell IDs and world.version.
    const cells=this.cells, x=p.x*SCALE,z=p.z*SCALE;
    let n=0, dirty=this.x===undefined || Math.abs(x-this.x)>PAD || Math.abs(z-this.z)>PAD;
    for (const c of world.cells.values()) {
      if ((c.x-p.x)**2+(c.z-p.z)**2>=780**2 || !c.paths.length) continue;
      if (cells[n]!==c.paths) dirty=true;
      cells[n++]=c.paths;
    }
    if (n!==cells.length) dirty=true;
    cells.length=n;
    if (dirty) this.redraw(x,z);
    g.drawImage(this.image,this.x-x-this.image.width/2,this.z-z-this.image.height/2);
  }
  redraw(x,z) {
    this.x=x;this.z=z;
    const g=this.ctx, {width:w,height:h}=this.image;
    g.clearRect(0,0,w,h);
    g.save();g.translate(w/2-x,h/2-z);g.scale(SCALE,SCALE);
    g.lineCap='round';
    const left=(x-w/2)/SCALE-6, right=(x+w/2)/SCALE+6;
    const top=(z-h/2)/SCALE-6, bottom=(z+h/2)/SCALE+6;
    for (const paths of this.cells) for (const {kind,width,p} of paths) {
      let box=this.bounds.get(p);
      if (!box) {
        let l=p[0],r=l,t=p[1],b=t;
        for (let i=2;i<p.length;i+=2) {
          l=Math.min(l,p[i]);r=Math.max(r,p[i]);
          t=Math.min(t,p[i+1]);b=Math.max(b,p[i+1]);
        }
        this.bounds.set(p,box={l,r,t,b});
      }
      if (box.r<left || box.l>right || box.b<top || box.t>bottom) continue;
      g.beginPath();g.strokeStyle=kind<6?'#f4d397':kind<12?'#abbfbd':'#628a89';g.lineWidth=clamp(width,2.6,10);
      g.moveTo(p[0],p[1]);for(let i=2;i<p.length;i+=2)g.lineTo(p[i],p[i+1]);g.stroke();
    }
    g.restore();
  }
  nearest(places,p,fallback) {
    // By the triangle inequality the closest town cannot change before
    // travelling half the gap to the runner-up. This also works in flight.
    const prev=this.label;
    if (prev?.places===places && (p.x-prev.x)**2+(p.z-prev.z)**2<prev.range2) return prev.name ?? fallback;
    let name,best=Infinity,second=Infinity;
    for (const place of places) {
      if (place.kind>3) continue;
      const d=(place.x-p.x)**2+(place.z-p.z)**2;
      if (d<best) {second=best;best=d;name=place.name;}
      else if (d<second) second=d;
    }
    const range2=second===Infinity?Infinity:((Math.sqrt(second)-Math.sqrt(best))/2)**2;
    this.label={places,name,x:p.x,z:p.z,range2};
    return name ?? fallback;
  }
}
