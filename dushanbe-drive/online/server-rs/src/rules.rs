// Цены, штрафы и заработок. Числа приходят из web/src/econ.js через rules.json (tools/rules.mjs), формулы сверяются с образцами: check().
use crate::flow::Roads; use crate::util::*; use serde::Deserialize; use serde_json::Value; use std::collections::HashMap;
#[derive(Deserialize)] pub struct Step { pub go: Option<String>, pub race: Option<String> }
#[derive(Deserialize)] pub struct Ep { pub pay: i64, pub steps: Vec<Step> }
#[derive(Deserialize)] pub struct Table { src: HashMap<String, String>, pub price: Vec<(String, i64)>, pub shop: Vec<(String, String, f64)>, pub fine: HashMap<String, (String, i64, i64)>, pub start: i64, pub cap: i64, pub lim: i64, pub clean: f64, pub tank: f64, pub can: i64, pub repair: f64, pub tip: f64, pub hot: f64, pub ride_xp: i64, pub races: i64, pub exam: (i64, i64), pub yard: (i64, i64), pub yard2: (i64, i64), pub lesson: (i64, i64), pub yards: i64, pub top: i64, pub parts: Vec<String>, pub size: HashMap<String, [f64; 2]>, pub dim: Vec<[f64; 2]>, pub mix: Vec<usize>, pub limit: Vec<f64>, pub ep: Vec<Ep>, pub plate: Plates, probe: Value }
// номера машин: класс красоты для каждого сочетания цифр посчитан в econ.js, цена у каждого класса своя
#[derive(Deserialize)] pub struct Plates { pub letters: String, pub region: String, pub price: Vec<(String, f64, i64)>, level: String }
impl Plates {
  pub fn ok(&self, t: &str) -> bool { let b = t.as_bytes(); b.len() == 7 && b[..4].iter().all(|c| c.is_ascii_digit()) && &b[..4] != b"0000" && self.letters.as_bytes().contains(&b[4]) && t.is_ascii() && t[5..] == self.region }
  pub fn level(&self, t: &str) -> usize { t.get(..4).and_then(|d| d.parse::<usize>().ok()).and_then(|n| self.level.as_bytes().get(n)).map_or(0, |c| (c - b'0') as usize) }
  pub fn some(&self, l: usize) -> String { loop { let t = format!("{:04}{}{}", 1 + below(9999), self.letters.as_bytes()[below(self.letters.len() as u32) as usize] as char, self.region); if self.level(&t) == l { return t; } } } }
