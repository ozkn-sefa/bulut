# 1. Temel imaj olarak hafif (slim) bir Python sürümü kullanıyoruz
FROM python:3.11-slim

# 2. Konteyner içindeki çalışma dizinimizi belirliyoruz
WORKDIR /app

# 3. Önce sadece requirements.txt dosyasını kopyalıyoruz (Docker Cache optimizasyonu için)
COPY requirements.txt .

# 4. Gerekli kütüphaneleri kuruyoruz
RUN pip install --no-cache-dir -r requirements.txt

# 5. Projedeki diğer tüm dosyaları kopyalıyoruz
COPY . .

# 6. Dışarıya açılacak portu belirtiyoruz
EXPOSE 5000

# 7. Uygulamayı başlatma komutu
CMD ["python", "app.py"]