// Поездки по стране используют тот же вход, но отдельные комнаты и координаты.
// В частности, эти метры никогда не попадают в расчёт пробега или заказов города.
use super::*;
use std::f64::consts::{PI, TAU};

const TOWNS: u8 = 80;
const COUNTRY_LIMIT: usize = 160;
const NEAR_LIMIT: usize = 32;
type State = [f64; 8]; // x, z, высота, курс, м/с, режим, тангаж, крен

#[derive(Default)]
pub(super) struct Rooms {
    groups: HashMap<String, IndexMap<u32, Peer>>,
    tick: u32,
}

impl Rooms {
    pub(super) fn count(&self) -> usize {
        self.groups.values().map(IndexMap::len).sum()
    }
}

struct Peer {
    name: String,
    car: String,
    paint: i64,
    face: String,
    pos: State,
    row: String,
}

impl Peer {
    fn update(&mut self, id: u32, pos: State) {
        self.pos = pos;
        let [x, z, y, yaw, speed, mode, pitch, bank] = pos;
        // Кодируем числовой ряд один раз для всех получателей.
        self.row = format!("[{id},{x},{z},{y},{yaw},{speed},{mode},{pitch},{bank}]");
    }

    fn card(&self, id: u32) -> Value {
        json!({"id":id,"n":self.name,"c":self.car,"p":self.paint,"a":self.face,"s":self.pos.map(num)})
    }
}

fn room_name(room: &str) -> bool {
    room == "tj" || room.strip_prefix('c').and_then(|s| s.parse::<u8>().ok())
        .is_some_and(|i| i < TOWNS && room == format!("c{i}"))
}

fn position(v: &Value) -> Option<State> {
    let [x, z, y, yaw, speed, mode, pitch, bank] = arr::<8>(v)?;
    if !(0.0..=800_000.0).contains(&x) || !(0.0..=540_000.0).contains(&z)
        || !(-100.0..=11_000.0).contains(&y) || yaw.abs() > 1e6
        || !matches!(mode, 0.0 | 1.0 | 2.0) || pitch.abs() > PI || bank.abs() > PI
        || speed.abs() > [120.0, 15.0, 200.0][mode as usize]
    {
        return None;
    }
    let r3 = |n: f64| round(n * 1000.0) / 1000.0;
    Some([r2(x), r2(z), r2(y), r3((yaw + PI).rem_euclid(TAU) - PI),
          r2(speed), mode, r3(pitch), r3(bank)])
}

impl World {
    fn taj_all(&self, room: &str, except: u32, event: Value) {
        let Some(group) = self.tj.groups.get(room) else { return };
        let f = text(&event);
        for &id in group.keys() {
            if id != except { self.raw(id, &f); }
        }
    }

    // Вызывается и при смене профиля, отключении или повторном входе с другого устройства.
    pub(super) fn taj_leave(&mut self, me: u32) {
        let Some(room) = self.cl.get_mut(&me).and_then(|c| c.tj.take()) else { return };
        let Some(group) = self.tj.groups.get_mut(&room) else { return };
        group.swap_remove(&me);
        if group.is_empty() {
            self.tj.groups.remove(&room);
        } else {
            self.taj_all(&room, me, json!({"tj":"drop","room":room,"id":me}));
        }
    }

    pub(super) fn taj_expire_cls(&mut self, me: u32, acc: &str) {
        let Some(room) = self.cl[&me].tj.as_deref() else { return };
        let Some(p) = self.tj.groups.get_mut(room).and_then(|g| g.get_mut(&me)) else { return };
        if p.car != "cls63" { return; }
        let a = &self.bank.acc[acc];
        p.car = a.car.clone();
        p.paint = a.paint.get(&p.car).copied().unwrap_or(0);
        let peer = p.card(me);
        self.taj_all(room, me, json!({"tj":"add","room":room,"peer":peer}));
    }

    // Не даём параллельно участвовать в городских заданиях с последней точкой старой поездки.
    pub(super) fn taj_other(&self, me: u32, m: &Value) -> bool {
        let msg = "Сначала завершите поездку по карте";
        if let Some(op) = m.get("op") {
            if matches!(op.as_str(), Some("exit" | "orders" | "seen" | "prof" | "posts")) {
                return true;
            }
            self.say_to(me, json!({"re":int(get(m,"n")), "e":msg}));
        } else if m.get("j").is_some() {
            self.say_to(me, json!({"e":msg}));
        }
        false
    }