pub struct Track { pub start: [f64; 2], pub len: f64 }
#[derive(Deserialize, Clone)] pub struct Place(pub String, pub i64, pub f64, pub f64);
pub struct Rules { pub t: Table, pub places: Vec<Place>, pub tracks: HashMap<String, Track>, pub roads: Roads }
pub fn table() -> Table { serde_json::from_str(include_str!("../rules.json")).expect("rules.json") }
pub fn ride(m: f64) -> i64 { round(30.0 + m / 1000.0 * 28.0) as i64 }
pub fn call(m: f64) -> i64 { round(8.0 + m / 1000.0 * 6.0) as i64 }
pub fn hot(m: f64) -> i64 { round(75.0 + m / 6.5) as i64 }
pub fn prize(m: f64, pos: i64, alone: bool) -> i64 { if alone { return 40; } round((60.0 + m / 1000.0 * 45.0) * [1.0, 0.7, 0.5, 0.35, 0.25, 0.2][(pos.clamp(1, 6) - 1) as usize] / 5.0) as i64 * 5 }
pub fn race_xp(pos: i64) -> i64 { (26 - pos * 4).max(6) }
pub fn due(c: i64, t: i64, r: bool, n: i64) -> i64 { if r { return c; } (c as f64 * if n - t < 86_400_000 { 0.5 } else if n - t < 172_800_000 { 0.7 } else { 1.0 }).ceil() as i64 }
impl Table {
  pub fn price(&self, i: &str) -> Option<i64> { self.price.iter().find(|p| p.0 == i).map(|p| p.1) }
  pub fn shop(&self, i: &str) -> Option<&(String, String, f64)> { self.shop.iter().find(|p| p.0 == i) }
  pub fn tune(&self, i: &str, k: usize, l: usize) -> i64 { round((500.0 + self.price(i).unwrap_or(0) as f64 * 0.5) * [[0.25, 0.45, 0.8], [0.15, 0.3, 0.5], [0.15, 0.3, 0.5]][k][l] / 5.0) as i64 * 5 }
  // игра рядом с сервером та же, из которой взяты правила? Иначе цены на экране и в счёте разойдутся
  pub fn fresh(&self, web: &std::path::Path) -> Result<(), String> { use sha1::Digest; for (n, h) in &self.src { let b = std::fs::read(web.join(format!("src/{n}.js"))).map_err(|e| format!("src/{n}.js: {e}"))?; if hex(&sha1::Sha1::digest(&b)) != *h { return Err(format!("src/{n}.js изменился после сборки сервера: node tools/rules.mjs && sh server-rs/build.sh")); } } Ok(()) }
  // формулы дают то же, что econ.js в игре?
  pub fn check(&self) -> Result<usize, String> { let mut n = 0; let mut t = |w: &str, f: &dyn Fn(&Value) -> i64| -> Result<(), String> { for p in self.probe[w].as_array().ok_or(w)? { let want = p.as_array().and_then(|a| a.last()).and_then(|v| v.as_i64()).ok_or(w)?; let got = f(p); if got != want { return Err(format!("{w}{p}: вышло {got}")); } n += 1; } Ok(()) }; let g = |p: &Value, i: usize| p[i].as_f64().unwrap_or(0.0);
    t("ride", &|p| ride(g(p, 0)))?; t("call", &|p| call(g(p, 0)))?; t("hot", &|p| hot(g(p, 0)))?; t("prize", &|p| prize(g(p, 0), g(p, 1) as i64, g(p, 2) > 0.0))?; t("xp", &|p| race_xp(g(p, 0) as i64))?; t("tune", &|p| self.tune(p[0].as_str().unwrap_or(""), g(p, 1) as usize, g(p, 2) as usize))?; t("due", &|p| due(g(p, 0) as i64, 0, g(p, 2) > 0.0, g(p, 1) as i64))?; Ok(n) }
}
fn wrap(a: f64) -> f64 { a.sin().atan2(a.cos()) }
// старт гонки ставится на самую длинную прямую
pub fn track(p: &[f64]) -> Track { let n = (p.len() / 3) as i64; let at = |i: i64| { let i = i.rem_euclid(n) as usize; (p[i * 3], p[i * 3 + 1], p[i * 3 + 2]) }; let h = |i: i64| { let (a, b) = (at(i), at(i + 1)); (b.0 - a.0).atan2(b.1 - a.1) }; let d = |i: i64| { let (a, b) = (at(i), at(i + 1)); (b.0 - a.0).hypot(b.1 - a.1) }; let mut best = (-1.0, 0); let mut i = 0;
  while i < n { let q = h(i); let (mut a, mut z) = (0.0, 0.0); let mut k = i; while a < 260.0 && wrap(h(k) - q).abs() < 0.12 { a += d(k); k += 1; } k = i - 1; while z < 85.0 && wrap(h(k) - q).abs() < 0.12 { z += d(k); k -= 1; } let s = f64::min(a, 260.0) / 3.0 + f64::min(z, 85.0) + at(i).2; if s > best.0 + 0.5 { best = (s, i); } i += 2; }
  let s = at(best.1); Track { start: [s.0, s.1], len: (0..n).map(d).sum() } }
impl Rules { pub fn road(&self, x: f64, z: f64) -> Option<[f64; 2]> { let r = &self.roads; let (e, s) = r.near(x, z, 260.0, 3).or_else(|| r.near(x, z, 900.0, 4))?; let q = &r.d[e]; let s = if s < 3.0 { 3.0 } else if s > q.len - 3.0 { q.len - 3.0 } else { s }; let p = r.at(e, s, *q.off.last()?); Some([p[0], p[1]]) } }
