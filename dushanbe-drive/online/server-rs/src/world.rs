// Город: кто где, общий поток машин, гонки, разговоры и голос рядом. В одном городе до max человек; лишние попадают в следующий такой же.
use crate::bank::{Bank, Hello, Out}; use crate::flow::{Body, Eye, Flow}; use crate::rules::Rules; use crate::util::*; use bytes::Bytes; use indexmap::IndexMap; use serde_json::{json, Map, Value}; use std::collections::HashMap; use std::sync::atomic::{AtomicUsize, Ordering}; use std::sync::Arc; use tokio::sync::{mpsc, Notify};
mod taj;
const HEAR: f64 = 45.0; const SEE: f64 = 450.0; const LOCK: i64 = 10500;
pub struct Client { pub ip: String, tx: Option<mpsc::UnboundedSender<Bytes>>, load: Arc<AtomicUsize>, pub bye: Arc<Notify>, alive: i64, tok: i32, pub acc: Option<String>, pub key: String, city: Option<String>, tj: Option<String>, name: String, car: String, paint: i64, face: String, plate: String, st: Option<[f64; 10]>, raw: String, at: i64, park: Option<[f64; 3]>, lock: i32, taxi: i32, hr: bool, mt: i64, rt: i64, pub wait: i32, pub gate: bool }
struct Race { id: u32, h: u32, k: String, l: i64, b: i64, at: i64, m: Vec<u32>, f: Map<String, Value> }
struct City { reg: usize, who: Vec<u32>, flow: Flow, races: IndexMap<u32, Race> }
pub struct World { pub bank: Bank, r: Arc<Rules>, max: usize, cities: IndexMap<String, City>, tj: taj::Rooms, pub cl: IndexMap<u32, Client>, me: HashMap<String, u32>, nid: u32, rid: u32, pub weather: Vec<Value>, tick: u32, last: i64 }

pub fn frame(op: u8, d: &[u8]) -> Bytes { let n = d.len(); let mut v = Vec::with_capacity(n + 10); v.push(128 | op); if n < 126 { v.push(n as u8); } else if n < 65536 { v.extend([126, (n >> 8) as u8, n as u8]); } else { v.push(127); v.extend((n as u64).to_be_bytes()); } v.extend_from_slice(d); v.into() }
pub fn text(o: &Value) -> Bytes { frame(1, o.to_string().as_bytes()) }
fn arr<const N: usize>(v: &Value) -> Option<[f64; N]> { let a = v.as_array()?; if a.len() != N { return None; } let mut o = [0.0; N]; for (i, x) in a.iter().enumerate() { o[i] = fin(x)?; } Some(o) }
fn r2(v: f64) -> f64 { round(v * 100.0) / 100.0 }
fn near(a: &Client, b: &Client, d: f64) -> bool { matches!((&a.st, &b.st), (Some(p), Some(q)) if dist(p[0], p[1], q[0], q[1]) < d) }
impl Client {
  fn raw(&self, f: &Bytes) { if let Some(t) = &self.tx { if self.load.load(Ordering::Relaxed) < 262_144 { self.load.fetch_add(f.len(), Ordering::Relaxed); let _ = t.send(f.clone()); } } } // кто не успевает принимать, пропускает, а не копит
  fn card(&self, id: u32) -> Value { json!({ "i": id, "n": self.name, "c": self.car, "p": self.paint, "a": self.face, "k": self.park.map(|p| p.map(num)), "l": self.lock, "t": self.taxi, "g": self.plate }) } }
impl Race { fn json(&self) -> Value { json!({ "id": self.id, "h": self.h, "k": self.k, "l": self.l, "b": self.b, "at": self.at, "m": self.m, "f": self.f }) } }

