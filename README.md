# ☁️ Bulut Film İzleme ve Sosyal Etkileşim Platformu

Bu proje; Flask, Supabase, Cloudflare R2, Redis (Upstash) ve Google Dialogflow entegrasyonu ile geliştirilmiş; gerçek zamanlı, yüksek performanslı ve modern bir bulut film izleme, birlikte izleme (Watch Party) ve yapay zeka destekli yardım platformudur.

Proje hem web üzerinden hem de entegre Telegram Botu aracılığıyla film aramaları yapılmasına, gerçek zamanlı chat destek sistemiyle kullanıcılara canlı yardım sunulmasına ve yüksek kaliteli video yayınlarının (HLS / M3U8) edge sunucular üzerinden güvenli bir şekilde aktarılmasına olanak tanır.

---

## 🚀 Sistem Mimarisi ve İşleyiş

Aşağıdaki diyagramda platformun bileşenleri ve veri akış yönleri gösterilmektedir:

```mermaid
graph TD
    User([Kullanıcı / İstemci]) <-->|Web / Socket.IO| Flask[Flask Web Server]
    Telegram[Telegram Bot] <-->|Webhooks| Flask
    
    subgraph Bulut & Edge
        CF_Worker[Cloudflare Workers / Edge] -->|Edge Token Doğrulama| R2[(Cloudflare R2 Storage)]
    end
    
    Flask <-->|Supabase Client| Supabase[(Supabase Database & Auth)]
    Flask <-->|NLU API| Dialogflow[Google Dialogflow AI]
    Flask <-->|Distributed Cache / Queue| Redis[(Upstash Redis)]
    Flask -->|Hata İzleme| Sentry[Sentry SDK]
    
    Flask -->|Yönlendirme / Playlist Güncelleme| CF_Worker
    User <-->|Video Akışı / TS Segmentleri| CF_Worker
```

---

## ✨ Temel Özellikler

### 1. 🎥 Güvenli ve Hızlı Video Akışı (HLS / M3U8 & Cloudflare R2)
* **Edge Computing Entegrasyonu:** Büyük video dosyalarının tarayıcıda doğrudan oynatılması yerine HTTP Live Streaming (HLS) standardında parçalanmış (`.m3u8` ve `.ts`) yapısı desteklenir.
* **Güvenli Edge Token Sistemi:** Filmler Cloudflare R2 üzerinde depolanır. Akış istekleri doğrudan dışarıya açılmaz; Flask uygulaması her istek için benzersiz bir SHA-256 tabanlı **Edge Token** üretir ve trafiği Cloudflare Workers üzerinden güvenli şekilde yönlendirir.
* **Bellek Dostu Yükleme:** Admin panelinden R2'ye dosya yüklenirken bellek şişmesini (OOM) önlemek için stream-based upload yöntemi kullanılır.

### 2. 🍿 Gerçek Zamanlı "Birlikte İzle" (Watch Party)
* **Socket.IO Senkronizasyonu:** Kullanıcıların arkadaşlarıyla aynı anda film izleyebilmeleri için oda (room) tabanlı senkronizasyon altyapısı bulunur.
* **Canlı Olay İletimi:** Oynat (play), duraklat (pause), süre kaydır (seek) ve odaya katılım/ayrılma durumları tüm izleyiciler arasında eş zamanlı olarak senkronize edilir.

### 3. 💬 Yapay Zeka Destekli Film Asistanı ve Canlı Destek
* **Dialogflow NLP/NLU:** Kullanıcıların doğal dil sorguları (örn. *"bana aksiyon filmi öner"*, *"Inception filminin yönetmeni kim?"*) Google Dialogflow ile analiz edilir.
* **Akıllı Öneri Motoru:** Kullanıcının izleme geçmişi (Watch History) ve izleme listesi (Watchlist) analiz edilerek kişiselleştirilmiş film önerileri sunulur.
* **Canlı Destek Sırası & Temsilci Atama:** Chatbot'un yetersiz kaldığı durumlarda kullanıcı canlı destek talebinde bulunabilir. Sistem, aktif adminler arasından otomatik yük dengeleme yaparak (Round-Robin veya Rastgele) kullanıcıyı bir temsilciye bağlar.

