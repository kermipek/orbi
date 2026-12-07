"""LLM'e verilen araç şemaları (TOOLS) ve balonda gösterilen etiketler (TOOL_LABELS)."""

from __future__ import annotations

from typing import List


TOOLS: List[dict] = [
    {
        "name": "open_application",
        "description": ("Bilgisayarda bir uygulamayı başlatır: hesap makinesi, not defteri, tarayıcı, "
                        "paint, dosya gezgini, terminal, görev yöneticisi, ayarlar, chrome, firefox, "
                        "edge, vscode vb."),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string",
                         "description": "Açılacak uygulamanın adı, örn: 'hesap makinesi', 'not defteri', 'tarayıcı'"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "close_application",
        "description": ("Çalışan bir uygulamayı kapatır: hesap makinesi, not defteri, paint, chrome, "
                        "firefox, edge, vscode, görev yöneticisi, ayarlar veya süreç adı bilinen diğer "
                        "uygulamalar (örn. spotify)."),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string",
                         "description": "Kapatılacak uygulamanın adı, örn: 'hesap makinesi', 'not defteri', 'chrome'"},
                "force": {"type": "boolean",
                          "description": "Yalnızca kullanıcı 'zorla kapat' derse true; kaydedilmemiş veri kaybolabilir."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "get_system_status",
        "description": "CPU kullanımı, RAM kullanımı, disk doluluğu ve pil yüzdesini döndürür.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "take_screenshot",
        "description": "Tüm ekranın görüntüsünü alır ve Resimler klasörüne PNG olarak kaydeder.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "control_volume",
        "description": ("Sistem ses seviyesini okur veya değiştirir: seviye ayarlama, artırma/azaltma, "
                        "sessize alma, sessizden çıkarma."),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string",
                           "enum": ["get", "set", "up", "down", "mute", "unmute", "toggle_mute"],
                           "description": "Yapılacak işlem"},
                "level": {"type": "integer",
                          "description": "set için hedef seviye (0-100); up/down için adım miktarı (varsayılan 10)"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "open_path",
        "description": ("Bir dosyayı veya klasörü varsayılan uygulamayla açar. 'masaüstü', 'belgeler', "
                        "'indirilenler', 'resimler', 'müzik', 'videolar' gibi yaygın klasör adlarını veya "
                        "tam dosya yolunu kabul eder."),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string",
                         "description": "Klasör adı (örn. 'indirilenler') ya da dosya/klasör yolu"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "web_search",
        "description": ("İnternette arama yapar (DuckDuckGo). Güncel bilgi, haber, fiyat, spor sonucu, "
                        "hava durumu, son gelişmeler veya bilmediğin/değişmiş olabilecek her konu için kullan."),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Arama sorgusu (kısa ve net)"},
                "kind": {"type": "string", "enum": ["web", "news"],
                         "description": "web: genel arama, news: güncel haberler (varsayılan web)"},
                "max_results": {"type": "integer", "description": "Sonuç sayısı, 1-8 (varsayılan 5)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "read_webpage",
        "description": ("Bir web sayfasının metin içeriğini okur. Arama sonucundaki özet yetmediğinde, "
                        "ayrıntı gerektiğinde web_search'ten gelen bir adresi okumak için kullan."),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Okunacak sayfanın tam adresi"},
                "max_chars": {"type": "integer", "description": "En fazla kaç karakter okunsun (1000-12000)"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "look_at_screen",
        "description": ("Kullanıcının ekranının anlık görüntüsünü alıp analiz eder. Ekranda ne olduğu, açık "
                        "pencereler, bir hata mesajı ya da form hakkında soru gelince kullan."),
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Ekran hakkında kullanıcının sorusu veya isteği"},
            },
        },
    },
    {
        "name": "remember_fact",
        "description": ("Kullanıcı hakkında kalıcı bir bilgiyi veya tercihi hafızaya kaydeder (örn. 'adım Kerim', "
                        "'sabahları kısa özet isterim'). Şifre, kart, kimlik numarası gibi hassas verileri ASLA kaydetme."),
        "parameters": {
            "type": "object",
            "properties": {"fact": {"type": "string", "description": "Kaydedilecek kısa bilgi cümlesi"}},
            "required": ["fact"],
        },
    },
    {
        "name": "forget_fact",
        "description": "Hafızadan, verilen metinle eşleşen kayıtları siler. 'hepsi' tüm hafızayı siler.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Silinecek kaydı bulan anahtar kelime"}},
            "required": ["query"],
        },
    },
    {
        "name": "list_memories",
        "description": "Hafızada kayıtlı olan bilgileri listeler.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "set_reminder",
        "description": ("Hatırlatıcı, alarm veya zamanlayıcı kurar. Göreli süre için minutes_from_now, "
                        "belirli saat için time_of_day (ve gerekirse date) kullan."),
        "parameters": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Zamanı gelince söylenecek hatırlatma metni"},
                "minutes_from_now": {"type": "number", "description": "Şu andan kaç dakika sonra (örn. 20, 0.5)"},
                "time_of_day": {"type": "string", "description": "24 saatlik saat, 'SS:DD' (örn. '17:30')"},
                "date": {"type": "string", "description": "İsteğe bağlı tarih 'YYYY-AA-GG'; yoksa en yakın o saat"},
                "repeat": {"type": "string", "enum": ["none", "daily"], "description": "daily: her gün tekrarla"},
            },
            "required": ["message"],
        },
    },
    {
        "name": "list_reminders",
        "description": "Kurulu hatırlatıcıları ve alarmları listeler.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "cancel_reminder",
        "description": "Bir hatırlatıcıyı numarasına veya metnine göre iptal eder; 'hepsi' tümünü iptal eder.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Hatırlatıcı numarası, metni veya 'hepsi'"}},
            "required": ["query"],
        },
    },
    {
        "name": "focus_mode",
        "description": ("Odak modu / Pomodoro. 'X dakika odaklan' → start; 'odağı bitir' → stop; 'mola ver' → break; "
                        "'odak ne kadar kaldı' → status. Odak süresince RAM/pil uyarıları susar; süre bitince robot mola önerir."),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start", "stop", "break", "status"],
                           "description": "Yapılacak işlem"},
                "minutes": {"type": "number",
                            "description": "start/break için süre (dakika); verilmezse ayarlardaki varsayılan kullanılır"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "add_todo",
        "description": ("Yapılacaklar listesine bir iş ekler. Son tarih verilecekse güncel tarihe göre 'YYYY-AA-GG' "
                        "yaz ('yarın', 'cuma' gibi sözleri tarihe çevir). Saat verilirse o saat için hatırlatıcı da kurulur."),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Yapılacak işin kısa açıklaması"},
                "due_date": {"type": "string", "description": "İsteğe bağlı son tarih, 'YYYY-AA-GG'"},
                "remind_time": {"type": "string",
                                "description": "İsteğe bağlı hatırlatma saati 'SS:DD' (son tarih günü, yoksa en yakın o saat)"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "list_todos",
        "description": ("Yapılacaklar listesini gösterir. 'Bugün ne işim var', 'açık işlerim', 'neler bitti' gibi "
                        "sorularda kullan. Kapsam: open (açıklar), today (bugün ve gecikenler), done, all."),
        "parameters": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["open", "today", "done", "all"],
                          "description": "Hangi işler listelensin (varsayılan open)"},
            },
        },
    },
    {
        "name": "complete_todo",
        "description": "Bir işi tamamlandı olarak işaretler. İşi numarasıyla ya da metnindeki bir kelimeyle bul.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "İşin numarası veya metninden bir parça"}},
            "required": ["query"],
        },
    },
    {
        "name": "delete_todo",
        "description": ("Yapılacaklardan bir işi siler (numara veya metin parçasıyla). 'tamamlananlar' biten tüm "
                        "işleri, 'hepsi' tüm listeyi siler."),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Numara, metin parçası, 'tamamlananlar' veya 'hepsi'"}},
            "required": ["query"],
        },
    },
    {
        "name": "create_folder",
        "description": ("Bir klasör oluşturur (varsayılan konum: masaüstü). Konum olarak masaüstü, belgeler, indirilenler, "
                        "resimler, müzik, videolar ya da ev klasörü söylenir; tam yol uydurma. Ad 'Proje/Belgeler' gibi "
                        "iç içe olabilir."),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Oluşturulacak klasörün adı"},
                "location": {"type": "string",
                             "description": "Nerede oluşturulacağı: masaüstü, belgeler, indirilenler, resimler, müzik, videolar, ev"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "delete_path",
        "description": ("Bulunan bir dosyayı veya klasörü kalıcı olarak silmeden Windows Geri Dönüşüm Kutusu'na taşır. "
                        "Mutlaka önce search_files ile tam yolu doğrula; ardından kullanıcıdan açık onay al. "
                        "Kullanıcı onay vermeden bu aracı çağırma. Yalnızca kullanıcı profilindeki öğelerde çalışır."),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "search_files sonucundan alınan tam dosya/klasör yolu"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "move_path",
        "description": ("Bulunan dosya veya klasörü belirtilen mevcut kullanıcı klasörüne taşır. "
                        "Önce search_files ile tam kaynak yolunu doğrula; hedef olarak masaüstü, belgeler, "
                        "indirilenler, resimler, müzik veya videolar kullan. Kullanıcı onayı olmadan çağırma. "
                        "Hedefte aynı adlı öğe varsa üzerine yazmaz."),
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Kaynak öğenin tam yolu"},
            "destination": {"type": "string", "description": "Mevcut hedef klasör takma adı veya kullanıcı içindeki tam yol"}},
            "required": ["path", "destination"]},
    },
    {
        "name": "copy_path",
        "description": ("Bulunan dosya veya klasörü mevcut kullanıcı klasörüne kopyalar. Önce search_files ile "
                        "tam kaynak yolunu doğrula; kullanıcı onayı olmadan çağırma. Hedefte aynı adlı öğe varsa "
                        "üzerine yazmaz."),
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Kaynak öğenin tam yolu"},
            "destination": {"type": "string", "description": "Mevcut hedef klasör takma adı veya kullanıcı içindeki tam yol"}},
            "required": ["path", "destination"]},
    },
    {
        "name": "rename_path",
        "description": ("Bulunan dosya veya klasörün adını aynı konumda değiştirir. Önce search_files ile "
                        "tam yolu doğrula; kullanıcı onayı olmadan çağırma. Yeni ad yalnızca bir ad olmalı, yol içeremez."),
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Kaynak öğenin tam yolu"},
            "new_name": {"type": "string", "description": "Yeni dosya/klasör adı"}},
            "required": ["path", "new_name"]},
    },
    {
        "name": "search_files",
        "description": ("Kullanıcının bilgisayarında dosya arar (varsayılan: İndirilenler, Masaüstü, Belgeler, "
                        "Resimler, Videolar, Müzik). 'Son indirdiğim PDF', 'sunum dosyalarım', 'fatura' gibi "
                        "isteklerde kullan. Bulunan dosyayı açmak için sonuçtaki 'yol' ile open_path çağır."),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Dosya veya klasör adında geçen sözcükler (boş olabilir)"},
                "extension": {"type": "string",
                              "description": "Uzantı filtresi, örn. 'pdf' ya da 'jpg,png' (isteğe bağlı)"},
                "folder": {"type": "string",
                           "description": "Tek klasörde ara: 'indirilenler', 'masaüstü', 'belgeler' vb. ya da tam yol"},
                "sort": {"type": "string", "enum": ["newest", "oldest", "largest"],
                         "description": "newest: en yeni önce (varsayılan), oldest: en eski, largest: en büyük"},
                "max_results": {"type": "integer", "description": "Sonuç sayısı, 1-10 (varsayılan 5)"},
            },
        },
    },
    {
        "name": "read_clipboard",
        "description": ("Panoya (kopyalanan metne) bakar. 'Kopyaladığımı özetle/çevir/düzelt', 'panodaki hata "
                        "ne demek' gibi isteklerde kullan."),
        "parameters": {
            "type": "object",
            "properties": {
                "max_chars": {"type": "integer", "description": "En fazla kaç karakter okunsun (500-12000)"},
            },
        },
    },
    {
        "name": "write_clipboard",
        "description": ("Verilen metni panoya kopyalar. Düzeltilmiş/çevrilmiş metin balona sığmayacak kadar "
                        "uzunsa ya da kullanıcı 'panoya koy' derse kullan."),
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Panoya yazılacak metin"}},
            "required": ["text"],
        },
    },
    {
        "name": "media_control",
        "description": ("Çalan müziği/videoyu yönetir: oynat-duraklat, sonraki parça, önceki parça, durdur. "
                        "'Müziği durdur', 'sonraki şarkı', 'devam ettir' gibi isteklerde kullan."),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop"],
                           "description": "play_pause: oynat/duraklat, next: sonraki, previous: önceki, stop: durdur"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "control_brightness",
        "description": "Ekran parlaklığını okur ya da değiştirir (0-100). 'Parlaklığı kıs', 'parlaklık %70 olsun' gibi isteklerde kullan.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "set", "up", "down"],
                           "description": "get: oku, set: belirli seviyeye getir, up/down: artır/azalt"},
                "level": {"type": "integer",
                          "description": "set için hedef seviye (0-100); up/down için adım (varsayılan 10)"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "lock_screen",
        "description": "Bilgisayarın ekranını kilitler (oturum açık kalır). 'Bilgisayarı kilitle' gibi isteklerde kullan.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "clipboard_history",
        "description": ("Daha önce kopyalanan metinlerin geçmişine bakar (1 = en yeni). 'Az önce kopyaladığım link', "
                        "'panoda daha önce ne vardı' gibi isteklerde kullan. Güncel pano için read_clipboard kullan."),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "get", "search", "clear"],
                           "description": "list: son kayıtlar, get: tek kaydın tam metni, search: ara, clear: geçmişi sil"},
                "index": {"type": "integer", "description": "get için kayıt sırası (1 = en yeni)"},
                "query": {"type": "string", "description": "search/list için aranacak sözcükler"},
            },
        },
    },

    {
        "name": "create_project",
        "description": ("Belgeler/OrbiProjects altında yeni bir proje klasörü oluşturur. "
                        "template=static_web seçilirse index.html, style.css, script.js ve README.md hazırlar. "
                        "Var olan proje klasörüne dokunmaz."),
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Proje klasör adı"},
            "template": {"type": "string", "enum": ["blank", "static_web"], "description": "Proje şablonu"}
        }, "required": ["name"]}
    },
    {
        "name": "write_project_file",
        "description": ("Belgeler/OrbiProjects içindeki belirtilen projeye yeni metin/kod dosyası yazar. "
                        "Yalnızca göreli yol kullan; mevcut dosyanın üzerine yazmaz. Her dosya yazımı kullanıcı onayı gerektirir."),
        "parameters": {"type": "object", "properties": {
            "project": {"type": "string", "description": "Proje klasör adı"},
            "path": {"type": "string", "description": "Proje içindeki göreli dosya yolu"},
            "content": {"type": "string", "description": "Dosyanın tam içeriği"}
        }, "required": ["project", "path", "content"]}
    },
    {
        "name": "inspect_project",
        "description": ("Belgeler/OrbiProjects içindeki projeyi inceler; dosyaları listeler, Python ve JSON "
                        "sözdizimini kontrol eder. Salt okunurdur."),
        "parameters": {"type": "object", "properties": {
            "project": {"type": "string", "description": "Proje klasör adı"}
        }, "required": ["project"]}
    },
]