impl World {
  pub fn new(bank: Bank, r: Arc<Rules>, max: usize) -> World { World { weather: vec![Value::Null; r.reg.len()], bank, r, max, cities: IndexMap::new(), tj: taj::Rooms::default(), cl: IndexMap::new(), me: HashMap::new(), nid: 0, rid: 0, tick: 0, last: now() } }
  pub fn stat(&self) -> Value { json!({ "ok": 1, "players": self.cities.values().map(|c| c.who.len()).sum::<usize>() + self.tj.count(), "tj": self.tj.count(), "cities": self.cities.len(), "max": self.max, "weather": self.weather[0], "google": self.bank.set("google"), "open": 1 }) }
  pub fn join(&mut self, ip: String, tx: mpsc::UnboundedSender<Bytes>, load: Arc<AtomicUsize>) -> Option<(u32, Arc<Notify>)> { if self.cl.len() >= 1500 { return None; } loop { self.nid = self.nid % 65000 + 1; if !self.cl.contains_key(&self.nid) { break; } } let bye = Arc::new(Notify::new()); self.cl.insert(self.nid, Client { ip, tx: Some(tx), load, bye: bye.clone(), alive: now(), tok: 90, acc: None, key: String::new(), city: None, tj: None, name: String::new(), car: String::new(), paint: 0, face: String::new(), plate: String::new(), st: None, raw: String::new(), at: 0, park: None, lock: 0, taxi: 0, hr: false, mt: 0, rt: 0, wait: 0, gate: false }); Some((self.nid, bye)) }
  pub fn quit(&mut self, id: u32) { self.gone(id); self.cl.shift_remove(&id); }
  pub fn heard(&mut self, id: u32) -> bool { self.cl.get_mut(&id).map(|c| c.alive = now()).is_some() }
  pub fn pay(&mut self, id: u32) -> bool { self.cl.get_mut(&id).map_or(false, |c| { c.tok -= 1; c.tok >= 0 }) } // не больше 60 сообщений в секунду
  pub fn raw(&self, id: u32, f: &Bytes) { if let Some(c) = self.cl.get(&id) { c.raw(f); } }
  pub fn say_to(&self, id: u32, o: Value) { self.raw(id, &text(&o)); }
  pub fn airports(&self) -> Vec<(String, String)> { self.r.reg.iter().map(|q| (q.name.clone(), q.wx.clone())).collect() }
  pub fn everyone(&self, o: Value) { let f = text(&o); for c in self.cl.values() { c.raw(&f); } }
  fn all(&self, city: &str, o: Value, but: u32) { if let Some(r) = self.cities.get(city) { let f = text(&o); for i in &r.who { if *i != but { self.raw(*i, &f); } } } }
  pub fn push(&mut self, acc: &str) { if let Some(c) = self.me.get(acc).copied() { self.say_to(c, json!({ "u": self.bank.view(acc, false) })); self.sign(c); } }
  // игрок сменил номер машины: остальные видят новый сразу
  fn sign(&mut self, me: u32) { let Some(c) = self.cl.get_mut(&me) else { return }; let (Some(city), Some(a)) = (c.city.clone(), c.acc.as_ref().and_then(|a| self.bank.acc.get(a))) else { return }; if c.plate == a.plate { return; } c.plate = a.plate.clone(); let v = c.card(me); self.all(&city, json!({ "c": v }), me); }
  fn expire_cls(&mut self, me: u32, id: &str, at: i64) {
    if !self.bank.expire_cls(id, at) { return; }
    let a = &self.bank.acc[id];
    let c = &mut self.cl[&me];
    if c.car == "cls63" {
      c.car = a.car.clone();
      c.paint = a.paint.get(&a.car).copied().unwrap_or(0);
      if let Some(city) = c.city.clone() {
        let card = c.card(me);
        self.all(&city, json!({ "c": card }), me);
      }
    }
    self.taj_expire_cls(me, id);
    self.say_to(me, json!({ "clsExpired": 1, "u": self.bank.view(id, true) }));
  }

  pub fn second(&mut self) {
    let n = now();
    let due: Vec<_> = self.me.iter().filter_map(|(id, me)| {
      let until = self.bank.acc.get(id)?.cls_until;
      (until > 0 && until <= n).then(|| (*me, id.clone()))
    }).collect();
    for (me, id) in due { self.expire_cls(me, &id, n); }
    let mut dead = vec![]; let ping = frame(9, &[]); for (id, c) in &mut self.cl { c.tok = (c.tok + 60).min(180); if n - c.alive > 25000 { dead.push(*id); } else if n - c.alive > 8000 { c.raw(&ping); } } for id in dead { let b = self.cl[&id].bye.clone(); self.quit(id); b.notify_one(); } }

