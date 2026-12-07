# AI Maskot

Masaüstünde duran, şeffaf, sürüklenebilir yapay zekâ asistanı. Python + PyQt5; LLM olarak Ollama (yerel) veya Gemini API.
Kod artık tek dosya değil, `maskot/` paketine bölünmüştür.

## Kurulum ve çalıştırma

```powershell
cd C:\maskot
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe ai_maskot.py          # ya da: python -m maskot
```

- **Ollama (yerel):** `ollama pull llama3.1` (araç çağırmayı destekleyen bir model). Ekrana bakmak için görüntü modeli: `ollama pull gemma3:4b`.
- **Gemini:** `GEMINI_API_KEY` ortam değişkeni ya da Ayarlar penceresi / `~/.ai_maskot/config.json`.
- Kendi maskotun: `assets/mascot.png` veya `assets/mascot.gif` (şeffaf arka planlı). Yoksa çizilmiş robot kullanılır.
- Ayarlar, hafıza, hatırlatıcılar ve geçmiş `~/.ai_maskot/` klasöründe durur (eski tek dosya sürümüyle aynı yer).

## İlk açılışta: kurulum denetimi

Bir şey çalışmıyorsa önce şunu çalıştırın (arayüz açmaz, birkaç saniye sürer):

```powershell
cd C:\maskot
.\venv\Scripts\python.exe ai_maskot.py --kontrol
```

(`maskot_kontrol.bat` aynı işi çift tıkla yapar; `--cevrimdisi` ağ denemelerini atlar; `--canli` ana ve yedek Gemini modellerine küçük bir deneme isteği atıp hangisinin şu an gerçekten yanıt verdiğini ölçer ve en uygun modeli önerir.) Rapor şunları denetler ve her sorunun yanına çözümünü yazar: Python ve veri klasörü, gerekli paketler (PyQt5 hiç yüklü değilse bile rapor verir), Ollama'nın çalışıp çalışmadığı ve modelin kurulu olup olmadığı **ya da** Gemini anahtarının ve model adının geçerliliği (token harcamayan bir sorgu), ekran yakalama, ses kontrolü, kısayol, otomatik başlatma, mikrofon, Whisper modeli, Windows'ta Türkçe sistem sesi ve günlükteki son uyarılar. Anahtar raporda yalnızca son 4 hanesiyle görünür. Ses için **faster-whisper'ı ayrı bir süreçte içe aktarmayı da dener**: yerel kütüphane çökerse bunu maskotu etkilemeden yakalar ve çıkış koduyla nedenini (eksik Visual C++ çalışma zamanı, AVX2 olmayan işlemci, DLL çakışması...) yazar. Önceki bir ani çökme olduysa `crash.log` içindeki son kaydı da gösterir. Çıktı bir dosyaya yönlendirilirse UTF-8 yazılır. Rapor `~/.ai_maskot/kontrol.txt` dosyasına da kaydedilir.

## Gemini yoğunken ne olur?

Gemini bazen "yoğun" (HTTP 503) döner; bu Google tarafındadır. Robot bunu şöyle yönetir:

- Aynı modeli en çok 3 kez dener (araya 1 ve 2 sn girer) ve balonda **⏳ Gemini yoğun, yeniden deniyorum (2/3)…** yazar.
- Bir modele en çok **60 sn**, tüm denemelere en çok **150 sn** ayırır; donuk kalan bir istek akışta ilk bayt için 45 sn sonra bırakılır.
- Model yanıt vermezse **yedek modellere** geçer (Ayarlar > Genel > "Yedek modeller", varsayılan: `gemini-3.5-flash-lite, gemini-3.1-flash-lite, gemini-3.8-flash`). Geçilen model, aynı sorunun sonraki turlarında da kullanılır; bu anahtarda bulunmayan yedek model atlanır. Ana modelin adı yanlışsa ("404") yedeğe geçilmez, hata gösterilir.
- Hepsi başarısız olursa hangi modellerin denendiğini söyler ve Ollama'ya geçmeyi önerir (maskota sağ tık > Ollama).
- Beklerken istediğin an **■ düğmesine** (gönder düğmesi yanıt beklerken durdur olur) ya da **Esc**'e basarak isteği iptal edebilirsin; geç gelen yanıt yok sayılır.

## Kullanım

