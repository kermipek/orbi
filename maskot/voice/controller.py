"""Sesli konuşma denetleyicisi: dinle → yazıya çevir → (yanıtı) seslendir. Arayüze Qt sinyalleriyle bağlanır."""
from __future__ import annotations

from typing import Callable, Optional, Tuple

from PyQt5.QtCore import QObject, QThread, QTimer, pyqtSignal

from ..constants import log
from . import stt as stt_module
from .audio import BYTES_PER_SEC, Endpointer, Recorder, parse_device, rms
from .errors import VoiceError
from .tts import Speaker, clean_for_speech
from .wake import match_wake_word

MIN_RECORDING_BYTES = int(0.4 * BYTES_PER_SEC)     # bundan kısa kayıtlar gürültü sayılır
POLL_MS = 80
WAKE_IDLE_TRIM_MS = 4000                           # uyandırma modunda sessizlikte bellek bu sürede bir kırpılır
IDLE, LISTENING, WAKE, TRANSCRIBING, SPEAKING = "idle", "listening", "wake", "transcribing", "speaking"


class _Job(QThread):
    """Bir işlevi arka planda çalıştırır; sonucu (ya da kullanıcıya gösterilecek hatayı) sinyalle bildirir."""
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn: Callable[[], object], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except VoiceError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            log.exception("Ses işlemi beklenmedik şekilde başarısız oldu")
            self.failed.emit(f"Beklenmeyen ses hatası: {exc}")


