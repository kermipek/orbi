"""Ollama destekli, araç kullanmadan görev planı hazırlama ve kullanıcı onayı."""
from __future__ import annotations
import json
import re
import requests
from PyQt5.QtCore import QThread, pyqtSignal, Qt
from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLabel, QPlainTextEdit, QHBoxLayout, QPushButton, QMessageBox

class PlanWorker(QThread):
    ready = pyqtSignal(str, list)
    failed = pyqtSignal(str)
    def __init__(self, cfg, task, parent=None):
        super().__init__(parent); self.cfg=cfg; self.task=task
    def run(self):
        try:
            if str(self.cfg.get('backend')).lower() != 'ollama':
                raise RuntimeError('Görev planlayıcının bu sürümü şu anda Ollama ile çalışıyor. Ayarlardan Ollama seçebilirsin.')
            prompt = ('Kullanıcının isteği için güvenli ve uygulanabilir bir görev planı hazırla. '
                      'Henüz hiçbir aracı çalıştırma ve hiçbir işlem yapma. Sadece JSON döndür: '
                      '{"summary":"...","steps":["...","..."]}. 3-8 kısa adım kullan. '
                      'Dosya silme, üzerine yazma, toplu taşıma veya sistem ayarı değiştirme gerekiyorsa '
                      'bunu açıkça bir adımda belirt ve kullanıcı onayı gerektirdiğini yaz. '
                      'İstek belirsizse önce netleştirme gerektiğini summary içinde belirt.\nİSTEK: '+self.task)
            base=self.cfg.ollama_base().rstrip('/')
            model=str(self.cfg.get('ollama_model'))
            r=requests.post(base+'/api/chat',json={'model':model,'stream':False,'messages':[{'role':'user','content':prompt}], 'options':{'temperature':0.2}},timeout=(10,180))
            r.raise_for_status(); content=r.json().get('message',{}).get('content','')
            match=re.search(r'\{.*\}',content,re.S)
            if not match: raise RuntimeError('Model geçerli bir görev planı döndürmedi. Tekrar deneyebilirsin.')
            data=json.loads(match.group(0)); steps=data.get('steps')
            if not isinstance(steps,list) or not steps: raise RuntimeError('Görev planında adım bulunamadı.')
            steps=[str(x).strip()[:220] for x in steps[:8] if str(x).strip()]
            if not steps: raise RuntimeError('Görev planı boş döndü.')
            self.ready.emit(str(data.get('summary','Görev planı hazır.'))[:500],steps)
        except Exception as e: self.failed.emit(str(e))

class PlanPreviewDialog(QDialog):
    def __init__(self, summary, steps, parent=None):
        super().__init__(parent); self.setWindowTitle('Orbi | Görev Planı'); self.resize(560,500); self.approved=False
        self.setStyleSheet('QDialog{background:#07131f;color:#e6f8ff} QLabel{color:#8deaff;font-weight:600} QPlainTextEdit{background:#091b29;color:#e4f6ff;border:1px solid #1b465b;border-radius:10px;padding:12px} QPushButton{background:#10384b;color:#b9f4ff;border:1px solid #287c96;border-radius:9px;padding:9px 14px}')
        lay=QVBoxLayout(self); lay.addWidget(QLabel('ORBI / TASK PLAN')); lay.addWidget(QLabel(summary))
        self.body=QPlainTextEdit(); self.body.setReadOnly(True); self.body.setPlainText('\n'.join(f'{i}. {s}' for i,s in enumerate(steps,1))); lay.addWidget(self.body,1)
        note=QLabel('Bu plan henüz uygulanmadı. Onay verdiğinde Orbi isteği normal araç ve güvenlik kontrolleriyle yürütecek.'); note.setWordWrap(True); lay.addWidget(note)
        row=QHBoxLayout(); row.addStretch(1); cancel=QPushButton('Vazgeç'); go=QPushButton('Onayla ve çalıştır'); row.addWidget(cancel); row.addWidget(go); lay.addLayout(row)
        cancel.clicked.connect(self.reject); go.clicked.connect(self._approve)
    def _approve(self): self.approved=True; self.accept()
