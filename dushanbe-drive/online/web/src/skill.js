// Ступени навыков игрока и то, что они меняют в цене. Опыт хранит сервер, здесь только счёт для показа и езды.
import { skillLv, catLv } from './jobs.js'; import { REPAIR } from './econ.js';
export const LV = (S, k) => skillLv((S.sk || {})[k] || 0), CL = (S, c) => catLv((S.cr || {})[c] || 0), fixCost = (S, d) => Math.ceil(d * REPAIR * (1 - .02 * LV(S, 'rep')));
// машина в руках умелого водителя; числа те же, что в описании навыков (jobs.js)
export const driven = (c, S) => ({ ...c, grip: c.grip * (1 + .004 * LV(S, 'drv')), brk: (c.brk || 1) * (1 + .005 * LV(S, 'emb')), power: c.power * (c.mass > 2500 ? 1 + .01 * LV(S, 'trk') : 1), hold: LV(S, 'dft') / 30, calm: LV(S, 'spd') / 30 });