  // ---- гонки внутри города: сервер держит список и общее время старта, машины едут у игроков
  fn tell(&self, city: &str, id: u32) { if let Some(q) = self.cities.get(city).and_then(|r| r.races.get(&id)) { self.all(city, json!({ "r": q.json() }), 0); } }
  fn quit_race(&mut self, city: &str, me: u32, only: Option<u32>) { let Some(r) = self.cities.get_mut(city) else { return }; let mut l = vec![]; for q in r.races.values_mut() { if only.map_or(false, |o| o != q.id) { continue; } if let Some(i) = q.m.iter().position(|m| *m == me) { q.m[i] = 0; l.push((q.id, q.m.iter().any(|m| *m != 0))); } } for (id, on) in l { if on { self.tell(city, id); } else { self.cities[city].races.shift_remove(&id); self.all(city, json!({ "r": { "x": id } }), 0); } } }
  fn race(&mut self, me: u32, city: &str, m: &Value) { let n = now(); let old: Vec<u32> = self.cities[city].races.values().filter(|q| n > q.at + 900_000).map(|q| q.id).collect(); for id in old { self.cities[city].races.shift_remove(&id); self.all(city, json!({ "r": { "x": id } }), 0); }
    let id = |k: &str| fin(get(m, k)).filter(|v| *v >= 0.0).map_or(0, |v| v as u32); if yes(get(m, "out")) { return self.quit_race(city, me, Some(id("out"))); }
    if yes(get(m, "fin")) { let id = id("fin"); if let Some(q) = self.cities[city].races.get_mut(&id) { if q.m.contains(&me) && !q.f.contains_key(&me.to_string()) && n > q.at + 20000 { q.f.insert(me.to_string(), json!((n - q.at).clamp(0, 900_000))); self.tell(city, id); } } return; }
    if yes(get(m, "in")) { let id = id("in"); let Some(q) = self.cities[city].races.get(&id) else { return }; if q.m.contains(&me) { return; } let deny = |t: &str| self.say_to(me, json!({ "r": { "no": t } })); if q.at - n < LOCK { return deny("Гонка уже начинается"); } let i = q.m.iter().position(|m| *m == 0).unwrap_or(q.m.len()); if i >= 10 { return deny("Мест больше нет"); } self.quit_race(city, me, None); if let Some(q) = self.cities[city].races.get_mut(&id) { if i < q.m.len() { q.m[i] = me; } else { q.m.push(me); } } return self.tell(city, id); }
    let k = get(m, "k").as_str().unwrap_or("").to_string(); let c = &self.cl[&me]; if !self.r.reg[self.cities[city].reg].tracks.contains_key(&k) || self.cities[city].races.len() >= 6 || n - c.rt < 3000 { return; } self.cl[&me].rt = n; self.quit_race(city, me, None); self.rid += 1; let id = self.rid; self.cities[city].races.insert(id, Race { id, h: me, k, l: int(get(m, "l")).clamp(1, 5), b: int(get(m, "b")).clamp(0, 5), at: n + 40000, m: vec![me], f: Map::new() }); self.tell(city, id) }

