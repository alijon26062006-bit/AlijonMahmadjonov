// The lobby socket owns the identity. A scene only becomes playable after
// the matching room acknowledgement. Reconnect uses the same room and pose.
import { Peers } from './taj-peers.js';

const round=x=>Math.round(x*1000)/1000;
let request=0;
export class Network {
  constructor(j) {
    this.j=j; this.net=j.app.net;
    this.chat=j.$('.tj-chat');
    const field=this.chat.querySelector('input');
    j.$('.tj-chat-toggle').onclick=()=>{
      this.chat.hidden=!this.chat.hidden;
      if(!this.chat.hidden) {j.clear();field.focus()}
      else field.blur();
    };
    this.chat.onsubmit=e=>{
      e.preventDefault();
      const text=field.value.trim();
      if(text && this.online)this.net.send({tj:'say',text});
      field.value='';field.blur();this.chat.hidden=true;
    };
    this.poll=setInterval(()=>{if(!j.panel.hidden)this.counts()},5000);
  }
  counts() {
    if(this.net.acc)this.net.send({tj:'list'});
    else this.j.picker?.population(null);
  }
  state() {
    const {mode,p,world,car,hud}=this.j;
    const y=mode==='plane'?p.y:mode==='car'?car.y:world.ground(p.x,p.z);
    return [p.x,p.z,y,Math.atan2(Math.sin(p.yaw),Math.cos(p.yaw)),hud.hidden?0:p.speed||0,
      mode==='car'?0:mode==='foot'?1:2,mode==='car'?car.gp||0:p.pitch||0,mode==='car'?-car.gr||0:p.bank||0].map(round);
  }
  tick() {
    const now=performance.now();
    if(!this.online || now-this.last<95 || this.net.ws?.bufferedAmount>32000)return;
    this.net.send({tj:'move',s:this.state()});this.last=now;
  }
  join(room,hint) {
    this.room=room;
    this.hint=hint;
    this.resume=false;
    this.connected();
  }
  connected() {
    const j=this.j;
    if(!this.room) {if(j.picker)this.counts();return}
    const text=j.loading.querySelector('strong');
    text.textContent=(this.resume?'Восстанавливаю связь':'Подключаюсь')+' · '+j.picker.label(this.room);
    this.req=++request;
    clearTimeout(this.timeout);
    this.timeout=setTimeout(()=>this.error('Сервер не ответил. Проверьте подключение или обновите игру.'),15000);
    const a=j.app, c=j.cv.id;
    if(this.net.acc)this.net.send({tj:'join',room:this.room,c,p:a.paintOf(c),a:a.look0(),s:this.state(),req:this.req});
  }
  offline() {
    const j=this.j;
    j.picker?.population(null);
    if(!this.room)return;
    this.clear();
    j.screen(j.loading);
    j.loading.querySelector('strong').textContent='Связь прервалась. Подключаюсь снова…';
  }
  error(msg) {
    const j=this.j;
    j.release();
    j.screen(j.loading);
    j.loading.querySelector('strong').textContent=msg;
    const btn=j.$('[data-act=retry]');
    btn.textContent='Выбрать комнату';btn.hidden=false;
    j.retry=()=>{btn.hidden=true;btn.textContent='Повторить';j.map()};
  }
  status() {
    const j=this.j;
    j.$('.tj-online').textContent=j.picker.label(this.room)+' · '+(j.peers.players.size+1)+' в сети';
  }
  receive(m) {
    const j=this.j;
    if(m.tj==='list')return j.picker?.population(m.counts);
    if(!this.room || !j.running)return;
    if(m.tj==='error') {
      if(this.online)j.notify(m.msg);
      else if(m.req===this.req || !m.req)this.error(m.msg||'Не удалось войти');
      return;
    }
    if(m.room!==this.room)return;
    if(m.tj==='joined' && m.req===this.req && !this.online) {
      clearTimeout(this.timeout);
      this.id=m.id; this.online=true;this.last=-100;
      j.peers=new Peers(j);
      for(const p of m.peers)j.peers.add(p);
      if(!this.resume)j.space(m.peers);
      this.status();
      j.screen(j.hud);this.tick();j.draw();
      j.notify(this.resume?'Связь восстановлена':this.hint,5500);
      this.resume=true;
      return;
    }
    if(!this.online)return;
    if(m.tj==='frame')j.peers.frames(m.rows);
    else if(m.tj==='add') {j.peers.add(m.peer);this.status()}
    else if(m.tj==='drop') {j.peers.drop(m.id);this.status()}
    else if(m.tj==='say' && !j.app.muted.has(m.n)) {
      const log=j.$('.tj-log'),line=document.createElement('div');
      line.textContent=m.n+' — '+m.text;
      log.append(line);
      if(log.children.length>4)log.firstChild.remove();
      log.scrollTop=log.scrollHeight;
      if(this.chat.hidden)j.notify(line.textContent,5600);
    }
  }
  clear() {
    clearTimeout(this.timeout);
    this.online=false;
    this.j.peers?.dispose();this.j.peers=null;
    this.chat.hidden=true;
  }
  leave() {
    if(this.room)this.net.send({tj:'leave'});
    this.room=null;this.clear();
    this.j.$('.tj-log').replaceChildren();
    this.chat.querySelector('input').value='';
    if(this.j.done)clearInterval(this.poll);
  }
}
