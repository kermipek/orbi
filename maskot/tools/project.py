"""Güvenli proje çalışma alanı: dosya üretimi ve sınırlı doğrulama; kabuk komutu çalıştırmaz."""
from __future__ import annotations
import ast, json, os, re
from pathlib import Path


def _root() -> Path:
    base = Path.home() / 'Documents' / 'OrbiProjects'
    base.mkdir(parents=True, exist_ok=True)
    return base.resolve()


def _safe_project(name: str) -> Path:
    clean = re.sub(r'[^A-Za-z0-9._-]+', '_', str(name or '').strip()).strip('._-')
    if not clean or clean in {'.', '..'}:
        raise ValueError('Geçerli bir proje adı belirt.')
    root = _root()
    path = (root / clean).resolve()
    if path.parent != root:
        raise ValueError('Proje yolu çalışma alanının dışına çıkamaz.')
    return path


def _safe_file(project: Path, relative_path: str) -> Path:
    rel = Path(str(relative_path or '').replace('\\', '/'))
    if rel.is_absolute() or not rel.parts or any(p in ('..', '') for p in rel.parts):
        raise ValueError('Dosya yolu göreli olmalı ve .. içeremez.')
    target = (project / rel).resolve()
    if project not in target.parents:
        raise ValueError('Dosya proje klasörünün dışına yazılamaz.')
    return target


def tool_create_project(name: str, template: str = 'blank') -> dict:
    """Belgeler/OrbiProjects altında boş veya statik web projesi oluşturur."""
    project = _safe_project(name)
    if project.exists():
        return {'hata': 'Bu proje klasörü zaten var; mevcut dosyaların üzerine yazılmadı.', 'path': str(project)}
    project.mkdir(parents=True)
    files = {}
    if template == 'static_web':
        files = {
            'index.html': '<!doctype html>\n<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Yeni Proje</title><link rel="stylesheet" href="style.css"></head><body><main><h1>Yeni Proje</h1><p>Projen hazır. Orbi ile geliştirmeye devam edebilirsin.</p></main><script src="script.js"></script></body></html>\n',
            'style.css': 'body{margin:0;min-height:100vh;display:grid;place-items:center;background:#101827;color:#eef6ff;font:16px system-ui}main{max-width:720px;padding:48px;border:1px solid #29445e;border-radius:20px;background:#172538}\nh1{color:#7dd3fc}\n',
            'script.js': 'console.log("Proje başarıyla yüklendi.");\n',
            'README.md': '# Yeni Proje\n\nStatik HTML, CSS ve JavaScript projesi. `index.html` dosyasını tarayıcıda aç.\n',
        }
    verified = []
    for rel, content in files.items():
        target = _safe_file(project, rel)
        target.write_text(content, encoding='utf-8')
        # Yazma işlemini diskte yeniden okuyarak doğrula.
        if not target.is_file() or target.read_text(encoding='utf-8') != content:
            raise OSError(f'{rel} dosyası diske doğru yazılamadı.')
        verified.append({'path': rel, 'bytes': target.stat().st_size, 'verified': True})
    return {'durum': 'oluşturuldu', 'path': str(project), 'template': template,
            'files': verified, 'dogrulama': 'Tüm şablon dosyaları diskten yeniden okunarak doğrulandı.'}


def tool_write_project_file(project: str, path: str, content: str) -> dict:
    """OrbiProjects içindeki mevcut projeye dosya yazar; var olan dosyanın üzerine yazmaz."""
    folder = _safe_project(project)
    if not folder.is_dir():
        return {'hata': 'Proje klasörü bulunamadı.', 'path': str(folder)}
    target = _safe_file(folder, path)
    if target.exists():
        return {'hata': 'Dosya zaten var; üzerine yazılmadı. Yeni dosya adı kullan.', 'path': str(target)}
    data = str(content)
    if len(data.encode('utf-8')) > 500_000:
        return {'hata': 'Tek dosya en fazla 500 KB olabilir.'}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(data, encoding='utf-8')
    written_bytes = target.stat().st_size
    if not target.is_file() or target.read_text(encoding='utf-8') != data:
        return {'hata': 'Dosya yazıldı gibi göründü ancak diskten okuma doğrulaması başarısız.',
                'path': str(target)}
    return {'durum': 'yazıldı', 'path': str(target), 'bytes': written_bytes,
            'dogrulama': 'Dosya diskten yeniden okunarak doğrulandı.'}


def tool_inspect_project(project: str) -> dict:
    """Proje dosyalarını listeler ve HTML/JSON/Python için temel statik kontroller yapar."""
    folder = _safe_project(project)
    if not folder.is_dir():
        return {'hata': 'Proje klasörü bulunamadı.', 'path': str(folder)}
    files, checks = [], []
    for p in sorted(folder.rglob('*')):
        if not p.is_file():
            continue
        if any(part in {'.git', 'node_modules', '__pycache__'} for part in p.parts):
            continue
        rel = p.relative_to(folder).as_posix()
        files.append({'path': rel, 'bytes': p.stat().st_size})
        try:
            if p.suffix == '.py':
                ast.parse(p.read_text(encoding='utf-8'))
                checks.append({'file': rel, 'status': 'ok', 'check': 'Python sözdizimi'})
            elif p.suffix == '.json':
                json.loads(p.read_text(encoding='utf-8'))
                checks.append({'file': rel, 'status': 'ok', 'check': 'JSON biçimi'})
            elif p.suffix in {'.html', '.css', '.js'}:
                text = p.read_text(encoding='utf-8')
                checks.append({'file': rel, 'status': 'ok' if text.strip() else 'warning', 'check': 'Dosya boş değil'})
        except Exception as exc:
            checks.append({'file': rel, 'status': 'error', 'check': str(exc)[:180]})
    return {'durum': 'incelendi', 'path': str(folder), 'files': files[:200], 'checks': checks[:200], 'file_count': len(files)}