  pub fn leave(&mut self, me: u32) { self.taj_leave(me); let Some(city) = self.cl.get(&me).and_then(|c| c.city.clone()) else { return }; self.quit_race(&city, me, None); if let Some(c) = self.cl.get_mut(&me) { c.city = None; } let r = &mut self.cities[&city]; r.who.retain(|i| *i != me); let empty = r.who.is_empty(); self.all(&city, json!({ "q": me }), 0); if empty { self.cities.shift_remove(&city); } }
  fn enter(&mut self, me: u32, acc: &str, m: &Value) { self.leave(me); let base = clean(get(m, "j"), 20).to_lowercase(); let g = (int(get(m, "rg")).max(0) as usize).min(self.r.reg.len() - 1); let base = if g > 0 { self.r.reg[g].name.to_lowercase() } else if base.is_empty() || self.r.reg[1..].iter().any(|q| base.starts_with(&q.name.to_lowercase())) { "душанбе".to_string() } else { base }; let mut i = 1; let key = loop { let k = if i > 1 { format!("{base} {i}") } else { base.clone() }; if self.cities.get(&k).map_or(true, |r| r.who.len() < self.max) { break k; } i += 1; };
    if !self.cities.contains_key(&key) { if self.cities.len() >= 200 { return self.say_to(me, json!({ "e": "Сервер переполнен, попробуйте позже" })); } self.cities.insert(key.clone(), City { reg: g, who: vec![], flow: Flow::new(self.r.clone(), g, now() as f64 / 1000.0 % 1e5), races: IndexMap::new() }); }
    self.face(acc, m); let Ok(a) = self.bank.a(acc) else { return }; a.live.go(g); if let Some(c) = get(m, "c").as_str() { if a.cars.iter().any(|q| q == c) { a.wheel(c); } } let plate = a.plate.clone(); let (name, car, face, paint) = (a.name.clone(), a.car.clone(), a.face.clone(), a.paint.get(&a.car).copied().unwrap_or(0)); self.bank.save(acc);
    let c = &mut self.cl[&me]; c.name = if name.is_empty() { format!("Гость {}", 100 + me % 900) } else { name }; c.car = car; c.paint = paint; c.face = face; c.plate = plate; c.st = None; c.park = None; c.lock = 0; c.taxi = 0; c.city = Some(key.clone()); let (n, card) = (c.name.clone(), c.card(me)); let l: Vec<Value> = self.cities[&key].who.iter().map(|i| self.cl[i].card(*i)).collect(); self.cities[&key].who.push(me); let r = &self.cities[&key];
    self.say_to(me, json!({ "me": me, "n": n, "city": key, "l": l, "W": self.weather[r.reg], "now": now(), "t": num(r.flow.t) })); if !r.races.is_empty() { self.say_to(me, json!({ "r": r.races.values().map(|q| q.json()).collect::<Vec<_>>() })); } self.all(&key, json!({ "a": card }), me); }