### 4. 🤖 Telegram Bot Entegrasyonu
* **Webhook Tabanlı İletişim:** Telegram webhook'u üzerinden gelen mesajlar Flask backend'ine iletilir ve Dialogflow üzerinden işlenerek Telegram kullanıcısına yanıt verilir.
* **İnteraktif Menüler:** Telegram kullanıcılarına özel butonlar yardımıyla kolayca film önerisi alma, şifre sıfırlama veya müşteri temsilcisine bağlanma seçenekleri sunulur.

### 5. 🛡️ Gelişmiş Yönetim & Analiz Paneli (Admin Dashboard)
* **CRUD Arayüzü:** Filmleri ekleme, güncelleme ve silme işlemleri doğrudan admin paneli üzerinden yönetilebilir.
* **Gerçek Zamanlı Analitikler:** En çok beğenilen filmler, en popüler türler ve son 60 dakika içindeki aktif kullanıcı sayıları gibi metrikler dinamik grafiklerle sunulur.
* **Sistem Günlüğü (Log Monitor):** Sistemde oluşan önemli olaylar ve kritik hatalar gerçek zamanlı olarak izlenebilir.

### 6. ⚡ Performans ve Dayanıklılık (Caching & Observability)
* **Upstash Redis Caching:** Anasayfa verileri ve kategoriler gibi sık erişilen veriler Redis üzerinde önbelleğe alınır. Database bombardımanını önlemek için izleme geçmişi verileri (Watch History) Redis buffer mekanizması ile belirli aralıklarla veritabanına yazılır.
* **LRU Memory Cache:** Redis bağlantısının kopması veya bulunmaması durumunda uygulama otomatik olarak RAM tabanlı Least Recently Used (LRU) önbellekleme mekanizmasına geçer.
* **Sentry Entegrasyonu:** Uygulamada meydana gelen kritik çalışma zamanı hataları otomatik olarak Sentry platformuna iletilerek takip edilir.

---

## 🛠️ Teknolojiler ve Kütüphaneler

### Backend / Sunucu
* **Flask (Python 3.11+):** Ana web çatısı.
* **Flask-SocketIO / Eventlet:** Gerçek zamanlı WebSocket iletişimi.
* **Supabase Python Client:** Veritabanı ve kimlik doğrulama yönetimi.
* **Boto3 & Botocore:** Cloudflare R2 (S3-compatible) bağlantısı.
* **Google Cloud Dialogflow SDK:** Doğal dil işleme ve bot zekası.
* **Upstash Redis SDK:** Dağıtık önbellekleme ve mesaj kuyruğu.
* **Sentry SDK:** Hata izleme ve gözlemlenebilirlik.

### Frontend / Arayüz
* **HTML5 & Vanilla CSS / JS:** Hızlı, sade ve premium tasarımlı istemci sayfaları.
* **Video.js:** HLS video oynatıcı altyapısı.
* **Chart.js:** Admin panelindeki analitik grafikler için.
* **FontAwesome & Tailwind Elements / Modern CSS:** Zengin görsel deneyim.

---

## 🗄️ Veritabanı Tablo Yapısı (Supabase Schema)

Platform, veri depolama için **Supabase (PostgreSQL)** kullanır. Başlıca tablolar şunlardır:

