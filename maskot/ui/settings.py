"""Ayarlar penceresi."""

from __future__ import annotations

import os
from typing import Dict

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QLabel,
    QLineEdit, QPlainTextEdit, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from .. import autostart
from ..config import _is_true, Config, DEFAULT_CONFIG, ENV_OVERRIDES
from ..daily import parse_hhmm, valid_hhmm
from ..hotkey import parse_hotkey
from ..slash import custom_to_lines, parse_custom_lines
from ..tools.registry import ACTION_TOOLS


CONFIRM_LABELS = [
    ("close_application", "Uygulama kapatma"),
    ("open_application", "Uygulama açma"),
    ("open_path", "Dosya / klasör açma"),
    ("take_screenshot", "Ekran görüntüsü alma"),
    ("look_at_screen", "Ekrana bakma (görüntü modele gönderilir)"),
    ("control_volume", "Ses ayarı değiştirme"),
    ("write_clipboard", "Panoya yazma"),
    ("media_control", "Medya kontrolü (müzik/video)"),
    ("control_brightness", "Parlaklık ayarı"),
    ("lock_screen", "Ekranı kilitleme"),
    ("remember_fact", "Hafızaya kaydetme"),
    ("forget_fact", "Hafızadan silme"),
    ("set_reminder", "Hatırlatıcı kurma"),
    ("cancel_reminder", "Hatırlatıcı iptali"),
    ("focus_mode", "Odak modu başlatma / bitirme"),
    ("add_todo", "Yapılacak iş ekleme"),
    ("create_folder", "Klasör oluşturma"),
    ("complete_todo", "Yapılacak işi tamamlama"),
    ("delete_todo", "Yapılacak iş silme"),
]