  // ---- одно сообщение игры. Просьба к счёту («op») возвращается наружу: на неё отвечают после записи на диск
  pub fn say(&mut self, me: u32, m: &Value) -> bool {
    if m.get("tj").is_some() { self.taj_message(me, m); return false; }
    if m.get("auth").is_some() { self.hello(me, m); return false; } let Some(c) = self.cl.get(&me) else { return false }; let Some(acc) = c.acc.clone() else { self.say_to(me, json!({ "e": "Обновите страницу" })); return false };
    if c.tj.is_some() { return self.taj_other(me, m); }
    if m.get("op").is_some() || m.get("j").is_some() || m.get("car").is_some() {
      self.expire_cls(me, &acc, now());
    }
    if m.get("op").is_some() { return true; }
    let look = get(m, "look"); if yes(look) { self.face(&acc, look); self.bank.save(&acc); return false; } if m.get("j").is_some() { self.enter(me, &acc, m); return false; } if yes(get(m, "out")) { self.leave(me); return false; }
    if let Some(car) = get(m, "car").as_str() { if let Ok(a) = self.bank.a(&acc) { if a.live.work.as_ref().map_or(false, |w| w.car == car && !car.is_empty()) { let c = &mut self.cl[&me]; c.car = car.into(); c.paint = 0; if let Some(city) = c.city.clone() { let v = c.card(me); self.all(&city, json!({ "c": v }), me); } return false; } if a.cars.iter().any(|q| q == car) { if let Some(p) = m.get("p").map(tonum).filter(|p| *p >= 0.0 && *p < 8.0) { a.paint.insert(car.into(), p as i64); } let p = a.paint.get(car).copied().unwrap_or(0); if !yes(get(m, "tmp")) { a.wheel(car); self.bank.save(&acc); } let c = &mut self.cl[&me]; c.car = car.into(); c.paint = p; if let Some(city) = c.city.clone() { let v = c.card(me); self.all(&city, json!({ "c": v }), me); } return false; } } }
    let Some(city) = self.cl[&me].city.clone() else { return false };
    if get(m, "s").is_array() { let Some(s) = arr::<10>(get(m, "s")) else { return false }; if s[0].abs() > 1e5 || s[1].abs() > 1e5 || s[3].hypot(s[4]) > 110.0 { return false; } let n = now(); let c = &mut self.cl[&me]; let dt = if c.at != 0 { ((n - c.at) as f64 / 1000.0).min(2.0) } else { 0.0 }; c.st = Some(s); c.at = n; c.raw = s.iter().map(|v| num(*v).to_string()).collect::<Vec<_>>().join(","); self.bank.moved(&acc, &s, dt); return false; }
    if let Some(h) = m.get("hr") { self.cl[&me].hr = yes(h); return false; }
    if get(m, "b").is_array() { if let (Some([n, vx, vz, r]), Some(s)) = (arr::<4>(get(m, "b")), self.cl[&me].st) { if vx.hypot(vz) <= 60.0 { self.cities[&city].flow.bump(n, [s[0], s[1]], vx, vz, r.clamp(-4.0, 4.0)); } } return false; }
    if get(m, "r").is_object() { self.race(me, &city, get(m, "r")); return false; } if yes(get(m, "w")) { self.all(&city, json!({ "w": me, "k": int(get(m, "w")) }), me); return false; } if let Some(h) = m.get("h") { self.all(&city, json!({ "h": me, "on": yes(h) as i32 }), me); return false; }
    if let Some(k) = m.get("k") { let p = arr::<3>(k).map(|p| p.map(r2)); self.cl[&me].park = p; self.all(&city, json!({ "k": p.map(|p| p.map(num)), "i": me }), me); return false; }
    if let Some(l) = m.get("l") { let l = yes(l) as i32; self.cl[&me].lock = l; self.all(&city, json!({ "l": l, "i": me }), me); return false; } if let Some(t) = m.get("t") { let t = yes(t) as i32; self.cl[&me].taxi = t; self.all(&city, json!({ "t": t, "i": me }), me); return false; }
    if let Some(s) = get(m, "m").as_str() { let s: String = s.chars().filter(|c| *c >= ' ' && *c != '<' && *c != '>').collect(); let x = cut(s.trim(), 90); let n = now(); if x.is_empty() || n - self.cl[&me].mt < 700 { return false; } self.cl[&me].mt = n; self.around(me, &city, 60.0, &text(&json!({ "m": x, "i": me }))); return false; }
    // выстрел или удар: [кого, в голову, куда смотрит]. Сервер решает, попал ли, и рассказывает тем, кто рядом
    if let Some([to, head, yaw]) = arr::<3>(get(m, "f")) { let to = to as u32; let b = self.cl.get(&to).filter(|c| c.city.as_deref() == Some(city.as_str())).and_then(|c| c.acc.clone()); if let Some((w, hit)) = self.bank.shoot(&acc, b, head > 0.0, yaw) { let at = if hit.is_some() { to } else { 0 }; self.around(me, &city, 260.0, &text(&json!({ "f": [me, w, at] }))); let (h, left) = self.bank.acc.get(&acc).map_or((json!(0), json!(0)), |a| (json!(a.hunt), json!(a.arms.get(&w)))); self.say_to(me, json!({ "ht": hit.as_ref().map_or(json!([0]), |h| json!([to, h.dmg, h.down as i32])), "hunt": h, "k": left })); if let Some(h) = hit { self.say_to(to, json!({ "hp": [h.hp, me, h.dmg, h.down as i32] })); if h.down { self.push(&h.to); } } } return false; }
    // личное: сесть в машину, рукопожатие; деньги и заказы такси идут только через счета
    if let Some(o) = fin(get(m, "to")).map(|v| v as u32) { let x = get(m, "x"); if !self.cities[&city].who.contains(&o) || !(x.is_object() || x.is_array()) || ["paid", "took", "call"].iter().any(|k| x.get(k).is_some()) { return false; } if x.to_string().encode_utf16().count() < 400 { self.say_to(o, json!({ "x": x, "i": me })); } } false }
  fn around(&self, me: u32, city: &str, d: f64, f: &Bytes) { let c = &self.cl[&me]; for i in &self.cities[city].who { if *i != me && near(&self.cl[i], c, d) { self.raw(*i, f); } } }
  pub fn voice(&self, me: u32, d: &[u8]) { let Some(c) = self.cl.get(&me) else { return }; let Some(city) = &c.city else { return }; if c.st.is_none() || d.len() < 4 || d.len() > 1400 { return; } let mut v = (me as u16).to_le_bytes().to_vec(); v.extend_from_slice(d); self.around(me, city, HEAR, &frame(2, &v)); }

