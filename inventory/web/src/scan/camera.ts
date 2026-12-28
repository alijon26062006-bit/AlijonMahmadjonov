// Камера телефона: запуск, фокус, зум и фонарик. Чего телефон не умеет, того и не показываем.
export interface CameraInfo { zoom: { min: number; max: number; step: number } | null; torch: boolean; focus: boolean; width: number; height: number; label: string }

export class CameraError extends Error {
  constructor(public code: 'denied' | 'busy' | 'none' | 'unsupported' | 'other', message: string) { super(message) }
}
const TEXT = {
  denied: 'Нет доступа к камере. Разрешите камеру для Telegram в настройках телефона и вернитесь сюда',
  busy: 'Камера занята другим приложением. Закройте его и попробуйте снова',
  none: 'На этом устройстве не нашлась камера', unsupported: 'Telegram на этом устройстве не даёт доступ к камере. Обновите Telegram или откройте приложение на телефоне', other: 'Камера не запустилась. Попробуйте ещё раз',
}

export class Camera {
  stream: MediaStream | null = null
  track: MediaStreamTrack | null = null
  info: CameraInfo = { zoom: null, torch: false, focus: false, width: 0, height: 0, label: '' }
  zoom = 1                       // настоящий зум камеры относительно обычного вида
  private base = 1
  private setting = false
  private lastSet = 0
  private refused = 0
  onEnded: () => void = () => {}

  private run = 0

  /** Возвращает false, если камеру успели выключить, пока она запускалась. */
  async start(video: HTMLVideoElement): Promise<boolean> {
    const run = ++this.run
    let stream: MediaStream
    if (!navigator.mediaDevices?.getUserMedia) throw new CameraError('unsupported', TEXT.unsupported)
    const want: MediaTrackConstraints = { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 30 } }
    try { stream = await navigator.mediaDevices.getUserMedia({ video: want, audio: false }) } catch (e) {
      const n = (e as DOMException).name
      if (n === 'OverconstrainedError') stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false }).catch(() => { throw new CameraError('other', TEXT.other) })
      else { const c = n === 'NotAllowedError' || n === 'SecurityError' ? 'denied' : n === 'NotReadableError' || n === 'AbortError' ? 'busy' : n === 'NotFoundError' ? 'none' : 'other'; throw new CameraError(c, TEXT[c]) }
    }
    if (run !== this.run) { stream.getTracks().forEach(t => t.stop()); return false }
    this.stream = stream
    this.track = stream.getVideoTracks()[0]
    this.track.onended = () => this.onEnded()
    video.srcObject = this.stream; video.muted = true; video.playsInline = true
    await video.play().catch(() => {})
    const cap: any = this.track.getCapabilities?.() ?? {}, cur: any = this.track.getSettings?.() ?? {}
    this.base = cur.zoom ?? 1
    this.zoom = 1
    this.info = {
      zoom: cap.zoom && cap.zoom.max > cap.zoom.min * 1.2 ? { min: cap.zoom.min, max: cap.zoom.max, step: cap.zoom.step || 0.1 } : null,
      torch: !!cap.torch, focus: Array.isArray(cap.focusMode) && cap.focusMode.includes('continuous'), width: cur.width ?? 0, height: cur.height ?? 0, label: this.track.label }
    if (this.info.focus) await this.apply({ focusMode: 'continuous' })
    if (Array.isArray(cap.exposureMode) && cap.exposureMode.includes('continuous')) await this.apply({ exposureMode: 'continuous' })
    return run === this.run
  }

  private async apply(c: Record<string, unknown>): Promise<boolean> {
    try { await this.track?.applyConstraints({ advanced: [c as MediaTrackConstraintSet] }); return true } catch { return false }
  }

  /** Плавно подвести настоящий зум к нужному. Без зума у камеры ничего не делает: увеличение кадра идёт в распознавании. */
  async follow(target: number, now: number) {
    const z = this.info.zoom
    if (!z || this.setting || now - this.lastSet < 220) return
    const t = Math.min(z.max / this.base, 5, Math.max(1, target)), next = t > this.zoom ? Math.min(t, this.zoom * 1.35) : Math.max(t, this.zoom / 1.35)
    if (Math.abs(next / this.zoom - 1) < 0.06 && !(t === 1 && this.zoom > 1)) return
    const have = this.base * this.zoom, step = Math.round(this.base * next / z.step) * z.step
    // у некоторых камер шаг зума целый: тогда двигаемся на один шаг, но не дальше цели
    const v = Math.min(z.max, Math.max(z.min, Math.abs(step - have) < z.step / 2 ? (next > this.zoom ? Math.min(have + z.step, this.base * t) : Math.max(have - z.step, this.base * t)) : step))
    if (Math.abs(v - have) < z.step / 2 && !(t === 1 && this.zoom > 1)) return
    this.setting = true; this.lastSet = now
    if (await this.apply({ zoom: v })) { const got = (this.track?.getSettings?.() as any)?.zoom ?? v; this.zoom = got / this.base; this.refused = 0 } else if (++this.refused > 3) this.info.zoom = null      // одна неудача ещё не значит, что зума нет
    this.setting = false
  }

  /** Если зума нет, а ценники мелкие, просим у камеры больше точек. */
  async sharper(): Promise<boolean> {
    const cap: any = this.track?.getCapabilities?.() ?? {}
    if (!cap.width?.max || cap.width.max <= 1920 || this.info.width > 1920) return false
    try {
      await this.track!.applyConstraints({ width: { ideal: Math.min(3840, cap.width.max) }, height: { ideal: Math.min(2160, cap.height?.max ?? 2160) } })
      this.info.width = this.track!.getSettings().width ?? this.info.width
      return this.info.width > 1920
    } catch { return false }
  }

  async torch(on: boolean) { return this.info.torch && this.apply({ torch: on }) }

  async stop() {
    this.run++
    const s = this.stream
    this.stream = null; this.track = null
    s?.getTracks().forEach(t => { t.onended = null; t.stop() })           // остановка дорожки гасит и фонарик
  }
}
