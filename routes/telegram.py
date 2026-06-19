import os
import requests
from flask import request

from extensions import detect_intent, supabase

TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"

def telegram_webhook():
    incoming_token = request.headers.get('X-Telegram-Bot-Api-Secret-Token')
    expected_token = os.getenv('TELEGRAM_SECRET_TOKEN')
    if expected_token and incoming_token != expected_token:
        return "Forbidden", 403

    data = request.json
    
    if not data or "message" not in data:
        return "OK", 200
        
    message = data["message"]
    chat_id = message["chat"]["id"]
    user_text = message.get("text", "")
    
    if user_text:
        try:
            df_result = detect_intent(user_text, str(chat_id))
            intent_name = df_result.intent.display_name
            parameters = df_result.parameters
            bot_reply = df_result.fulfillment_text  
            
            if intent_name == "Film.Arama":
                kategori = parameters.get("film-genre")
                if isinstance(kategori, list) and len(kategori) > 0:
                    kategori = kategori[0]
                
                if kategori == "":
                    kategori = None

                client = supabase 
                filmler_metni = ""
                
                if not kategori:
                    res = client.table('movies').select('title, imdb_rating').limit(3).execute()
                else:
                    res = client.table('movies').select('title, imdb_rating').ilike('category', f'%{kategori}%').limit(3).execute()
                
                if res.data:
                    filmler_metni = ", ".join([f"{f['title']} (IMDb: {f.get('imdb_rating') or '-'})" for f in res.data])
                else:
                    filmler_metni = "(Şu an bu türde film bulunmuyor)"

                bot_reply = bot_reply.replace("[FİLMLER]", filmler_metni)
            
            if not bot_reply:
                bot_reply = "Şu an bağlantımda bir sorun var veya sizi tam anlayamadım. Lütfen farklı bir şekilde sorar mısınız?"
                
            payload = {"chat_id": chat_id, "text": bot_reply}

            if intent_name == "Default Fallback Intent":
                payload["reply_markup"] = {
                    "keyboard": [
                        [{"text": "Bana film öner 🍿"}],
                        [{"text": "Şifremi unuttum 🔐"}],
                        [{"text": "Müşteri temsilcisine bağlan 🎧"}]
                    ],
                    "resize_keyboard": True,
                    "one_time_keyboard": True
                }

            requests.post(f"{TELEGRAM_API_URL}/sendMessage", json=payload)
            
        except Exception as e:
            print(f"Telegram Webhook Hatası: {e}")
            
    return "OK", 200