  // ---- счёт игрока: вход по ключу телефона, один вход за раз
  fn face(&mut self, acc: &str, m: &Value) { if let Ok(a) = self.bank.a(acc) { if get(m, "n").is_string() { a.name = name(get(m, "n")); } if let Some(f) = get(m, "a").as_str() { if re_face().is_match(f) { a.face = self.r.t.fit(f, &a.wear); } } } }
  fn seat(&mut self, me: u32, acc: &str) { if let Some(old) = self.me.get(acc).copied().filter(|o| *o != me) { self.say_to(old, json!({ "kick": 1 })); if let Some(c) = self.cl.get_mut(&old) { c.acc = None; } self.leave(old); if let Some(c) = self.cl.get_mut(&old) { c.tx = None; } } self.me.insert(acc.into(), me); self.bank.on.insert(acc.into()); if let Some(c) = self.cl.get_mut(&me) { self.bank.cls_login(acc, &c.ip); c.acc = Some(acc.into()); } }
  fn hello(&mut self, me: u32, m: &Value) { let Some(ip) = self.cl.get(&me).map(|c| c.ip.clone()) else { return }; let acc = match self.bank.auth(m, &ip) { Err(e) => return self.say_to(me, json!({ "e": e.msg })), Ok(None) => return self.say_to(me, json!({ "e": "Обновите страницу" })), Ok(Some(Hello::New)) => return self.say_to(me, json!({ "new": 1 })), Ok(Some(Hello::Ban(b))) => return self.say_to(me, json!({ "ban": b })), Ok(Some(Hello::In(a))) => a }; self.sit(me, m, &acc, Value::Null); }
  // занять место: из hello или после входа через Google, логин, код поддержки
  pub fn sit(&mut self, me: u32, m: &Value, acc: &str, more: Value) { if !self.cl.contains_key(&me) { return; } if self.cl[&me].acc.as_ref().map_or(false, |a| a != acc) { self.gone(me); } self.cl[&me].key = keyof(get(m, "auth").as_str().unwrap_or("")); self.seat(me, acc); let mut v = json!({ "you": self.bank.view(acc, true) }); if let Value::Object(x) = more { for (k, x) in x { v[k] = x; } } self.say_to(me, v); }
  // хозяин закрыл доступ: сказать и выйти из счёта
  pub fn off(&mut self, acc: &str) { if let Some(c) = self.me.get(acc).copied() { self.say_to(c, json!({ "ban": self.bank.shut(acc) })); self.gone(c); } }
  fn gone(&mut self, me: u32) { self.leave(me); let Some(a) = self.cl.get_mut(&me).and_then(|c| c.acc.take()) else { return }; if self.me.get(&a) == Some(&me) { self.me.remove(&a); self.bank.on.remove(&a); } self.bank.save(&a); }
  pub fn pal(&self, me: u32, id: &Value) -> Option<(u32, String)> { let o = fin(id)? as u32; let r = self.cities.get(self.cl.get(&me)?.city.as_ref()?)?; if !r.who.contains(&o) { return None; } Some((o, self.cl.get(&o)?.acc.clone()?)) }
  // ответ на просьбу: изменение уже на диске
  pub fn reply(&mut self, me: u32, acc: &str, n: i64, res: R<Out>) { let Some(c) = self.cl.get(&me) else { return }; let mut v = match res { Err(e) => json!({ "re": n, "e": e.msg }), Ok(r) => { if c.acc.as_deref() != Some(acc) { return; } let mut o = r.v; if let Some(b) = r.swap { self.leave(me); self.me.remove(acc); self.bank.on.remove(acc); self.seat(me, &b); o.insert("you".into(), self.bank.view(&b, true)); } if r.bye { self.leave(me); self.me.remove(acc); self.bank.on.remove(acc); self.cl[&me].acc = None; }
      let city = self.cl[&me].city.clone(); if let Some(x) = r.call { let mut k = 0; if let Some(c) = city.and_then(|c| self.cities.get(&c)) { let f = text(&json!({ "x": { "call": x }, "i": me })); for i in &c.who { if *i != me && self.cl[i].taxi != 0 { k += 1; self.raw(*i, &f); } } } o.insert("n".into(), json!(k)); } if let Some(p) = r.took { self.say_to(p, json!({ "x": { "took": 1 }, "i": me })); } if let Some(b) = &r.ping { self.push(b); } if let Some(b) = r.paid { if let Some(p) = self.me.get(&b) { self.say_to(*p, json!({ "u": self.bank.view(&b, false), "gave": o.get("pay") })); } } json!({ "re": n, "r": o }) } };
    if let Some(a) = &self.cl[&me].acc { v["u"] = self.bank.view(a, false); } self.say_to(me, v); self.sign(me); }

