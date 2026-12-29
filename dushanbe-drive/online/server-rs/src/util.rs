// Мелочи: время, числа и строки так, как их понимает игра (JavaScript), отпечатки, случайные числа.
use base64::{engine::general_purpose::STANDARD, Engine}; use regex::Regex; use serde::{Deserialize, Deserializer, Serialize, Serializer}; use serde_json::Value; use sha2::Digest; use std::sync::OnceLock;
pub struct No { pub msg: String, pub code: u16 }
pub type R<T> = Result<T, No>;
pub fn no<T>(m: impl Into<String>) -> R<T> { err(m, 400) }
pub fn err<T>(m: impl Into<String>, code: u16) -> R<T> { Err(No { msg: m.into(), code }) }

pub fn now() -> i64 { std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis() as i64).unwrap_or(0) }
fn civil(days: i64) -> (i64, i64, i64) { let z = days + 719468; let era = z.div_euclid(146097); let doe = z.rem_euclid(146097); let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365; let doy = doe - (365 * yoe + yoe / 4 - yoe / 100); let mp = (5 * doy + 2) / 153; let m = if mp < 10 { mp + 3 } else { mp - 9 }; (yoe + era * 400 + (m <= 2) as i64, m, doy - (153 * mp + 2) / 5 + 1) }
pub fn iso(ms: i64) -> String { let (y, m, d) = civil(ms.div_euclid(86_400_000)); let t = ms.rem_euclid(86_400_000); format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}.{:03}Z", t / 3_600_000, t / 60_000 % 60, t / 1000 % 60, t % 1000) }
pub fn day() -> String { iso(now() + 18_000_000)[..10].to_string() } // сутки по Душанбе

pub fn dist(a: f64, b: f64, x: f64, z: f64) -> f64 { (a - x).hypot(b - z) }
pub fn round(v: f64) -> f64 { (v + 0.5).floor() } // как Math.round
pub fn num(v: f64) -> Value { if v.fract() == 0.0 && v.abs() < 9e15 { Value::from(v as i64) } else { Value::from(v) } }

// ---- значения из сообщений игры
static NULL: Value = Value::Null;
pub fn get<'a>(m: &'a Value, k: &str) -> &'a Value { m.get(k).unwrap_or(&NULL) }
pub fn fin(v: &Value) -> Option<f64> { v.as_f64().filter(|n| n.is_finite()) }
pub fn yes(v: &Value) -> bool { match v { Value::Null => false, Value::Bool(b) => *b, Value::Number(n) => n.as_f64().map_or(false, |x| x != 0.0), Value::String(s) => !s.is_empty(), _ => true } }
pub fn parse(s: &str) -> f64 { let s = s.trim(); if s.is_empty() { 0.0 } else { s.parse().unwrap_or(f64::NAN) } }
pub fn tonum(v: &Value) -> f64 { match v { Value::Null => 0.0, Value::Bool(b) => *b as i32 as f64, Value::Number(n) => n.as_f64().unwrap_or(f64::NAN), Value::String(s) => parse(s), _ => f64::NAN } }
pub fn int(v: &Value) -> i64 { let n = tonum(v); if !n.is_finite() { return 0; } (n.trunc() % 4294967296.0) as i64 as i32 as i64 } // m.x | 0
pub fn jstr(v: &Value) -> String { match v { Value::String(s) => s.clone(), Value::Number(n) => n.as_f64().map_or(String::new(), |x| num(x).to_string()), Value::Bool(b) => b.to_string(), _ => String::new() } }
pub fn cut(s: &str, n: usize) -> String { let mut k = 0; s.chars().take_while(|c| { k += c.len_utf16(); k <= n }).collect() }

macro_rules! re { ($n:ident, $s:expr) => { pub fn $n() -> &'static Regex { static R: OnceLock<Regex> = OnceLock::new(); R.get_or_init(|| Regex::new($s).unwrap()) } }; }
re!(re_dev, r"[^\p{L}\p{N} .,()-]"); re!(re_rq, r"^\w{6,24}$"); re!(re_gid, r"^[A-Za-z0-9_-]{10,100}\.apps\.googleusercontent\.com$"); re!(re_name, r"[^\p{L}\p{N} ._-]"); re!(re_face, r"^[mf][1-4](\.[0-9]){0,11}$"); re!(re_auth, r"^[A-Za-z0-9_-]{32,64}$"); re!(re_login, r"^[a-z0-9_.-]{3,20}$"); re!(re_order, r"^[A-Za-z0-9_.:-]{3,64}$"); re!(re_url, r#"^https://[^\s"'<>\\]{4,200}$"#); re!(re_ref, r"^[\p{L}\p{N}._/-]{4,64}$"); re!(re_card, r"^[0-9]{9,19}$");
pub fn clean(v: &Value, n: usize) -> String { cut(re_name().replace_all(&jstr(v), "").trim(), n) }
pub fn name(v: &Value) -> String { clean(v, 16) }

pub fn b64(b: &[u8]) -> String { STANDARD.encode(b) }
pub fn unb64(s: &str) -> Vec<u8> { STANDARD.decode(s).unwrap_or_default() }
pub fn sha256(s: &[u8]) -> [u8; 32] { sha2::Sha256::digest(s).into() }
pub fn keyof(s: &str) -> String { b64(&sha256(s.as_bytes()))[..32].to_string() }
pub fn bytes(n: usize) -> Vec<u8> { let mut b = vec![0; n]; getrandom::getrandom(&mut b).expect("нет случайных чисел"); b }
pub fn hex(b: &[u8]) -> String { b.iter().map(|x| format!("{x:02x}")).collect() }
pub fn below(n: u32) -> u32 { u32::from_be_bytes(bytes(4).try_into().unwrap()) % n }

// ---- числа в файлах счетов: целые пишутся без «.0», как это делал прежний сервер
#[derive(Clone, Copy, Default, PartialEq, PartialOrd, Debug)] pub struct F(pub f64);
impl Serialize for F { fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> { num(self.0).serialize(s) } }
impl<'de> Deserialize<'de> for F { fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> { Ok(F(Option::<f64>::deserialize(d)?.unwrap_or(0.0))) } }
pub fn li<'de, D: Deserializer<'de>>(d: D) -> Result<i64, D::Error> { Ok(round(tonum(&Value::deserialize(d)?)) as i64) }
// поле, которое либо 0, либо объект
pub mod zero { use super::*; use serde::de::DeserializeOwned;
  pub fn serialize<T: Serialize, S: Serializer>(v: &Option<T>, s: S) -> Result<S::Ok, S::Error> { match v { Some(x) => x.serialize(s), None => s.serialize_i64(0) } }
  pub fn deserialize<'de, T: DeserializeOwned, D: Deserializer<'de>>(d: D) -> Result<Option<T>, D::Error> { let v = Value::deserialize(d)?; if v.is_object() { serde_json::from_value(v).map(Some).map_err(serde::de::Error::custom) } else { Ok(None) } } }
