// Скорость: один снимок на ценник, даже когда рука дрожит. Ответ Claude здесь ровно секунда.
import { expect, it, vi } from 'vitest'
vi.mock('../src/lib/telegram', () => ({ initData: '' }))
import { SnapLogic } from '../src/scan/snap'
import { lookOf } from '../src/vision/memory'
const px=(s:number,i:number)=>{const v=Math.sin(i*127.1+s*74.7)*43758.5453;return 255*(v-Math.floor(v))}
const img=(s:number)=>({w:48,h:32,data:Uint8ClampedArray.from({length:6144},(_,i)=>px(s,i))})
it.each([0,5,8,12])('рука %d', async (shake) => {
  let now=0, seed=1, n=0; const wait:[number,()=>void][]=[]
  const l=new SnapLogic({currency:'KZT',maxPrice:1e8,rescan:false,strict:false}, async()=>({jpeg:{seed} as any,crop:null,look:lookOf(img(seed),img(seed+500),[])}),
    (j:any)=>{n++;return new Promise(r=>wait.push([now+1000,()=>r({value:j.seed*100,sure:true,currency:null,name:'Товар'+'абвгдежзик'[j.seed%10].repeat(5)})]))},()=>now)
  const t:number[]=[]
  for(seed=1;seed<=8;seed++){const t0=now;let got=0;for(let i=0;i<36;i++){now+=83;for(const w of wait.splice(0))w[0]<=now?w[1]():wait.push(w);for(let k=0;k<8;k++)await Promise.resolve()
    const g=Float32Array.from({length:576},(_,q)=>px(seed,q)+(px(i*7+1,q%7)-128)/128*shake*1.5);const r=l.step({grey:g,mean:128,spread:60,box:{x:0,y:0,w:1,h:1}},1,true);if(!got&&r.events.some(e=>e.kind==='add'))got=now-t0}t.push(got)}
  expect(Math.max(...t)).toBeLessThan(1800); expect(n).toBe(8)
})