| Eylem | Sonuç |
|---|---|
| Sol tık + sürükle | Maskotu taşır |
| Çift tık | Giriş kutusunu gösterir/gizler |
| Sağ tık | Menü (model, ayarlar, geçmiş, çıkış) |
| `Ctrl+Space` | Robotu çağırır/gizler (Ayarlar'dan değişir) |
| `/yardim` | Slash komutları: `/ses 40`, `/ozet`, `/pano`, `/kilitle` ... |
| 🎙️ düğmesi · `/dinle` | Konuşarak sor (aşağıya bak) |
| `/konus <metin>` · `/sessiz` | Metni sesli oku · konuşmayı durdur |
| `/odak 25` | Pomodoro: odak turu başlatır (aşağıya bak) |
| `/yapilacak` | Yapılacaklar listesi (aşağıya bak) |
| `/sabah` · `/gunsonu` | Sabah özetini / gün sonu özetini şimdi göster |
| `/gunluk` | Günlük dosyasını açar ve son uyarı/hataları gösterir |

## Sesli konuşma

Giriş çubuğundaki 🎙️ düğmesine tıkla ve konuş; sustuğunda robot seni yazıya çevirip cevabını (varsayılan olarak sesle sorduğunda) sesli okur.

**Kurulum** (isteğe bağlı; yalnızca sesli konuşma için):

```powershell
.\venv\Scripts\python.exe -m pip install sounddevice faster-whisper
```

(`maskot_ses_kur.bat` aynı işi yapar.) Windows'ta Ayarlar > Gizlilik > Mikrofon altında masaüstü uygulamalarına izin verilmiş olmalı.

| Eylem | Sonuç |
|---|---|
| 🎙️ düğmesi / `/dinle` | Dinlemeye başlar. Konuşmayı bitirince kendiliğinden durur; elle bitirmek için düğmeye tekrar tıkla |
| Düğme ya da `Esc` (dinlerken / anlarken) | İptal eder |
| Düğme ya da `Esc` (konuşurken) · `/sessiz` | Robotu susturur |
| `/konus merhaba` · `/konus` | Metni okur · son cevabı okur |
| “Hey Han, saat kaç?” | Uyandırma modu açıksa (aşağıya bak) |

**Motorlar** (Ayarlar > **Ses**):

| | Çevrimdışı (varsayılan) | Bulut |
|---|---|---|
| Seni duyma | **Whisper** (`faster-whisper`, CPU, `small` modeli ~465 MB; ilk kullanımda indirilir) | **Gemini**: kaydın Google'a gönderilir |
| Cevap okuma | **Sistem sesi**: Windows SAPI (Türkçe ses kuruluysa), macOS `say`, Linux `espeak-ng` | **Gemini ses**: okunan metin Google'a gider |

- **Çökmeye karşı korumalı:** Whisper, maskotun içinde değil **ayrı bir süreçte** çalışır (`whisper_worker`). Yerel kütüphaneleri (ctranslate2, onnxruntime) çökerse yalnızca o süreç gider; maskot çalışmaya devam eder, balonda çıkış kodunu ve nedenini (örn. `0xC0000005: bellek erişim hatası`) gösterir ve bir sonraki kullanımda motoru yeniden başlatır. Ayrıntılar `~/.ai_maskot/whisper_worker.log` dosyasındadır. Ayarlar > Ses'teki "Whisper ayrı süreçte çalışsın" kutusu varsayılan olarak açıktır; model yüklenirken mikrofona tekrar tıklamak (ya da Esc) indirmeyi/yüklemeyi keser.
- Ses kayıtları **diske yazılmaz**; günlüğe yalnızca "Ses tanındı (N karakter)" yazılır, ne söylediğin yazılmaz.
- **“Hey Han” modu** mikrofonu sürekli açık tutar ve **yalnızca çevrimdışı Whisper ile** açılabilir (sürekli dinleme buluta gitmesin diye). Mikrofon sürekli açıkken giriş çubuğunun solundaki ışık **mor** yanar. Robot konuşurken mikrofon kapanır (kendi sesini duyup uyanmasın diye). İfade Ayarlar'dan değişir; Whisper'ın küçük yazım farklarını (hay han, heyhan...) tolere eder.
- Cevap okuma kipi: **Kapalı / Sesle sorduğumda / Her zaman**. Sabah özeti gibi otomatik cevaplar yalnızca "Her zaman" kipinde okunur.
- **Türkçe sistem sesi (Windows):** Robot önce Windows'un **OneCore** seslerini dener (Ayarlar > Zaman ve dil > Dil ve bölge > Türkçe > Dil seçenekleri > **Konuşma** ile eklenen "Microsoft Tolga" gibi sesler; Türkçe sesler çoğunlukla buradadır), olmazsa eski **SAPI** seslerine, o da yoksa varsayılan (İngilizce) sese düşer ve balonda bunu söyler. `maskot_kontrol.bat` hangi seslerin kurulu olduğunu listeler ve OneCore ile sesi çalmadan bir deneme sentezi yapar. Türkçe ses eklemek istemezsen Ayarlar > Ses'ten Gemini sesini seçebilirsin.
- Whisper ilk cümleyi tanırken model yüklendiği için birkaç saniye gecikebilir; sonrakiler daha hızlıdır. Daha hızlı olsun istersen `base`, daha doğru olsun istersen `medium` modelini seç.
- Gemini ses modeli adları sık değişir. "model bulunamadı" benzeri bir hata alırsan Ayarlar > Ses > "Gemini ses modeli" alanına hatanın önerdiği güncel adı yaz.

## Klasör oluşturma

"Masaüstüne Faturalar adında klasör aç" gibi doğal dille ya da komutla:

| Komut | Sonuç |
|---|---|
| `/klasor Faturalar` | Masaüstünde klasör oluşturur |
| `/klasor Faturalar @belgeler` | Belgeler'de oluşturur (`@masaüstü`, `@belgeler`, `@indirilenler`, `@resimler`, `@müzik`, `@videolar`, `@ev`) |
| `/klasor Müşteri/2026/Faturalar` | İç içe klasörleri (en çok 5 düzey) birlikte oluşturur |

- Klasör zaten varsa söyler, hata saymaz. Aynı adda bir dosya varsa hata verir.
- Güvenlik: yalnızca bilinen kullanıcı klasörlerinde ya da kullanıcı klasörünün içindeki yollarda oluşturur; `..`, tam yol (`C:\...`), Windows'un yasaklı adları (`CON`, `AUX`...) ve `< > : " | ? *` karakterleri reddedilir. Web/ekran içeriği okunduktan sonra istenirse önce onay sorar.

## Odak modu / Pomodoro

| Komut | Sonuç |
|---|---|
| `/odak` · `/odak 45` | Odak turu başlatır (varsayılan 25 dk) |
| `/odak durum` | Kalan süre ve tamamlanan tur sayısı |
| `/odak mola` · `/odak mola 10` | Mola sayacı başlatır |
| `/odak bitir` | Oturumu ve tur sayacını sıfırlar |

Doğal dille de çalışır: "25 dakika odaklan", "odağı bitir", "odakta ne kadar kaldı".
Sağ tık menüsünde de "🍅 Odak başlat / bitir" seçeneği vardır.

- Odak turu sürerken RAM/pil uyarıları susar; **hatırlatıcılar çalmaya devam eder**. Mola sırasında uyarılar yeniden açılır.
- Süre bitince robot balonda mola önerir ve (ayardan kapatılmadıkça) mola sayacını kendiliğinden başlatır. 4 turdan sonra uzun mola verilir.
- Fare imlecini maskotun üzerinde tutunca kalan süre ipucu olarak görünür.
- Süreler Ayarlar > **Odak** sekmesinden değişir. Durum `~/.ai_maskot/focus.json` içinde saklanır; uygulamayı kapatıp açsanız da sayaç sürer.

## Yapılacaklar listesi

| Komut | Sonuç |
|---|---|
| `/yapilacak` | Açık işleri listeler (gecikenler başta) |
| `/yapilacak ekle rapor yaz yarın` | İş ekler; sonuna `bugün`, `yarın` ya da `GG.AA.YYYY` yazarsan son tarih olur |
| `/yapilacak bitti 3` | 3 numaralı işi tamamlar (numara yerine metinden bir kelime de olur) |
| `/yapilacak sil 3` · `/yapilacak temizle` | İşi siler · biten işleri siler |
| `/yapilacak bugun` · `tumu` · `biten` | Bugün için olanlar · hepsi · tamamlananlar |

Doğal dille de çalışır: "yapılacaklara sunumu ekle, cuma son gün", "bugün ne işim var", "faturayı bitirdim".
İş eklerken saat verirsen ("yarın 09:30'da hatırlat") bağlı bir hatırlatıcı kurulur; iş bitince ya da silinince hatırlatıcı da iptal edilir.

- Fare maskotun üzerindeyken açık iş sayısı görünür (odak sürerken kalan süre önceliklidir). Sağ tık menüsünde "📝 Yapılacaklar" vardır.
- Veri `~/.ai_maskot/todos.json` içinde durur. En fazla 200 açık iş tutulur.
- Web ya da ekran içeriği okunduktan sonra robot iş eklemek/bitirmek/silmek isterse önce onay sorar (listelemek sorulmaz).

## Günlük özetler

- **Gün sonu özeti** (varsayılan açık, 18:00): O gün tamamlanan ve açık kalan işleri, geciken ve yarın için olanları gösterir. Gösterecek iş kaydı yoksa sessiz kalır; günde bir kez, ayarlı saatten sonraki 5 saat içinde çıkar. Odak turu sürerken ertelenir.
- **Sabah özeti** (varsayılan **kapalı**): Açıksa, günün ilk açılışında (ya da uygulama açıkken ayarlı saate gelince) hava durumunu, haber başlıklarını, bugünkü hatırlatıcıları ve açık işleri özetler. Hava için **şehir** yazman gerekir (boşsa hava atlanır). Özet internet araması ve yapay zekâ kullanır; Gemini seçiliyse içerik Google'a gider.
- Ayarlar > **Günlük** sekmesinden yönetilir. `/sabah` ve `/gunsonu` ile istediğin zaman çağırabilirsin. "Bugün gösterildi" bilgisi `~/.ai_maskot/daily_state.json` içindedir.

## Günlük dosyası ve otomatik başlatma

- **Günlük dosyası:** `~/.ai_maskot/maskot.log` (1 MB'a ulaşınca döner, 3 yedek). Başlangıçta sürüm/Python/Qt bilgisini yazar. `crash.log` Qt'nin ani çökmelerinin izini tutar. Maskot menüsündeki "📄 Günlüğü aç" ya da `/gunluk` dosyayı açar ve son uyarı/hataları balonda gösterir.
- **Gizlilik:** Normal ("INFO") günlük yalnızca araç adlarını ve durumlarını yazar; pano, hafıza, web araması, ekran analizi gibi **içerikleri yazmaz**. "Ayrıntılı (DEBUG)" seçilirse araç argümanları da yazılır; yalnızca hata ayıklarken aç ve dosyayı paylaşmadan önce kontrol et.
- **Hata davranışı:** Yakalanmamış hatalar artık günlüğe yazılır ve uygulama çökmez (PyQt5'in varsayılanı, slot hatasında uygulamayı kapatmaktır).
- **Otomatik başlatma:** Ayarlar > Davranış > "Oturum açılınca otomatik başlat". Windows'ta `HKCU\...\Run` anahtarına konsolsuz (`pythonw.exe`) bir komut yazar, Linux'ta `~/.config/autostart/` içine bir `.desktop` dosyası koyar; macOS desteklenmez. Kapatınca kayıt silinir. Proje klasörünü taşırsan seçeneği kapatıp açman yeterli.

## Kendi slash komutların

Ayarlar > **Komutlar** sekmesine (ya da `config.json` içindeki `custom_commands` alanına) satır satır yazılır:

```
/standup = Dünkü notlarımdan günlük özet hazırla
/mail = Şu konuda kısa bir e-posta yaz: {girdi}
/kod = Panodaki kodu incele ve hataları söyle: {pano}
```

- `{girdi}`: komuttan sonra yazdığın metnin yerine geçer (`/mail zam talebi`). Metin verilmezse robot kullanımı hatırlatır.
- `{pano}`: panodaki metin kullanılır (robot panoyu kendisi okur).
- Yer tutucu yoksa komuttan sonra yazdığın metin "Ek bilgi" olarak eklenir.
- Ad: harf, rakam, `-` ve `_` (en çok 30 karakter). Yerleşik komutlarla (`/ozet`, `/odak` ...) çakışan adlar yok sayılır ve `/yardim` çıktısında uyarı olarak gösterilir.
- Yazdığın komutlar `/yardim` listesine eklenir.

## Paket yapısı

```
ai_maskot.py              başlatıcı (python ai_maskot.py)
maskot/
  constants.py            yollar, platform bayrakları, günlük kaydı, çalışma zamanı paylaşımı
  config.py               varsayılan ayarlar, ortam değişkenleri, Config sınıfı
  focus.py                odak/Pomodoro süre mantığı (Qt'siz, focus.json)
  daily.py                sabah özeti istemi, gün sonu özeti, "bugün gösterildi" durumu
  logs.py                 günlük dosyası, hata kancaları, çökme kaydı
  autostart.py            oturum açılışında otomatik başlatma (Windows/Linux)
  selfcheck.py            kurulum denetimi (`ai_maskot.py --kontrol`)
  voice/                  sesli konuşma: controller.py (durum makinesi), audio.py (mikrofon, sessizlik algılama),
                          stt.py (Whisper/Gemini), whisper_worker.py (Whisper'ın ayrı süreci), exitcodes.py, tts.py (sistem sesi/Gemini), wake.py ("Hey Han"), gemini.py
  util.py                 küçük yardımcılar (JSON, tarih, metin, hata iletisi)
  agent.py                LLM katmanı: Ollama/Gemini, araç döngüsü, onay ve güvenlik mantığı
  workers.py              arka plan iş parçacıkları (LLMWorker, CommandWorker)
  slash.py                slash komutları: ayrıştırma, kendi komutların, yardım metni
  hotkey.py               genel kısayol (Windows: RegisterHotKey, diğer: pynput)
  app.py                  main() ve sistem tepsisi
  tools/
    registry.py           araç adı → fonksiyon, onay/güvenilmezlik kümeleri, run_tool
    schemas.py            LLM'e verilen araç şemaları ve balon etiketleri
    apps.py  system.py  audio.py  files.py  clipboard.py  focus.py
    web.py  memory.py  reminders.py  todos.py  vision.py
  ui/
    window.py             ana pencere (sohbet akışı, hatırlatıcılar, uyarılar)
    sprites.py            maskot çizimi ve animasyonu
    bubble.py  inputbar.py  confirm.py  settings.py
tests/                    birim ve arayüz testleri (başsız çalışır)
```

Bağımlılık yönü tek yönlüdür: `ui` → `workers` → `agent` → `tools` → `util/config/constants`. Döngüsel içe aktarma yoktur.

## Testler

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

Testler gerçek kullanıcı klasörüne dokunmaz (geçici HOME), ağ kullanmaz ve pencereyi başsız (offscreen) çalıştırır.

## Yeni araç eklemek

1. `maskot/tools/` altında bir işlev yaz: `def tool_xyz(...) -> dict` (hata olursa `{"hata": "..."}` döndür).
2. `tools/registry.py` içindeki `TOOL_FUNCS` sözlüğüne ekle.
3. `tools/schemas.py` içindeki `TOOLS` listesine şemasını, `TOOL_LABELS` sözlüğüne balon etiketini ekle.
4. Sistemi değiştiriyor ya da gizli veri taşıyorsa `registry.ACTION_TOOLS`'a, çıktısı güvenilmez veri içeriyorsa `UNTRUSTED_TOOLS`'a ekle; `describe_action` içine onay metnini yaz.
5. `python -m unittest discover -s tests -t . ` çalıştır: `test_structure.py` kayıtların tutarlı olup olmadığını denetler.

## Orijinal tek dosyalı sürümden farklar

Bölme sırasında kod olduğu gibi taşındı (her üst düzey tanım, orijinaliyle AST düzeyinde karşılaştırıldı). Bilinçli değişiklikler yalnızca şunlar:

1. `SCRIPT_DIR` artık proje kökünü gösterir (`assets/` eskisi gibi `ai_maskot.py`'nin yanında aranır).
2. HTTP hata iletisi çıkaran `Agent._err_text` mantığı `util.err_text` içine alındı (`tools.vision` ile `agent` arasındaki döngüyü kırmak için); `Agent._err_text` artık ona yönlendirir.
3. `ui/bubble.py` içindeki iki gecikmeli Qt çağrısı, pencere kapanırken silinmiş nesneye dokunup uygulamayı çökertmesin diye `RuntimeError` korumasına alındı.
4. `Agent._run_tool` artık günlüğe araç argümanlarını/sonuç içeriğini değil yalnızca alan adlarını ve durumu yazar (ayrıntı yalnızca DEBUG'da).
5. `main()` günlük dosyasını kurar ve `sys.excepthook` yükler (yukarıya bak).