class VoiceController(QObject):
    state_changed = pyqtSignal(str)        # idle | listening | wake | transcribing | speaking
    level = pyqtSignal(float)              # 0..1 mikrofon seviyesi
    heard = pyqtSignal(str, bool)          # tanınan metin, uyandırma kelimesiyle mi geldi
    notice = pyqtSignal(str)               # kısa bilgi iletisi
    error = pyqtSignal(str)                # kullanıcıya gösterilecek hata

    def __init__(self, cfg, recorder_factory: Optional[Callable[[object], object]] = None,
                 transcribe: Optional[Callable[[bytes, object], str]] = None, speaker: Optional[object] = None,
                 parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._recorder_factory = recorder_factory or (
            lambda c: Recorder(device=parse_device(c.get("voice_input_device"))))
        self._transcribe = transcribe or stt_module.transcribe
        self._speaker = speaker or Speaker(cfg)
        self.state = IDLE
        self.wake_mode = False
        self._recorder = None
        self._endpointer: Optional[Endpointer] = None
        self._job: Optional[_Job] = None
        self._speak_job: Optional[_Job] = None
        self._speak_gen = 0
        self._listen_gen = 0
        self._cancelled = False
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll)

    # ── durum ───────────────────────────────────────────────────────────────
    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.state_changed.emit(state)

    @property
    def is_listening(self) -> bool:
        return self.state in (LISTENING, WAKE)

    # ── dinleme ─────────────────────────────────────────────────────────────
    def start_listening(self, wake: bool = False) -> bool:
        """Mikrofonu açar. wake=True: "Hey Han" bekleyen sürekli mod. Başarısızsa False döner ve `error` yayar."""
        if self.state == WAKE and not wake:
            self._abort_recording()                        # kullanıcı elle konuşmak istiyor
        if self.state != IDLE:
            return False
        try:
            rec = self._recorder_factory(self.cfg)
            rec.start()
        except VoiceError as exc:
            if wake:
                self.wake_mode = False
            self.error.emit(str(exc))
            return False
        self._recorder = rec
        silence = int(float(self.cfg.get("voice_silence_ms") or 1200))
        max_ms = int(float(self.cfg.get("voice_max_seconds") or 30) * 1000)
        self._endpointer = Endpointer(silence_ms=silence, max_ms=max_ms, no_speech_ms=None if wake else 7000)
        self._cancelled = False
        self._set_state(WAKE if wake else LISTENING)
        self._poll_timer.start(POLL_MS)
        return True

    def _poll(self) -> None:
        rec, ep = self._recorder, self._endpointer
        if rec is None or ep is None or not self.is_listening:
            self._poll_timer.stop()
            return
        new = rec.read_new()
        if not new:
            return
        if self.state == LISTENING:
            self.level.emit(min(1.0, rms(new) / 3500.0))
        event = ep.feed(new)
        if event in ("end", "timeout"):
            self._finish(True)
        elif event == "no_speech":
            self._finish(False, "Ses duyulmadı.")
        elif self.state == WAKE and not ep.speech_started and ep.waiting_ms > WAKE_IDLE_TRIM_MS:
            rec.trim_keep(600)                              # sürekli dinlerken belleği sınırlı tut
            ep.reset_wait()

    def finish_now(self) -> None:
        """Kullanıcı konuşmayı elle bitirdi: o ana kadar olanı yazıya çevir."""
        if self.state == LISTENING:
            self._finish(True)

    def _stop_recorder(self) -> bytes:
        self._poll_timer.stop()
        rec, self._recorder, self._endpointer = self._recorder, None, None
        try:
            return rec.stop() if rec is not None else b""
        except Exception:  # noqa: BLE001
            return b""

    def _abort_recording(self) -> None:
        self._stop_recorder()
        self._set_state(IDLE)

    def _finish(self, transcribe: bool, notice: str = "") -> None:
        was_wake = self.state == WAKE
        pcm = self._stop_recorder()
        if not transcribe or len(pcm) < MIN_RECORDING_BYTES:
            self._set_state(IDLE)
            if notice and not was_wake:
                self.notice.emit(notice)
            self._resume_wake()
            return
        self._set_state(TRANSCRIBING)
        if not stt_module.model_loaded(self.cfg) and str(self.cfg.get("voice_stt")).lower() != "gemini" \
                and self._transcribe is stt_module.transcribe:
            self.notice.emit("🎙️ Ses tanıma modeli hazırlanıyor (ilk kullanımda indirilir, biraz sürebilir)…")
        self._listen_gen += 1
        gen = self._listen_gen
        job = _Job(lambda: self._transcribe(pcm, self.cfg), self)
        job.done.connect(lambda text, g=gen, w=was_wake: self._on_transcribed(g, w, text))
        job.failed.connect(lambda msg, g=gen: self._on_stt_failed(g, msg))
        self._job = job
        job.start()

    def _on_transcribed(self, gen: int, was_wake: bool, text: object) -> None:
        if gen != self._listen_gen or self._cancelled:
            return
        self._job = None
        text = str(text or "").strip()
        log.info("Ses tanındı (%d karakter%s)", len(text), ", uyandırma modu" if was_wake else "")
        if not text:
            self._set_state(IDLE)
            if not was_wake:
                self.notice.emit("Seni anlayamadım, tekrar dener misin?")
            self._resume_wake()
            return
        if was_wake:
            rest = match_wake_word(text, str(self.cfg.get("voice_wake_word") or "hey han"))
            if rest is None:
                self._set_state(IDLE)
                self._resume_wake()
                return
            if rest:
                self.heard.emit(rest, True)
                self._set_state(IDLE)
                self._resume_wake()
            else:
                self._set_state(IDLE)
                self.notice.emit("🎙️ Dinliyorum…")
                self.start_listening()                      # uyandırdı, şimdi asıl komutu bekle
            return
        self.heard.emit(text, False)                        # önce sinyal: pencere meşgul olunca durum değişimi bastırılır
        self._set_state(IDLE)
        self._resume_wake()

    def _on_stt_failed(self, gen: int, message: str) -> None:
        if gen != self._listen_gen or self._cancelled:
            return
        self._job = None
        self._set_state(IDLE)
        self.error.emit(message)
        if self.wake_mode and "faster-whisper" in message:
            self.wake_mode = False                          # kütüphane yoksa döngüye girme

    def cancel(self) -> None:
        """Dinlemeyi ya da tanımayı iptal eder; konuşuyorsa susturur."""
        if self.state in (LISTENING, WAKE):
            self._abort_recording()
        elif self.state == TRANSCRIBING:
            self._cancelled = True
            self._listen_gen += 1
            stt_module.abort_loading()                      # model hâlâ iniyor/yükleniyorsa kes
            self._set_state(IDLE)
        elif self.state == SPEAKING:
            self.stop_speaking()

    # ── "Hey Han" ───────────────────────────────────────────────────────────
    def set_wake_mode(self, enabled: bool) -> Tuple[bool, str]:
        if not enabled:
            self.wake_mode = False
            if self.state == WAKE:
                self._abort_recording()
            return True, "Uyandırma kelimesi kapatıldı."
        if str(self.cfg.get("voice_stt") or "whisper").strip().lower() != "whisper":
            return False, ("'Hey Han' yalnızca çevrimdışı ses tanımayla (Whisper) kullanılabilir: sürekli dinleme "
                           "sesin buluta gitmesine yol açmamalı.")
        self.wake_mode = True
        if self.state == IDLE and not self.start_listening(wake=True):
            return False, "Mikrofon açılamadı."
        return True, "Uyandırma kelimesi açıldı."

    def _resume_wake(self) -> None:
        if self.wake_mode and self.state == IDLE:
            QTimer.singleShot(250, self._restart_wake)

    def _restart_wake(self) -> None:
        if self.wake_mode and self.state == IDLE:
            self.start_listening(wake=True)

    # ── seslendirme ─────────────────────────────────────────────────────────
    def speak(self, text: str, force: bool = False) -> bool:
        """Metni seslendirir. Kullanıcı konuşurken ya da yazıya çevrilirken konuşmaz. Başladıysa True."""
        spoken = clean_for_speech(text)
        if not spoken:
            return False
        if self.state == WAKE:
            self._abort_recording()                         # kendi sesimizi uyandırma sanmayalım
        elif self.state in (LISTENING, TRANSCRIBING):
            return False
        self.stop_speaking()
        self._speak_gen += 1
        gen = self._speak_gen
        job = _Job(lambda: (self._speaker.speak(spoken), None)[1], self)
        job.done.connect(lambda _r, g=gen: self._on_spoken(g))
        job.failed.connect(lambda msg, g=gen: self._on_speak_failed(g, msg))
        self._speak_job = job
        self._set_state(SPEAKING)
        job.start()
        return True

    def _after_speech(self, gen: int) -> bool:
        if gen != self._speak_gen:
            return False
        self._speak_job = None
        if self.state == SPEAKING:
            self._set_state(IDLE)
        note = getattr(self._speaker, "pop_note", lambda: "")()
        if note:
            self.notice.emit(note)
        self._resume_wake()
        return True

    def _on_spoken(self, gen: int) -> None:
        self._after_speech(gen)

    def _on_speak_failed(self, gen: int, message: str) -> None:
        if self._after_speech(gen):
            self.error.emit(message)

    def stop_speaking(self) -> None:
        if self.state == SPEAKING or self._speak_job is not None:
            self._speak_gen += 1                            # eski işin geç gelen sinyallerini yok say
            try:
                self._speaker.stop()
            except Exception:  # noqa: BLE001
                log.exception("Konuşma durdurulamadı")
            self._speak_job = None
            if self.state == SPEAKING:
                self._set_state(IDLE)
                self._resume_wake()

    def shutdown(self) -> None:
        self.wake_mode = False
        self._cancelled = True
        self._listen_gen += 1
        self._abort_recording()
        self.stop_speaking()
        if self._transcribe is stt_module.transcribe:       # bloke olmuş tanıma işini serbest bırakmak için işçiyi kapat
            stt_module.shutdown()
        for job in (self._job, self._speak_job):
            if job is not None and job.isRunning():
                job.wait(1500)
