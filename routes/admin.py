import datetime
import json
from flask import request, session, flash, redirect, url_for, jsonify

from extensions import (
    r2_client, R2_BUCKET_NAME,
    get_supabase_client, log_event, is_admin, render_response,
    homepage_movies_cache, categories_cache, movie_drive_id_cache, playlist_cache
)

def upload_r2_file():
    if 'user' not in session:
        return jsonify({"error": "Giriş yapmalısınız"}), 401
        
    if not is_admin():
        return jsonify({"error": "Yetkisiz işlem. Sadece adminler dosya yükleyebilir."}), 403
        
    if not r2_client:
        return jsonify({"error": "R2 bağlantısı yapılandırılmamış. Lütfen .env dosyasını kontrol edin."}), 500
        
    if 'file' not in request.files:
        return jsonify({"error": "Dosya bulunamadı"}), 400
        
    file = request.files['file']
    r2_path = request.form.get('r2_path')
    
    if not r2_path:
        return jsonify({"error": "R2 yükleme yolu (r2_path) belirtilmedi"}), 400
        
    try:
        r2_path = r2_path.strip().replace('\\', '/')
        while '//' in r2_path:
            r2_path = r2_path.replace('//', '/')
            
        content_type = file.content_type
        if not content_type or content_type == 'application/octet-stream':
            if r2_path.endswith('.m3u8'):
                content_type = 'application/x-mpegURL'
            elif r2_path.endswith('.ts'):
                content_type = 'video/mp2t'
            else:
                content_type = 'application/octet-stream'
                
        # --- KUSURSUZ MİMARİ: RAM ŞİŞMESİNİ ÖNLEYEN STREAM YÜKLEME ---
        r2_client.upload_fileobj(
            file.stream,
            R2_BUCKET_NAME,
            r2_path,
            ExtraArgs={'ContentType': content_type}
        )
        
        return jsonify({"status": "success", "message": f"Dosya yüklendi: {r2_path}"})
    except Exception as e:
        print(f"R2 Upload Error for key {r2_path}: {e}")
        return jsonify({"error": f"R2 yükleme hatası: {str(e)}"}), 500


def admin_panel():
    if 'user' not in session:
        return redirect(url_for('login'))
    if not is_admin():
        flash('Bu sayfaya erişim yetkiniz yok.', 'danger')
        return redirect(url_for('index'))
        
    try:
        client = get_supabase_client()
        logs = client.table('chat_logs').select('*').order('created_at', desc=True).limit(20).execute().data
    except:
        logs = []

    return render_response('admin.html', logs=logs, is_admin=True)


def admin_analytics():
    if 'user' not in session:
        return redirect(url_for('login'))
    if not is_admin():
        flash('Bu sayfaya erişim yetkiniz yok.', 'danger')
        return redirect(url_for('admin_panel'))
    return render_response('admin_analytics.html')


def admin_movies():
    if 'user' not in session:
        return redirect(url_for('login'))
    if not is_admin():
        flash('Bu sayfaya erişim yetkiniz yok.', 'danger')
        return redirect(url_for('admin_panel'))
    
    try:
        client = get_supabase_client()
        # --- KUSURSUZ MİMARİ: ADMIN PANELİ RAM KORUMASI ---
        movies = client.table('movies').select('*').order('created_at', desc=True).limit(100).execute().data
    except:
        movies = []
        
    return render_response('admin_movies.html', movies=movies, is_admin=True)


def api_admin_add_movie():
    if not is_admin():
        return jsonify({'error': 'forbidden'}), 403
    
    data = request.get_json()
    if not data or not data.get('title'):
        return jsonify({'error': 'Film adı gereklidir.'}), 400
        
    try:
        movie_data = {
            "title": data.get('title'),
            "description": data.get('description'),
            "category": data.get('category'),
            "cast": data.get('cast'),
            "director": data.get('director'),
            "year": int(data.get('year')) if data.get('year') else None,
            "quality": data.get('quality', '1080p'),
            "duration": int(data.get('duration')) if data.get('duration') else None,
            "imdb_rating": float(data.get('imdb_rating')) if data.get('imdb_rating') else None,
            "image_url": data.get('image_url'),
            "drive_id": data.get('drive_id')
        }
        
        client = get_supabase_client()
        res = client.table('movies').insert(movie_data).execute()
        if res.data:
            homepage_movies_cache["movies"] = None
            homepage_movies_cache["categories"] = None
            categories_cache["data"] = None
            log_event("ADMIN_ACTION", f"Sisteme yeni film eklendi: {data.get('title')}", level="warning")
            return jsonify({'status': 'success', 'movie': res.data[0]})
        else:
            return jsonify({'error': 'Film eklenemedi.'}), 500
            
    except Exception as e:
        print(f"Error adding movie: {e}")
        return jsonify({'error': str(e)}), 500