* **`profiles`:** Kullanıcıların profil bilgileri, kullanıcı adları ve avatar dosya yollarını tutar.
* **`movies`:** Film adı, açıklama, kategori, oyuncular, yönetmen, yapım yılı, kalite bilgisi (1080p vb.), süre, IMDb puanı, kapak resmi URL'si ve R2 dosya yolunu (`drive_id`) içerir.
* **`interactions`:** Kullanıcıların filmlere bıraktığı Like/Dislike etkileşimlerini saklar.
* **`comments`:** Filmlere yapılan kullanıcı yorumlarını ve oluşturulma tarihlerini içerir.
* **`watchlists`:** Kullanıcıların daha sonra izlemek üzere listelerine eklediği filmleri tutar.
* **`watch_history`:** Kullanıcıların filmleri hangi dakikada bıraktığını saklar (böylece kaldığı yerden devam edebilir).
* **`chat_sessions`:** Kullanıcıların canlı destek oturumlarını ve durumlarını (`active`, `closed`) yönetir.
* **`chat_logs`:** Destek oturumu boyunca kullanıcı ve admin/bot arasında geçen konuşma geçmişini kaydeder.
* **`chat_feedback`:** Kullanıcıların bot yanıtlarına verdiği olumlu/olumsuz geri bildirimleri depolar.
* **`system_logs`:** Sistem genelinde gerçekleşen olay ve hataları log seviyelerine göre saklar.

---

## ⚙️ Kurulum ve Çalıştırma

### 1. Gerekli Ortam Değişkenleri (.env)

Projenin kök dizininde bir `.env` dosyası oluşturun ve aşağıdaki değişkenleri kendi servislerinize göre doldurun:

```env
# Flask Ayarları
SECRET_KEY=your_very_secure_random_flask_secret_key
FLASK_DEBUG=True
PORT=5000

# Supabase Bağlantısı
SUPABASE_URL=https://your-supabase-project.supabase.co
SUPABASE_KEY=your-supabase-anon-or-service-role-key

# Cloudflare R2 Depolama (S3 Uyumlu)
R2_ACCOUNT_ID=your_cloudflare_account_id
R2_ACCESS_KEY_ID=your_r2_access_key_id
R2_SECRET_ACCESS_KEY=your_r2_secret_access_key
R2_BUCKET_NAME=bulut

# Edge Video Stream Ayarları
CF_WORKER_URL=https://your-worker-subdomain.workers.dev
STREAM_SECRET=bulut-juri-ozel-sifresi-123

# Redis Önbellek (Opsiyonel / Upstash önerilir)
REDIS_URL=rediss://default:your_redis_password@your-upstash-instance.upstash.io:6379

# Google Dialogflow & GCP Kimlik Bilgileri
# GCP key.json dosyanız proje ana dizininde bulunmalıdır.
GOOGLE_APPLICATION_CREDENTIALS=key.json

# Telegram Bot Entegrasyonu
TELEGRAM_TOKEN=your_telegram_bot_token
TELEGRAM_SECRET_TOKEN=your_telegram_webhook_header_secret

# Sentry Hata Takip (Opsiyonel)
SENTRY_DSN=https://your-sentry-key@o0.ingest.sentry.io/project-id
```

### 2. Yerel Çalıştırma (Lokal)

Gerekli Python paketlerini yükleyin ve sunucuyu başlatın:

```powershell
# Bağımlılıkları yükleyin
pip install -r requirements.txt

# Uygulamayı çalıştırın
python app.py
```
Uygulama varsayılan olarak `http://localhost:5000` adresinde çalışmaya başlayacaktır.

### 3. Docker ile Çalıştırma

Uygulamayı Docker üzerinde kolayca ayağa kaldırabilirsiniz:

```powershell
# Docker Compose ile build edip çalıştırın
docker-compose up --build
```

Konteyner ayağa kalktıktan sonra `5000` portundan web arayüzüne erişebilirsiniz. Dialogflow için gerekli olan GCP `key.json` dosyası, `docker-compose.yml` dosyasındaki volume tanımı sayesinde konteynere güvenli bir şekilde salt okunur (read-only) olarak bağlanacaktır.