TOOL_LABELS = {
    "create_project": "proje çalışma alanı oluşturuyorum",
    "write_project_file": "proje dosyasını yazıyorum",
    "inspect_project": "projeyi kontrol ediyorum",
    "open_application": "uygulamayı açıyorum",
    "close_application": "uygulamayı kapatıyorum",
    "get_system_status": "sistem durumuna bakıyorum",
    "take_screenshot": "ekran görüntüsü alıyorum",
    "control_volume": "sesi ayarlıyorum",
    "open_path": "dosya/klasörü açıyorum",
    "web_search": "internette arıyorum",
    "read_webpage": "sayfayı okuyorum",
    "look_at_screen": "ekrana bakıyorum",
    "remember_fact": "hafızama kaydediyorum",
    "forget_fact": "hafızamdan siliyorum",
    "list_memories": "hafızama bakıyorum",
    "set_reminder": "hatırlatıcı kuruyorum",
    "list_reminders": "hatırlatıcılara bakıyorum",
    "cancel_reminder": "hatırlatıcıyı iptal ediyorum",
    "focus_mode": "odak modunu ayarlıyorum",
    "create_folder": "klasör oluşturuyorum",
    "add_todo": "yapılacaklara ekliyorum",
    "list_todos": "yapılacaklara bakıyorum",
    "complete_todo": "işi tamamlıyorum",
    "delete_todo": "listeden siliyorum",
    "search_files": "dosya arıyorum",
    "delete_path": "Geri Dönüşüm Kutusu'na taşıyorum",
    "move_path": "dosya/klasör taşıyorum",
    "copy_path": "dosya/klasör kopyalıyorum",
    "rename_path": "yeniden adlandırıyorum",
    "read_clipboard": "panoya bakıyorum",
    "write_clipboard": "panoya yazıyorum",
    "media_control": "medyayı yönetiyorum",
    "control_brightness": "parlaklığı ayarlıyorum",
    "lock_screen": "ekranı kilitliyorum",
    "clipboard_history": "pano geçmişine bakıyorum",
}
