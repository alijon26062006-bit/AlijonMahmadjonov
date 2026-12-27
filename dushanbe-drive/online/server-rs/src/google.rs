// Проверка входа через Google. Игра отправляет игрока на страницу Google и получает оттуда подписанный токен; сервер сам проверяет подпись,
// издателя, получателя, срок и одноразовый код. Пароль Google сюда не попадает. Аккаунт узнаём по sub, а не по почте: почту человек может сменить.
use crate::util::*; use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine}; use parking_lot::Mutex; use ring::signature::{RsaPublicKeyComponents, RSA_PKCS1_2048_8192_SHA256}; use serde_json::Value;
const URL: &str = "https://www.googleapis.com/oauth2/v3/certs";
struct Box { keys: Vec<Value>, at: i64 }
static KEYS: Mutex<Box> = Mutex::new(Box { keys: vec![], at: 0 });
#[derive(Clone)] pub struct Who { pub s: String, pub m: String }
fn load() -> Result<Vec<Value>, String> { let s = match std::env::var("GOOGLE_CERTS") { Ok(f) if !f.is_empty() => std::fs::read_to_string(&f).map_err(|e| format!("{f}: {e}"))?, // свои ключи из файла, только для проверок
    _ => crate::weather::agent().get(URL).call().map_err(|e| e.to_string())?.into_string().map_err(|e| e.to_string())? };
  let v: Value = serde_json::from_str(&s).map_err(|e| e.to_string())?; Ok(get(&v, "keys").as_array().cloned().unwrap_or_default()) }
fn key(kid: &str) -> Result<Option<Value>, String> { let mut b = KEYS.lock(); let old = now() - b.at; if old > 21_600_000 || !b.keys.iter().any(|k| get(k, "kid") == kid) && old > 60_000 { b.keys = load()?; b.at = now(); } // незнакомый ключ — повод спросить заново, но не чаще раза в минуту
  let is = |k: &Value, n: &str, v: &str| k.get(n).map_or(true, |x| x == v); Ok(b.keys.iter().find(|k| get(k, "kid") == kid && get(k, "kty") == "RSA" && is(k, "alg", "RS256") && is(k, "use", "sig")).cloned()) }
fn mask(m: &str) -> String { let Some((a, b)) = m.split_once('@') else { return String::new() }; let c: Vec<char> = a.chars().collect(); if c.is_empty() { return String::new(); } format!("{}•••{}@{}", c[0], if c.len() > 2 { c[c.len() - 1].to_string() } else { String::new() }, cut(b, 40)) }
fn check(tok: &str, aud: &str, nonce: &str) -> Result<Option<Who>, String> {
  let q: Vec<&str> = tok.split('.').collect(); if q.len() != 3 || tok.len() > 3500 { return Ok(None); } let b = |s: &str| URL_SAFE_NO_PAD.decode(s).ok(); let j = |s: &str| b(s).and_then(|b| serde_json::from_slice::<Value>(&b).ok()).filter(|v| v.is_object()); let (Some(h), Some(p), Some(sign)) = (j(q[0]), j(q[1]), b(q[2])) else { return Ok(None) };
  let (Some(kid), true) = (get(&h, "kid").as_str(), get(&h, "alg") == "RS256") else { return Ok(None) }; let Some(k) = key(kid)? else { return Ok(None) }; let (Some(n), Some(e)) = (get(&k, "n").as_str().and_then(b), get(&k, "e").as_str().and_then(b)) else { return Ok(None) };
  if (RsaPublicKeyComponents { n: &n, e: &e }).verify(&RSA_PKCS1_2048_8192_SHA256, format!("{}.{}", q[0], q[1]).as_bytes(), &sign).is_err() { return Ok(None); }
  let t = now() as f64 / 1000.0; let iss = get(&p, "iss"); if iss != "https://accounts.google.com" && iss != "accounts.google.com" || aud.is_empty() || get(&p, "aud") != aud || p.get("azp").map_or(false, |v| v != aud) { return Ok(None); }
  if fin(get(&p, "exp")).map_or(true, |v| v <= t) || fin(get(&p, "iat")).map_or(true, |v| v > t + 300.0) || get(&p, "nonce") != nonce { return Ok(None); } let Some(s) = get(&p, "sub").as_str().filter(|s| (1..=255).contains(&s.len()) && s.bytes().all(|b| (0x21..=0x7e).contains(&b))) else { return Ok(None) };
  Ok(Some(Who { s: s.into(), m: mask(get(&p, "email").as_str().unwrap_or("")) })) }
// None — токену верить нельзя, ошибка — не удалось получить ключи Google
pub fn verify(tok: &str, aud: &str, nonce: &str) -> R<Who> { match check(tok, aud, nonce) { Ok(Some(w)) => Ok(w), Ok(None) => no("Google не подтвердил вход. Попробуйте ещё раз"), Err(e) => { warn!("google: ключи не получены, {e}"); err("Google сейчас не отвечает. Попробуйте чуть позже", 503) } } }