def api_admin_update_movie(movie_id):
    if not is_admin():
        return jsonify({'error': 'forbidden'}), 403
    
    data = request.get_json()
    if not data or not data.get('title'):
        return jsonify({'error': 'Film adı gereklidir.'}), 400
        
    try:
        movie_data = {
            "title": data.get('title'),
            "description": data.get('description'),
            "category": data.get('category'),
            "cast": data.get('cast'),
            "director": data.get('director'),
            "year": int(data.get('year')) if data.get('year') else None,
            "quality": data.get('quality', '1080p'),
            "duration": int(data.get('duration')) if data.get('duration') else None,
            "imdb_rating": float(data.get('imdb_rating')) if data.get('imdb_rating') else None,
            "image_url": data.get('image_url'),
            "drive_id": data.get('drive_id'),
            "updated_at": "now()"
        }
        
        client = get_supabase_client()
        res = client.table('movies').update(movie_data).eq('id', movie_id).execute()
        if res.data:
            homepage_movies_cache["movies"] = None
            homepage_movies_cache["categories"] = None
            categories_cache["data"] = None
            if movie_id in movie_drive_id_cache:
                del movie_drive_id_cache[movie_id]
            for key in list(playlist_cache.keys()):
                if key.startswith(f"{movie_id}/"):
                    del playlist_cache[key]
            log_event("ADMIN_ACTION", f"Film güncellendi: {data.get('title')} (ID: {movie_id})", level="warning")
            return jsonify({'status': 'success', 'movie': res.data[0]})
        else:
            return jsonify({'error': 'Film güncellenemedi.'}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def api_admin_delete_movie(movie_id):
    if not is_admin():
        return jsonify({'error': 'forbidden'}), 403
        
    try:
        client = get_supabase_client()
        client.table('movies').delete().eq('id', movie_id).execute()
        log_event("ADMIN_ACTION", f"DİKKAT: Bir film sistemden tamamen silindi! (ID: {movie_id})", level="critical")
        homepage_movies_cache["movies"] = None
        homepage_movies_cache["categories"] = None
        categories_cache["data"] = None
        if movie_id in movie_drive_id_cache:
            del movie_drive_id_cache[movie_id]
        for key in list(playlist_cache.keys()):
            if key.startswith(f"{movie_id}/"):
                del playlist_cache[key]
        return jsonify({'status': 'success'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def api_admin_top_liked():
    if not is_admin():
        return jsonify({'error': 'forbidden'}), 403
    try:
        client = get_supabase_client()
        res = client.table('interactions').select('movie_id').eq('type', 'like').execute()
        rows = res.data or []
        counts = {}
        for r in rows:
            mid = r.get('movie_id')
            if not mid:
                continue
            counts[mid] = counts.get(mid, 0) + 1
        top = sorted(counts.items(), key=lambda x: x[1], reverse=True)[:10]
        
        if not top:
            return jsonify({'top_liked': []})
            
        top_ids = [mid for mid, cnt in top]
        movies_res = client.table('movies').select('id,title,image_url').in_('id', top_ids).execute()
        movies_map = {m['id']: m for m in movies_res.data or []}
        
        results = []
        for mid, cnt in top:
            movie = movies_map.get(mid, {})
            results.append({
                'movie_id': mid, 
                'title': movie.get('title', '(unknown)'), 
                'image_url': movie.get('image_url'), 
                'likes': cnt
            })
        return jsonify({'top_liked': results})
    except Exception as e:
        return jsonify({'top_liked': []})


def api_admin_top_genres():
    if not is_admin():
        return jsonify({'error': 'forbidden'}), 403
    try:
        client = get_supabase_client()
        res = client.table('watch_history').select('movies(category)').execute()
        rows = res.data or []
        
        genre_counts = {}
        for r in rows:
            movie = r.get('movies')
            if not movie: continue
            
            if isinstance(movie, list) and movie:
                movie = movie[0]
                
            cats = movie.get('category', '') or ''
            for c in [x.strip() for x in cats.split(',') if x.strip()]:
                genre_counts[c] = genre_counts.get(c, 0) + 1
        
        top_genres = sorted(genre_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        return jsonify({'top_genres': [{'genre': g, 'count': c} for g, c in top_genres]})
    except Exception as e:
        return jsonify({'top_genres': []})


def api_admin_active_users():
    if not is_admin():
        return jsonify({'error': 'forbidden'}), 403
    try:
        cutoff = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=60)
        cutoff_iso = cutoff.isoformat()
        users = set()
        client = get_supabase_client()
        for table, col in [('watch_history', 'last_watched_at'), ('interactions', 'created_at'), ('comments', 'created_at')]:
            try:
                r = client.table(table).select('user_id').gte(col, cutoff_iso).execute()
                for row in r.data or []:
                    uid = row.get('user_id')
                    if uid: users.add(uid)
            except Exception: continue
        return jsonify({'active_users_last_60m': len(users)})
    except Exception as e:
        return jsonify({'active_users_last_60m': 0})
