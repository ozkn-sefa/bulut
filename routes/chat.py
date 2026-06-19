import uuid
import datetime
from collections import Counter
from flask import request, session, jsonify

from extensions import get_supabase_client, detect_intent, is_admin

def chat():
    user_session_id = session.get('user') or str(uuid.uuid4())
    data = request.json
    user_message = data.get("message", "")
    current_movie_id = data.get("movie_id") 
    user_id = session.get('user')
    suggested_movie_id = None

    if not user_message:
        return jsonify({"reply": "Lütfen bir mesaj gönderin."}), 400

    msg_lower = user_message.lower()

    df_result = detect_intent(user_message, user_session_id)
    intent_name = df_result.intent.display_name
    parameters = df_result.parameters
    
    bot_reply = df_result.fulfillment_text 
    buttons = []

    if intent_name == "Destek.Canli":
        return jsonify({
            "reply": bot_reply if bot_reply else "Sizi hemen bir müşteri temsilcisine bağlıyorum. Lütfen hattan ayrılmayın...",
            "action": "start_live_chat" 
        })

    bilgi_tipi = parameters.get("bilgi-tipi", "")
    if isinstance(bilgi_tipi, list) and len(bilgi_tipi) > 0:
        bilgi_tipi = bilgi_tipi[0]
    bilgi_tipi = str(bilgi_tipi).lower().strip()

    if current_movie_id and intent_name not in ["Film.Arama", "Film.Detay"]:
        if any(word in msg_lower for word in ["yönet", "kim çekmiş"]):
            intent_name = "Film.Detay"; bilgi_tipi = "yönetmen"
        elif any(word in msg_lower for word in ["başrol", "oyunc", "kimler oynuyor", "oynuyor"]):
            intent_name = "Film.Detay"; bilgi_tipi = "oyuncu"
        elif any(word in msg_lower for word in ["hikaye", "konu", "anlatıyor", "özet"]):
            intent_name = "Film.Detay"; bilgi_tipi = "konu"
        elif any(word in msg_lower for word in ["puan", "imdb", "rating"]):
            intent_name = "Film.Detay"; bilgi_tipi = "puan"
        elif any(word in msg_lower for word in ["süre", "dakika", "uzunluk", "saat"]):
            intent_name = "Film.Detay"; bilgi_tipi = "süre"

    if intent_name == "Film.Arama":
        if any(word in msg_lower for word in ["öner", "tavsiye", "ne izlesem", "seç", "fikir"]):
            if not user_id:
                bot_reply = "Sana özel öneriler sunabilmem için önce giriş yapmalısın. 😊"
            else:
                try:
                    client = get_supabase_client()
                    history = client.table('watch_history').select('movie_id, movies(category)').eq('user_id', user_id).execute()
                    watchlist = client.table('watchlists').select('movie_id, movies(category)').eq('user_id', user_id).execute()
                    
                    all_user_data = (history.data or []) + (watchlist.data or [])
                    user_categories = []
                    watched_movie_ids = [h.get('movie_id') for h in (history.data or []) if h.get('movie_id')]

                    for item in all_user_data:
                        movies_obj = item.get('movies') or {}
                        if isinstance(movies_obj, list) and movies_obj: mov = movies_obj[0]
                        else: mov = movies_obj

                        if mov and mov.get('category'):
                            cats = [c.strip() for c in mov['category'].split(',') if c.strip()]
                            user_categories.extend(cats)

                    if user_categories:
                        most_common_cat = Counter(user_categories).most_common(1)[0][0]
                        movies_in_cat = client.table('movies').select('*').ilike('category', f'%{most_common_cat}%').execute()
                        suggestions = [m for m in (movies_in_cat.data or []) if m.get('id') not in watched_movie_ids]
                        
                        if suggestions:
                            selected_movie = suggestions[0]
                            suggested_movie_id = selected_movie.get('id')
                            bot_reply = f"Senin genelde **{most_common_cat}** tarzı filmleri sevdiğini fark ettim. Henüz izlemediğin **{selected_movie.get('title')}** filmini kesinlikle öneririm! 🍿"
                        else:
                            bot_reply = f"Görünüşe göre **{most_common_cat}** türündeki her şeyi izlemişsin! Gerçek bir sinema canavarısın."
                    else:
                        bot_reply = "Henüz bir film izlemediğin için zevkini tam çözemedim. Ama popüler 'Avengers' serisine ne dersin?"
                except Exception as e:
                    bot_reply = "Zevkini analiz ederken küçük bir hata oluştu ama aksiyon filmleri her zaman iyi bir fikirdir!"
        else:
            kategori = parameters.get("film-genre")
            if isinstance(kategori, list) and len(kategori) > 0: kategori = kategori[0]
            if kategori == "": kategori = None
            
            client = get_supabase_client()
            filmler_metni = ""
            
            if not kategori:
                res = client.table('movies').select('title, imdb_rating').limit(3).execute()
            else:
                res = client.table('movies').select('title, imdb_rating').ilike('category', f'%{kategori}%').limit(3).execute()
                
            if res.data:
                filmler_metni = ", ".join([f"{f['title']} (IMDb: {f.get('imdb_rating') or '-'})" for f in res.data])
            else:
                filmler_metni = "(Şu an bu türde film bulunmuyor)"

            if "[FİLMLER]" in bot_reply:
                bot_reply = bot_reply.replace("[FİLMLER]", filmler_metni)
            else:
                bot_reply = f"İşte filmler: {filmler_metni}."

    elif intent_name == "Film.Detay":
        if current_movie_id and bilgi_tipi:
            client = get_supabase_client()
            response = client.table('movies').select('*').eq('id', current_movie_id).execute()
            if response.data:
                film = response.data[0]
                if bilgi_tipi == "yönetmen": bot_reply = f"Bu filmin yönetmen koltuğunda {film.get('director', 'bilinmeyen biri')} oturuyor."
                elif bilgi_tipi == "konu": bot_reply = f"Hemen özetleyeyim: {film.get('description', 'Konu eklenmemiş.')}"
                elif bilgi_tipi == "oyuncu": bot_reply = f"Filmin başrollerinde: {film.get('cast', 'Bilgi yok.')}"
                elif bilgi_tipi == "puan": bot_reply = f"Bu filmin IMDb puanı: {film.get('imdb_rating', '-')}"
                elif bilgi_tipi == "süre": bot_reply = f"Film {film.get('duration', '?')} dakika sürüyor."
            else:
                bot_reply = "Bu bilgiye ulaşamıyorum."

    if intent_name == "Default Fallback Intent":
        buttons = ["Bana film öner 🍿", "Şifremi unuttum 🔐", "Müşteri temsilcisine bağlan 🎧"]

    if not bot_reply:
        bot_reply = "Sistemsel bir kesinti yaşıyorum. Lütfen daha sonra tekrar deneyin."

    log_id = None
    return jsonify({"reply": bot_reply, "log_id": log_id, "movie_id": suggested_movie_id, "buttons": buttons})


