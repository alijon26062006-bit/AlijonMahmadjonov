import type { Box } from './image'
import type { Currency } from './priceParser'

export type TagState = 'seen' | 'reading' | 'counted' | 'ask' | 'known' | 'skipped' | 'unreadable'
export interface TagView { id: number; box: Box; state: TagState; value: number | null }        // box в долях кадра

export interface TagEvent {
  kind: 'add' | 'ask' | 'known' | 'help' | 'manual'      // help: нужна проверка сервером; manual: цену ввёл человек
  id: number; key: string; value: number | null; confidence: number; currency: Currency | null
  alternatives: number[]; reasons: string[]; text: string; look: string
  crop: { data: Uint8ClampedArray; w: number; h: number } | null
}

export type Hint = 'dark' | 'glare' | 'blur' | 'far' | 'cut' | 'fast' | null
export interface StepResult {
  tags: TagView[]; events: TagEvent[]; hint: Hint
  zoom: number                                  // во сколько раз хотелось бы приблизить: 1 = хватает
  backlog: number                               // ценники, которые ушли из кадра и ещё дочитываются
  idle: boolean                                 // ответ на «дочитай», а не на кадр
  ms: { total: number; detect: number; read: number }
  text?: string                                 // что сейчас происходит, словами
}

export interface Options { currency: Currency; maxPrice: number; rescan: boolean; strict: boolean }

export type ToWorker =
  | { t: 'init'; base: string; threads: number; gpu: boolean; options: Options }
  | { t: 'frame'; bitmap?: ImageBitmap; raw?: { data: Uint8ClampedArray; w: number; h: number }; now: number; zoom: number }
  | { t: 'idle' }
  | { t: 'options'; options: Partial<Options> }
  | { t: 'known'; items: { key: string; value: number; look: string }[] }
  | { t: 'decide'; id: number; key: string; value: number | null; state: 'counted' | 'skipped' | 'known' | 'ask' | 'retry' }
  | { t: 'resolve'; key: string; value: number; confidence: number }
  | { t: 'hold'; id: number }                    // человек открыл ввод цены: сами этот ценник пока не считаем
  | { t: 'release'; id: number }
  | { t: 'manual'; id: number; value: number }
  | { t: 'forget'; key: string }
export type FromWorker =
  | { t: 'ready'; backend: string; info: string }
  | { t: 'progress'; value: number }
  | { t: 'step'; result: StepResult }
  | { t: 'event'; event: TagEvent | null }       // ровно один ответ на каждое decide(retry), resolve и manual
  | { t: 'error'; message: string; idle?: boolean }