    pub(super) fn taj_message(&mut self, me: u32, m: &Value) {
        let req = get(m,"req").as_u64().filter(|i| *i < (1 << 53)).unwrap_or(0);
        let err = |w: &World, msg: &str| w.say_to(me, json!({"tj":"error","msg":msg,"req":req}));
        let Some(c) = self.cl.get(&me) else { return };
        let Some(acc) = c.acc.as_ref().filter(|id| self.me.get(*id) == Some(&me)) else {
            return err(self,"Войдите в игру");
        };
        match get(m,"tj").as_str() {
            Some("list") => {
                let counts: Map<_,_> = self.tj.groups.iter()
                    .map(|(name,g)| (name.clone(),json!(g.len()))).collect();
                self.say_to(me, json!({"tj":"list","counts":counts}));
            }
            Some("leave") => self.taj_leave(me),
            Some("join") => {
                if c.city.is_some() { return err(self,"Сначала выйдите из города"); }
                let acc = acc.clone();
                self.expire_cls(me, &acc, now());
                if let Err(msg) = self.taj_join(me, &acc, m, req) { err(self, msg); }
            }
            Some("move") => {
                let Some(room) = &c.tj else { return };
                let Some(pos) = position(get(m,"s")) else { return };
                if let Some(p) = self.tj.groups.get_mut(room).and_then(|g| g.get_mut(&me)) {
                    p.update(me, pos);
                }
            }
            Some("say") => {
                let Some(room) = &c.tj else { return };
                let Some(raw) = get(m,"text").as_str() else { return };
                let n = now();
                if n - c.mt < 700 { return; }
                let clean: String = raw.chars().filter(|c| !c.is_control() && !matches!(c, '<' | '>')).collect();
                let text = cut(clean.trim(), 90);
                if text.is_empty() { return; }
                let name = &self.tj.groups[room][&me].name;
                self.taj_all(room, 0, json!({"tj":"say","id":me,"room":room,"n":name,"text":text}));
                self.cl[&me].mt = n;
            }
            _ => err(self, "Неизвестная команда карты"),
        }
    }

    fn taj_join(&mut self, me: u32, acc: &str, m: &Value, req: u64) -> Result<(), &'static str> {
        let room = get(m,"room").as_str().filter(|s| room_name(s)).ok_or("Неизвестная карта")?;
        let state = position(get(m,"s")).ok_or("Неверная позиция на карте")?;
        let cap = if room == "tj" { COUNTRY_LIMIT } else { self.max };
        let same = self.cl[&me].tj.as_deref() == Some(room);
        if !same && self.tj.groups.get(room).is_some_and(|g| g.len() >= cap) {
            return Err("На этой карте пока нет мест");
        }
        let a = self.bank.acc.get(acc).ok_or("Нет профиля")?;
        let car = get(m,"c").as_str().unwrap_or(&a.car);
        if self.r.t.price(car).is_none() || !a.cars.iter().any(|k| k == car) {
            return Err("Этой машины нет в вашем гараже");
        }
        let mut peer = Peer {
            car: car.into(),
            paint: get(m,"p").as_i64().filter(|p| (0..8).contains(p))
                .unwrap_or_else(|| a.paint.get(car).copied().unwrap_or(0).clamp(0,7)),
            face: get(m,"a").as_str().filter(|f| re_face().is_match(f))
                .map(|f| self.r.t.fit(f,&a.wear)).unwrap_or_else(|| a.face.clone()),
            name: if a.name.is_empty() { format!("Гость {}",100 + me % 900) } else { a.name.clone() },
            pos: state, row: String::new(),
        };
        peer.update(me,state);

        // Старое место освобождается только после проверки новой комнаты и машины.
        if !same { self.taj_leave(me); }
        let client = &mut self.cl[&me];
        client.tj = Some(room.into());
        client.tok -= 9; // вход и рассылка профиля стоят дороже обычного движения
        let group = self.tj.groups.entry(room.into()).or_default();
        let peers: Vec<_> = group.iter().filter(|(id,_)| **id != me)
            .map(|(&id,p)| p.card(id)).collect();
        let card = peer.card(me);
        group.insert(me,peer);
        self.say_to(me,json!({"tj":"joined","room":room,"id":me,"req":req,"peers":peers}));
        self.taj_all(room,me,json!({"tj":"add","room":room,"peer":card}));
        Ok(())
    }

    // 10 Гц рядом. Дальние метки на карте обновляются раз в две секунды,
    // в разные такты для разных получателей, чтобы не создавать пиков трафика.
    pub fn taj_step(&mut self) {
        self.tj.tick = self.tj.tick.wrapping_add(1);
        for (room, group) in &self.tj.groups {
            if group.len() < 2 { continue; }
            let mut rows = Vec::with_capacity(group.len());
            for (&me, p) in group {
                let far = self.tj.tick.wrapping_add(me) % 20 == 0;
                rows.clear();
                for (&id, q) in group {
                    if me == id { continue; }
                    let d2 = (p.pos[0]-q.pos[0]).powi(2) + (p.pos[1]-q.pos[1]).powi(2);
                    let radius = if p.pos[5] == 2.0 || q.pos[5] == 2.0 { 12_000.0 } else { 2_000.0 };
                    if far || d2 <= radius * radius { rows.push((d2, &q.row)); }
                }
                if rows.is_empty() { continue; }
                if !far && rows.len() > NEAR_LIMIT {
                    rows.select_nth_unstable_by(NEAR_LIMIT, |a,b| a.0.total_cmp(&b.0));
                    rows.truncate(NEAR_LIMIT);
                }
                // room проверено room_name, строки содержат только числа.
                let mut msg = format!(r#"{{"tj":"frame","room":"{room}","rows":["#);
                for (i,(_,row)) in rows.iter().enumerate() {
                    if i != 0 { msg.push(','); }
                    msg.push_str(row);
                }
                msg.push_str("]}");
                self.raw(me, &frame(1,msg.as_bytes()));
            }
        }
    }
}