def chat_feedback():
    data = request.json
    log_id = data.get("log_id")
    is_positive = data.get("is_positive") 
    
    if log_id is not None and is_positive is not None:
        try:
            client = get_supabase_client()
            client.table('chat_feedback').insert({
                "log_id": log_id,
                "is_positive": is_positive
            }).execute()
        except Exception as e:
            print("Feedback kaydetme hatası:", e)
            
    return jsonify({"status": "success"})


def get_chat_session():
    user_id = session.get('user')
    if not user_id:
        return jsonify({"error": "Giriş yapmalısınız"}), 401
    
    try:
        client = get_supabase_client()
        res = client.table('chat_sessions').select('*').eq('user_id', user_id).eq('status', 'active').order('created_at', desc=True).limit(1).execute()
        
        if res.data:
            session_data = res.data[0]
            sess_id = str(session_data['id'])
            history = client.table('chat_logs').select('*').eq('session_id', sess_id).order('created_at', desc=False).execute()
            return jsonify({
                "session": session_data,
                "history": history.data or []
            })
        return jsonify({"session": None, "history": []})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def start_chat_session():
    user_id = session.get('user')
    if not user_id:
        return jsonify({"error": "Giriş yapmalısınız"}), 401
    
    try:
        client = get_supabase_client()
        existing = client.table('chat_sessions').select('*').eq('user_id', user_id).eq('status', 'active').execute()
        if existing.data:
            return jsonify({"status": "exists", "session": existing.data[0]})
            
        user_name = session.get('user_name', 'Kullanıcı')
        title = f"Destek: {user_name} ({datetime.datetime.now().strftime('%d.%m %H:%M')})"
        
        res = client.table('chat_sessions').insert({
            "user_id": user_id,
            "title": title,
            "status": "active"
        }).execute()
        
        return jsonify({"status": "success", "session": res.data[0]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def close_chat_session():
    from extensions import socketio
    data = request.json
    session_id = data.get('session_id')
    if not session_id:
        return jsonify({"error": "session_id gerekli"}), 400
        
    try:
        user_id = session.get('user')
        is_admin_user = is_admin()
        client = get_supabase_client()
        
        target_session = client.table('chat_sessions').select('*').eq('id', session_id).execute()
        if not target_session.data:
            return jsonify({"error": "Oturum bulunamadı"}), 404
            
        if not is_admin_user and target_session.data[0]['user_id'] != user_id:
            return jsonify({"error": "Yetkisiz işlem"}), 403
            
        client.table('chat_sessions').update({"status": "closed", "updated_at": "now()"}).eq('id', session_id).execute()
        socketio.emit('session_closed', {'session_id': session_id}, room=session_id)
        
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def get_admin_chat_sessions():
    if not is_admin():
        return jsonify({"error": "Yetkisiz"}), 403
        
    try:
        client = get_supabase_client()
        res = client.table('chat_sessions').select('*, profiles(username, avatar_url)').order('updated_at', desc=True).execute()
        return jsonify({"sessions": res.data or []})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def get_admin_chat_history(session_id):
    if not is_admin():
        return jsonify({"error": "Yetkisiz"}), 403
        
    try:
        client = get_supabase_client()
        history = client.table('chat_logs').select('*').eq('session_id', str(session_id)).order('created_at', desc=False).execute()
        return jsonify({"history": history.data or []})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