  // ---- шаг города: 15 раз в секунду поток машин и положения игроков
  pub fn step(&mut self) { let n = now(); let dt = ((n - self.last) as f64 / 1000.0).clamp(0.0, 0.25); self.last = n; self.tick = self.tick.wrapping_add(1); let far = self.tick % 15 == 0; let h = (n / 3_600_000 + 5) % 24; let busy = (7..9).contains(&h) || (17..19).contains(&h); let size = &self.r.t.size; let cl = &self.cl;
    for r in self.cities.values_mut() { let (mut eyes, mut bodies) = (vec![], vec![]); for i in &r.who { let c = &cl[i]; let z = size.get(&c.car).copied().unwrap_or([2.0, 0.8]); if let Some(s) = c.st { let foot = s[8] == 2.0; let z = if foot { [0.35, 0.35] } else { z }; eyes.push(Eye { x: s[0], z: s[1], max: if c.hr { 48 } else if busy { 40 } else { 0 } }); if s[8] != 3.0 { bodies.push(Body { x: s[0], z: s[1], yaw: s[2], vx: s[3], vz: s[4], hl: z[0], hw: z[1], foot }); } } if let Some(p) = c.park { bodies.push(Body { x: p[0], z: p[1], yaw: p[2], vx: 0.0, vz: 0.0, hl: z[0], hw: z[1], foot: false }); } }
      if eyes.is_empty() { continue; } r.flow.tick(dt, &eyes, &bodies, 30, 500);
      let rows: Vec<(u32, String)> = r.who.iter().filter(|i| cl[*i].st.is_some()).map(|i| (*i, format!("[{i},{},{}]", n - cl[i].at, cl[i].raw))).collect();
      for i in &r.who { let c = &cl[i]; let Some(s) = c.st else { continue }; let mut o = String::from("{\"p\":["); for (k, row) in &rows { if k != i && (far || near(&cl[k], c, SEE)) { if o.len() > 6 { o.push(','); } o.push_str(row); } } if o.len() > 6 { o.push_str("]}"); c.raw(&frame(1, o.as_bytes())); } if self.tick.wrapping_add(*i) % 2 != 0 { continue; }
        let mut l: Vec<(f64, &crate::flow::Car)> = r.flow.cars.iter().map(|q| (dist(q.x, q.z, s[0], s[1]), q)).filter(|q| q.0 < 330.0).collect(); l.sort_by(|a, b| a.0.total_cmp(&b.0)); l.truncate(60); let mut b = vec![255u8, 255, l.len() as u8, 0]; b.extend(r.flow.t.to_le_bytes()); let u16_ = |v: f64| (round(v).clamp(0.0, 65535.0) as u16).to_le_bytes();
        for (_, q) in l { b.extend(q.n.to_le_bytes()); b.extend([q.kind, q.tint]); b.extend((round((q.x + 2100.0) * 14.0).rem_euclid(65536.0) as u16).to_le_bytes()); b.extend((round((q.z + 3300.0) * 11.0).rem_euclid(65536.0) as u16).to_le_bytes()); /* по кругу: на трассе в сто километров игра сама берёт ближайшее к игроку */ b.extend(u16_((q.yaw / 6.283185307).rem_euclid(1.0) * 65535.0)); b.extend([round(q.v * 10.0).clamp(0.0, 255.0) as u8, q.brake as u8 | if q.loose > 0.0 { 2 } else { 0 } | match q.turn { 1 => 4, -1 => 8, _ => 0 }]); } c.raw(&frame(2, &b)); } } }
}