class SettingsDialog(QDialog):
    """config.json'u elle düzenlemeden ayarları değiştirme penceresi."""

    STYLE = ("QDialog{background:#121a45;}QLabel{color:#d6e8ff;}"
             "QTabWidget::pane{border:1px solid #2a3a8a;border-radius:8px;background:#161f52;top:-1px;}"
             "QTabBar::tab{background:#0f1640;color:#a9bce8;padding:7px 14px;border:1px solid #2a3a8a;"
             "border-bottom:none;border-top-left-radius:8px;border-top-right-radius:8px;margin-right:2px;}"
             "QTabBar::tab:selected{background:#161f52;color:white;}"
             "QLineEdit,QSpinBox,QComboBox{background:#0b1237;color:#eaf2ff;border:1px solid #2f5bd0;"
             "border-radius:6px;padding:4px 6px;selection-background-color:#2f8bff;}"
             "QComboBox QAbstractItemView{background:#0b1237;color:#eaf2ff;selection-background-color:#2f5bd0;}"
             "QCheckBox{color:#d6e8ff;spacing:8px;}"
             "QGroupBox{color:#9fd8ff;border:1px solid #2a3a8a;border-radius:8px;margin-top:12px;padding:12px 8px 6px 8px;}"
             "QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 4px;}"
             "QPushButton{background:#1c2b78;color:#eaf2ff;border:1px solid #2fd0ff;border-radius:14px;padding:6px 18px;}"
             "QPushButton:hover{background:#2a3c9a;}")

    def __init__(self, cfg: Config, parent=None) -> None:
        super().__init__(parent, Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.WindowCloseButtonHint)
        self.cfg = cfg
        self.restart_needed = False
        self._w: Dict[str, object] = {}
        self.setWindowTitle(f"{cfg.get('mascot_name')} — Ayarlar")
        self.setMinimumWidth(840)
        self.setStyleSheet(self.STYLE)

        tabs = QTabWidget()
        tabs.addTab(self._tab_general(), "Genel")
        tabs.addTab(self._tab_behavior(), "Davranış")
        tabs.addTab(self._tab_security(), "Güvenlik")
        tabs.addTab(self._tab_alerts(), "Uyarılar")
        tabs.addTab(self._tab_focus(), "Odak")
        tabs.addTab(self._tab_daily(), "Günlük")
        tabs.addTab(self._tab_voice(), "Ses")
        tabs.addTab(self._tab_commands(), "Komutlar")

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#ffb347;")
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Kaydet")
        buttons.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(tabs)
        root.addWidget(self.status)
        root.addWidget(buttons)

    # ── alan yardımcıları ───────────────────────────────────────────────────
    def _line(self, key: str, placeholder: str = "", password: bool = False) -> QLineEdit:
        w = QLineEdit(str(self.cfg.get(key) or ""))
        w.setPlaceholderText(placeholder)
        if password:
            w.setEchoMode(QLineEdit.Password)
        self._w[key] = w
        return w

    def _spin(self, key: str, lo: int, hi: int, suffix: str = "", special: str = "") -> QSpinBox:
        w = QSpinBox()
        w.setRange(lo, hi)
        if suffix:
            w.setSuffix(suffix)
        if special:
            w.setSpecialValueText(special)
        try:
            w.setValue(int(float(self.cfg.get(key))))
        except (TypeError, ValueError):
            w.setValue(lo)
        self._w[key] = w
        return w

    def _check(self, key: str, label: str) -> QCheckBox:
        w = QCheckBox(label)
        w.setChecked(_is_true(self.cfg.get(key)))
        self._w[key] = w
        return w

    # ── sekmeler ────────────────────────────────────────────────────────────
    def _tab_general(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setLabelAlignment(Qt.AlignRight)

        backend = QComboBox()
        backend.addItem("Ollama (yerel)", "ollama")
        backend.addItem("Gemini", "gemini")
        backend.setCurrentIndex(1 if str(self.cfg.get("backend")).lower() == "gemini" else 0)
        self._w["backend"] = backend

        form.addRow("Yapay zeka:", backend)
        form.addRow("Ollama modeli:", self._line("ollama_model", "llama3.1"))
        form.addRow("Ollama adresi:", self._line("ollama_url", "http://localhost:11434"))
        form.addRow("Ekran modeli (Ollama):", self._line("ollama_vision_model", "gemma3:4b"))
        form.addRow("Gemini modeli:", self._line("gemini_model"))
        form.addRow("Yedek modeller (yoğunlukta sırayla):", self._line("gemini_fallback_models", "virgülle ayır"))
        form.addRow("Gemini API anahtarı:", self._line("gemini_api_key", "AIza…", password=True))
        form.addRow("Maskot adı:", self._line("mascot_name"))
        form.addRow("Maskot boyutu:", self._spin("mascot_size", 80, 400, " px"))
        form.addRow("Arama bölgesi:", self._line("search_region", "tr-tr"))
        form.addRow("Yanıt zaman aşımı:", self._spin("request_timeout", 10, 600, " sn"))

        env_set = [env for key, env in ENV_OVERRIDES.items() if os.environ.get(env)]
        if env_set:
            note = QLabel("⚠ " + ", ".join(env_set) + " ortam değişkeni tanımlı: uygulama yeniden "
                          "başlayınca bu değişkenler config.json'daki değerlerin önüne geçer.")
            note.setWordWrap(True)
            note.setStyleSheet("color:#ffb347;")
            form.addRow(note)
        return page

    def _tab_behavior(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addWidget(self._check("stream_response", "Yanıtı kelime kelime akıt"))
        lay.addWidget(self._check("save_history", "Sohbet geçmişini kapanınca sakla"))
        lay.addWidget(self._check("animate_sprite", "PNG maskotu kodla canlandır (yeniden başlatınca)"))

        live = QGroupBox("Canlı tepkiler")
        lf = QFormLayout(live)
        lf.addRow(self._check("live_reactions", "İmleci izle, şaşır, uyu"))
        lf.addRow("Şu kadar sonra uyusun:", self._spin("sleep_after_min", 0, 240, " dk", special="Hiç uyuma"))
        lay.addWidget(live)

        hk = QGroupBox("Kısayol")
        hf = QFormLayout(hk)
        hf.addRow(self._check("hotkey_enabled", "Genel kısayolla robotu çağır / gizle"))
        hf.addRow("Tuşlar:", self._line("hotkey", "ctrl+space"))
        lay.addWidget(hk)

        ch = QGroupBox("Pano geçmişi")
        cf = QFormLayout(ch)
        cf.addRow(self._check("clipboard_history", "Kopyalananları bellekte tut (diske yazılmaz)"))
        cf.addRow("Tutulacak kayıt sayısı:", self._spin("clipboard_history_size", 5, 100))
        lay.addWidget(ch)

        sysg = QGroupBox("Başlangıç ve günlük")
        sf = QFormLayout(sysg)
        self._autostart_box = QCheckBox("Oturum açılınca otomatik başlat")
        self._autostart_box.setChecked(autostart.is_enabled())
        if not autostart.is_supported():
            self._autostart_box.setEnabled(False)
            self._autostart_box.setToolTip("Bu sistemde desteklenmiyor.")
        sf.addRow(self._autostart_box)
        sf.addRow(self._check("log_to_file", "Günlük dosyası tut (yeniden başlatınca uygulanır)"))
        level = QComboBox()
        level.addItem("Normal", "INFO")
        level.addItem("Ayrıntılı (araç argümanlarını da yazar)", "DEBUG")
        level.setCurrentIndex(1 if str(self.cfg.get("log_level")).upper() == "DEBUG" else 0)
        self._w["log_level"] = level
        sf.addRow("Günlük ayrıntısı:", level)
        lay.addWidget(sysg)
        lay.addStretch(1)
        return page

    def _tab_security(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        box = QGroupBox("Şunlardan önce bana sor")
        bl = QVBoxLayout(box)
        raw = self.cfg.get("confirm_tools")
        if isinstance(raw, str):
            raw = [x.strip() for x in raw.split(",")]
        selected = {str(x) for x in (raw or [])}
        known = {name for name, _ in CONFIRM_LABELS}
        self._confirm_boxes: Dict[str, QCheckBox] = {}
        for name, label in CONFIRM_LABELS + [(n, n) for n in sorted(ACTION_TOOLS) if n not in known]:
            cb = QCheckBox(label)
            cb.setChecked(name in selected)
            bl.addWidget(cb)
            self._confirm_boxes[name] = cb
        lay.addWidget(box)
        lay.addWidget(self._check(
            "confirm_after_untrusted",
            "İnternet, ekran ya da pano içeriği okunduktan sonra her işlem için onay iste (önerilir)"))
        lay.addStretch(1)
        return page

    def _tab_alerts(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.addRow(self._check("proactive_alerts", "RAM ve pil için kendiliğinden uyar"))
        form.addRow("RAM şu orana ulaşınca:", self._spin("alert_ram_percent", 50, 99, " %"))
        form.addRow("Pil şu orana inince:", self._spin("alert_battery_percent", 5, 50, " %"))
        form.addRow("Aynı uyarıyı en erken:", self._spin("alert_cooldown_min", 1, 240, " dk sonra tekrarla"))
        return page

    def _tab_focus(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        form = QFormLayout()
        form.addRow("Odak süresi:", self._spin("focus_default_minutes", 1, 180, " dk"))
        form.addRow("Kısa mola:", self._spin("focus_break_minutes", 1, 60, " dk"))
        form.addRow("Uzun mola:", self._spin("focus_long_break_minutes", 1, 120, " dk"))
        form.addRow("Uzun mola için tur sayısı:", self._spin("focus_rounds_before_long_break", 1, 12))
        lay.addLayout(form)
        lay.addWidget(self._check("focus_auto_break", "Odak bitince mola sayacını kendiliğinden başlat"))
        note = QLabel("Odak süresince RAM/pil uyarıları susar; hatırlatıcılar çalmaya devam eder. "
                      "Başlatmak için /odak yaz ya da maskota sağ tıkla.")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return page

    def _tab_daily(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        eod = QGroupBox("Gün sonu özeti")
        ef = QFormLayout(eod)
        ef.addRow(self._check("todo_eod_enabled", "Gün sonunda yapılacaklar özetini göster"))
        ef.addRow("Saat (SS:DD):", self._line("todo_eod_time", "18:00"))
        lay.addWidget(eod)
        morning = QGroupBox("Sabah özeti")
        mf = QFormLayout(morning)
        mf.addRow(self._check("morning_summary", "Günün ilk açılışında hava, haber ve işlerimi özetle"))
        mf.addRow("Bu saatten sonra (SS:DD):", self._line("morning_after", "06:00"))
        mf.addRow("Şehir (hava durumu için):", self._line("morning_city", "örn. Ankara"))
        mf.addRow("Haber konuları:", self._line("morning_news_topics", "virgülle ayır"))
        lay.addWidget(morning)
        note = QLabel("Sabah özeti internet araması ve yapay zekâ kullanır (Gemini seçiliyse içerik Google'a gider); "
                      "varsayılan olarak kapalıdır. /sabah ve /gunsonu ile istediğin zaman çağırabilirsin.")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return page

    def _combo(self, key: str, items) -> QComboBox:
        box = QComboBox()
        current = str(self.cfg.get(key))
        for label, data in items:
            box.addItem(label, data)
        box.setCurrentIndex(next((i for i, (_, d) in enumerate(items) if str(d) == current), 0))
        self._w[key] = box
        return box

    def _tab_voice(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addWidget(self._check("voice_enabled", "Sesli konuşmayı etkinleştir (mikrofon düğmesi; yeniden başlatınca uygulanır)"))

        stt = QGroupBox("Ses tanıma (seni duyma)")
        f = QFormLayout(stt)
        f.addRow("Motor:", self._combo("voice_stt", [
            ("Çevrimdışı – Whisper (ses bilgisayarından çıkmaz)", "whisper"),
            ("Bulut – Gemini (ses Google'a gönderilir)", "gemini")]))
        f.addRow("Whisper modeli:", self._combo("voice_whisper_model", [
            ("tiny – ~75 MB, hızlı, daha çok hata", "tiny"), ("base – ~145 MB", "base"),
            ("small – ~465 MB, önerilen", "small"), ("medium – ~1,5 GB, yavaş ama doğru", "medium")]))
        f.addRow(self._check("voice_whisper_isolated", "Whisper ayrı süreçte çalışsın (önerilir: yerel kütüphane çökerse maskot kapanmaz)"))
        f.addRow("Dil (tr, en ... ya da auto):", self._line("voice_language", "tr"))
        f.addRow("Konuşma bitiş sessizliği:", self._spin("voice_silence_ms", 500, 4000, " ms"))
        f.addRow("Mikrofon (boş = varsayılan):", self._line("voice_input_device", "numara ya da ad parçası"))
        f.addRow(self._check("voice_autosend", "Tanınan metni doğrudan gönder (kapalıysa kutuya yazar)"))
        lay.addWidget(stt)

        tts = QGroupBox("Seslendirme (cevap verme)")
        g = QFormLayout(tts)
        g.addRow("Ne zaman:", self._combo("voice_reply", [
            ("Kapalı", "off"), ("Sesle sorduğumda", "voice"), ("Her zaman", "always")]))
        g.addRow("Motor:", self._combo("voice_tts", [
            ("Çevrimdışı – sistem sesi", "system"), ("Bulut – Gemini ses (okunan metin Google'a gider)", "gemini")]))
        g.addRow("Sistem sesi hızı:", self._spin("voice_rate", -5, 5))
        g.addRow("Gemini ses adı:", self._line("voice_gemini_voice", "Kore"))
        g.addRow("Gemini ses modeli:", self._line("voice_gemini_tts_model", "gemini-3.1-flash-tts-preview"))
        lay.addWidget(tts)

        wake = QGroupBox("“Hey Han” ile uyanma")
        w = QFormLayout(wake)
        w.addRow(self._check("voice_wake_enabled", "Mikrofon sürekli açık kalsın, uyandırma ifadesini bekle"))
        w.addRow("Uyandırma ifadesi:", self._line("voice_wake_word", "hey han"))
        lay.addWidget(wake)

        note = QLabel("Ses kayıtları diske yazılmaz. “Hey Han” modu sesi yalnızca bu bilgisayarda işler ve yalnızca "
                      "çevrimdışı Whisper ile çalışır; mikrofon sürekli açıkken giriş çubuğunun solundaki ışık mor yanar.")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return page

    def _tab_commands(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        info = QLabel("Kendi slash komutların. Her satır: /ad = istem. İstemde {girdi} komuttan sonra yazdığın "
                      "metnin, {pano} panodaki metnin yerine geçer. # ile başlayan satırlar yok sayılır.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self._cmd_edit = QPlainTextEdit(custom_to_lines(self.cfg.get("custom_commands")))
        self._cmd_edit.setPlaceholderText("/standup = Dünkü notlarımdan günlük özet hazırla\n"
                                          "/mail = Şu konuda kısa bir e-posta yaz: {girdi}\n"
                                          "/kod = Panodaki kodu incele ve hataları söyle: {pano}")
        self._cmd_edit.setMinimumHeight(150)
        self._cmd_edit.setStyleSheet("QPlainTextEdit{background:#0b1237;color:#eaf2ff;border:1px solid #2f5bd0;"
                                     "border-radius:6px;padding:4px 6px;selection-background-color:#2f8bff;}")
        lay.addWidget(self._cmd_edit)
        return page

    # ── kaydet ──────────────────────────────────────────────────────────────
    def _save(self) -> None:
        values: Dict[str, object] = {}
        for key, w in self._w.items():
            if isinstance(w, QComboBox):
                values[key] = w.currentData()
            elif isinstance(w, QCheckBox):
                values[key] = w.isChecked()
            elif isinstance(w, QSpinBox):
                values[key] = w.value()
            elif isinstance(w, QLineEdit):
                values[key] = w.text().strip()

        if not values.get("hotkey"):
            values["hotkey"] = DEFAULT_CONFIG["hotkey"]
        if values.get("hotkey_enabled") and parse_hotkey(values.get("hotkey", "")) is None:
            self.status.setText("Kısayol geçersiz. En az bir değiştirici (ctrl, alt, shift, win) ve bir tuş "
                                "gerekli, örn. ctrl+space ya da ctrl+alt+m.")
            return
        if not values.get("mascot_name"):
            values["mascot_name"] = DEFAULT_CONFIG["mascot_name"]
        values["confirm_tools"] = [n for n, cb in self._confirm_boxes.items() if cb.isChecked()]
        commands, errors = parse_custom_lines(self._cmd_edit.toPlainText())
        if errors:
            self.status.setText("Komutlar sekmesi: " + " · ".join(errors[:3]))
            return
        values["custom_commands"] = commands

        for key, label in (("todo_eod_time", "Gün sonu saati"), ("morning_after", "Sabah özeti saati")):
            if not valid_hhmm(values.get(key)):
                self.status.setText(f"{label} 'SS:DD' biçiminde olmalı (örn. 18:00).")
                return
            t = parse_hhmm(values[key])
            values[key] = f"{t.hour:02d}:{t.minute:02d}"

        if values.get("voice_wake_enabled"):
            if str(values.get("voice_stt")).lower() != "whisper":
                self.status.setText("“Hey Han” yalnızca çevrimdışı ses tanıma (Whisper) ile kullanılabilir.")
                return
            if len(str(values.get("voice_wake_word") or "").strip()) < 3:
                self.status.setText("Uyandırma ifadesi en az 3 karakter olmalı (örn. hey han).")
                return

        want_autostart = self._autostart_box.isChecked()
        if self._autostart_box.isEnabled() and want_autostart != autostart.is_enabled():
            ok, message = autostart.set_enabled(want_autostart)
            if not ok:
                self.status.setText(message)
                return

        for key in ("mascot_size", "animate_sprite", "log_to_file", "log_level", "voice_enabled"):          # çalışırken uygulanamayanlar
            if str(values.get(key)).lower() != str(self.cfg.get(key)).lower():
                self.restart_needed = True
        self.cfg.update(values)
        self.accept()
