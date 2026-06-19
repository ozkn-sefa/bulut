import os
import time
import json
import hashlib
from flask import request, session, redirect, url_for, jsonify, Response

from extensions import (
    supabase, r2_client, R2_BUCKET_NAME, redis_client,
    movie_drive_id_cache, playlist_cache,
    get_supabase_client, get_signed_avatar_url, generate_stream_token,
    log_event, render_response, is_json_requested
)

def index():
    if 'user' not in session:
        if is_json_requested():
            return jsonify({"error": "Unauthorized", "message": "Giriş yapmalısınız."}), 401
        return render_response('landing.html')
    
    if 'user' in session and session.get('avatar_path'):
        session['avatar_url'] = get_signed_avatar_url(session.get('avatar_path'))

    query_param = request.args.get('q', '')
    category_param = request.args.get('category', '')
    
    use_cache = not query_param and not category_param
    movies = []
    categories = []

    if use_cache and redis_client:
        try:
            cached_data = redis_client.get("homepage_data")
            if cached_data:
                data = json.loads(cached_data)
                print("⚡ Veriler Upstash Redis'ten ışık hızında çekildi!")
                return render_response('index.html', movies=data['movies'], categories=data['categories'], current_query='', current_category='')
        except Exception as e:
            print(f"⚠️ Redis Okuma Hatası: {e}")

    try:
        client = get_supabase_client()
        db_query = client.table('movies').select('*')
        
        if query_param:
            db_query = db_query.ilike('title', f'%{query_param}%')
        
        if category_param:
            selected_categories = [c.strip() for c in category_param.split(',') if c.strip()]
            if selected_categories:
                or_conditions = ",".join([f"category.ilike.%{c}%" for c in selected_categories])
                db_query = db_query.or_(or_conditions)
            
        # --- KUSURSUZ MİMARİ: OOM RİSKİNİ ÖNLEME (LIMIT 50) ---
        res = db_query.order('created_at', desc=True).limit(50).execute()
        movies = res.data or []
        
        all_res = client.table('movies').select('category').execute()
        category_set = set()
        for m in (all_res.data or []):
            if m.get('category'):
                parts = [p.strip() for p in m['category'].split(',')]
                for p in parts:
                    if p: category_set.add(p)
        categories = sorted(list(category_set))
        
        if use_cache and redis_client:
            try:
                redis_client.setex("homepage_data", 60, json.dumps({
                    "movies": movies,
                    "categories": categories
                }))
                print("💾 Veriler veritabanından alındı ve Redis'e yedeklendi.")
            except Exception as e:
                print(f"⚠️ Redis Yazma Hatası: {e}")
            
    except Exception as e:
        print(f"❌ DB Hatası: {e}")
        
    return render_response('index.html', movies=movies, categories=categories, 
                           current_query=query_param, current_category=category_param)


def stream_r2_file(movie_id, filename):
    if 'user' not in session:
        return "Giriş yapmalısınız", 401

    CF_WORKER_URL = os.getenv('CF_WORKER_URL', '').rstrip('/')
    STREAM_SECRET = os.getenv('STREAM_SECRET', 'bulut-juri-ozel-sifresi-123')

    if not CF_WORKER_URL:
        return "Edge Computing ayarları eksik (.env kontrol edin)", 500

    try:
        if movie_id in movie_drive_id_cache:
            r2_key = movie_drive_id_cache[movie_id]
        else:
            client = get_supabase_client()
            res = client.table('movies').select('drive_id').eq('id', movie_id).single().execute()
            movie = res.data
            if not movie or not movie.get('drive_id'):
                return "Video kaynağı bulunamadı", 404
            r2_key = movie['drive_id'].strip()
            movie_drive_id_cache[movie_id] = r2_key

        parent_dir = r2_key.rsplit('/', 1)[0] + '/' if '/' in r2_key else ''
        target_path = f"{parent_dir}{filename}"

        # --- KUSURSUZ MİMARİ DÜZELTMESİ 4: GÜVENLİ EDGE TOKEN ---
        raw_token = f"{movie_id}_{STREAM_SECRET}".encode('utf-8')
        token = hashlib.sha256(raw_token).hexdigest()

        edge_url = f"{CF_WORKER_URL}/{token}/{movie_id}/{target_path}"

        if filename.endswith('.m3u8'):
            bucket_name = os.getenv('R2_BUCKET_NAME', 'bulut')
            obj = r2_client.get_object(Bucket=bucket_name, Key=target_path)
            m3u8_content = obj['Body'].read().decode('utf-8')

            new_m3u8 = []
            for line in m3u8_content.splitlines():
                line = line.strip()
                if line and not line.startswith('#'):
                    if line.startswith('http'):
                        new_m3u8.append(line)
                    else:
                        file_path = f"{parent_dir}{line}"
                        edge_file_url = f"{CF_WORKER_URL}/{token}/{movie_id}/{file_path}"
                        new_m3u8.append(edge_file_url)
                else:
                    new_m3u8.append(line)

            return Response('\n'.join(new_m3u8), mimetype='application/vnd.apple.mpegurl')

        return redirect(edge_url, code=302)

    except Exception as e:
        print(f"Edge Yönlendirme Hatası: {e}")
        return f"Sistem hatası: {str(e)}", 500


def watch(movie_id):
    if 'user' not in session:
        if is_json_requested():
            return jsonify({"error": "Unauthorized", "message": "Giriş yapmalısınız."}), 401
        return redirect(url_for('login'))
        
    user_id = session['user']
    if session.get('avatar_path'):
        session['avatar_url'] = get_signed_avatar_url(session.get('avatar_path'))

    try:
        client = get_supabase_client()
        res = client.table('movies').select('*').eq('id', movie_id).single().execute()
        movie = res.data
        if not movie:
            if is_json_requested():
                return jsonify({"error": "Not Found", "message": "Film bulunamadı."}), 404
            return "Film bulunamadı", 404

        interactions_res = client.table('interactions').select('user_id, type').eq('movie_id', movie_id).execute()
        interactions = interactions_res.data or []
        
        like_count = sum(1 for i in interactions if i['type'] == 'like')
        dislike_count = sum(1 for i in interactions if i['type'] == 'dislike')
        user_interaction = next((i['type'] for i in interactions if i['user_id'] == user_id), None)

        comments_res = client.table('comments').select('*, profiles(username, avatar_url)').eq('movie_id', movie_id).order('created_at', desc=True).execute()
        comments = comments_res.data or []

        for comment in comments:
            profile = comment.get('profiles')
            if profile and profile.get('avatar_url'):
                comment['user_avatar'] = get_signed_avatar_url(profile['avatar_url'])
            else:
                comment['user_avatar'] = None

        in_watchlist = False
        try:
            wl_res = client.table('watchlists').select('*').eq('movie_id', movie_id).eq('user_id', user_id).execute()
            if wl_res.data:
                in_watchlist = True
        except Exception as e:
            print(f"Watchlist fetch error: {e}")

        stream_token = generate_stream_token(user_id)
        log_event("VIDEO_PLAY", f"Kullanıcı '{movie.get('title')}' filminin izleme sayfasına girdi.", level="info")

    except Exception as e:
        print(f"Watch fetch error: {e}")
        log_event("WATCH_ERROR", f"Film detayları yüklenirken hata oluştu: {e}", level="critical")
        try:
            import sentry_sdk
            sentry_sdk.capture_exception(e)
        except:
            pass
        
        if is_json_requested():
            return jsonify({"error": "Internal Server Error", "message": str(e)}), 500
        return f"Hata: {e}", 500
        
    return render_response('player.html', 
                           movie=movie, 
                           like_count=like_count, 
                           dislike_count=dislike_count, 
                           user_interaction=user_interaction,
                           comments=comments,
                           in_watchlist=in_watchlist,
                           stream_token=stream_token)


def interact(movie_id):
    if 'user' not in session:
        return {"error": "Unauthorized"}, 401
        
    user_id = session['user']
    data = request.get_json()
    interaction_type = data.get('type')
    
    if interaction_type not in ['like', 'dislike']:
        return {"error": "Invalid type"}, 400

    try:
        client = get_supabase_client()
        existing = client.table('interactions').select('*').eq('movie_id', movie_id).eq('user_id', user_id).execute()
        
        if existing.data:
            current_type = existing.data[0]['type']
            if current_type == interaction_type:
                client.table('interactions').delete().eq('movie_id', movie_id).eq('user_id', user_id).execute()
                status = "removed"
            else:
                client.table('interactions').update({"type": interaction_type}).eq('movie_id', movie_id).eq('user_id', user_id).execute()
                status = "updated"
        else:
            client.table('interactions').insert({
                "movie_id": movie_id,
                "user_id": user_id,
                "type": interaction_type
            }).execute()
            status = "added"

        likes = client.table('interactions').select('*', count='exact').eq('movie_id', movie_id).eq('type', 'like').execute()
        dislikes = client.table('interactions').select('*', count='exact').eq('movie_id', movie_id).eq('type', 'dislike').execute()
        
        return {
            "status": status,
            "likes": likes.count or 0,
            "dislikes": dislikes.count or 0
        }
    except Exception as e:
        return {"error": str(e)}, 500


def add_comment(movie_id):
    if 'user' not in session:
        return jsonify({"error": "Giriş yapmalısınız"}), 401
        
    user_id = session['user']
    data = request.get_json()
    content = data.get('content')
    
    if not content or len(content.strip()) < 2:
        return jsonify({"error": "Yorum çok kısa"}), 400

    try:
        client = get_supabase_client()
        client.table('comments').insert({
            "movie_id": movie_id,
            "user_id": user_id,
            "content": content
        }).execute()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def movie_watchlist(movie_id):
    if 'user' not in session:
        return jsonify({"error": "Giriş yapmalısınız"}), 401
    
    user_id = session['user']
    client = get_supabase_client()
    
    if request.method == 'GET':
        res = client.table('watchlists').select('*').eq('movie_id', movie_id).eq('user_id', user_id).execute()
        return jsonify({"in_watchlist": bool(res.data)})
        
    if request.method == 'POST':
        try:
            existing = client.table('watchlists').select('*').eq('movie_id', movie_id).eq('user_id', user_id).execute()
            
            if existing.data:
                client.table('watchlists').delete().eq('movie_id', movie_id).eq('user_id', user_id).execute()
                return jsonify({"status": "removed"})
            else:
                client.table('watchlists').insert({
                    "movie_id": movie_id,
                    "user_id": user_id
                }).execute()
                return jsonify({"status": "added"})
        except Exception as e:
            return jsonify({"error": str(e)}), 500


def user_watchlist():
    if 'user' not in session:
        return {"error": "Unauthorized"}, 401

    user_id = session['user']
    try:
        client = get_supabase_client()
        wl_res = client.table('watchlists').select('*, movies(*)').eq('user_id', user_id).order('created_at', desc=True).execute()
        items = []
        if wl_res.data:
            for entry in wl_res.data:
                movie = entry.get('movies')
                if isinstance(movie, list) and movie:
                    movie = movie[0]
                if not movie:
                    continue
                items.append({
                    'id': movie.get('id'),
                    'title': movie.get('title'),
                    'image_url': movie.get('image_url'),
                    'year': movie.get('year'),
                    'quality': movie.get('quality')
                })
        return jsonify({'watchlist': items})
    except Exception as e:
        return jsonify({'watchlist': []})


def movie_watch_history(movie_id):
    if 'user' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    user_id = session['user']
    client = get_supabase_client()

    if request.method == 'GET':
        try:
            res = client.table('watch_history').select('*').eq('movie_id', movie_id).eq('user_id', user_id).order('last_watched_at', desc=True).limit(1).execute()
            if res.data:
                rec = res.data[0]
                stopped_min = rec.get('stopped_at_minute')
                pos_seconds = int(stopped_min) * 60 if stopped_min is not None else 0
                return jsonify({'position': pos_seconds, 'stopped_at_minute': stopped_min, 'last_watched_at': rec.get('last_watched_at')})
            return jsonify({'position': 0})
        except Exception as e:
            return jsonify({'position': 0})

    # POST: upsert current position
    data = request.get_json() or {}
    pos = data.get('position')
    if pos is None:
        return jsonify({'error': 'position required'}), 400

    try:
        try:
            secs = float(pos)
        except Exception:
            secs = 0.0
        minutes = int(secs // 60)

        # --- KUSURSUZ MİMARİ DÜZELTMESİ 5: VERİTABANI BOMBARDIMANI ÖNLEME (REDIS BUFFER) ---
        if redis_client:
            try:
                cache_key = f"watch_hist_{user_id}_{movie_id}"
                last_saved_minute = redis_client.get(cache_key)
                if last_saved_minute and abs(int(last_saved_minute) - minutes) < 1:
                    return jsonify({'status': 'buffered', 'stopped_at_minute': minutes})
                redis_client.setex(cache_key, 3600, str(minutes))
            except Exception as e:
                print(f"Redis tamponlama hatası (Görmezden geliniyor): {e}")

        existing = client.table('watch_history').select('id').eq('movie_id', movie_id).eq('user_id', user_id).execute()
        if existing.data:
            client.table('watch_history').update({
                'stopped_at_minute': minutes,
                'last_watched_at': 'now()'
            }).eq('movie_id', movie_id).eq('user_id', user_id).execute()
        else:
            client.table('watch_history').insert({
                'movie_id': movie_id,
                'user_id': user_id,
                'stopped_at_minute': minutes,
                'last_watched_at': 'now()'
            }).execute()

        return jsonify({'status': 'ok', 'stopped_at_minute': minutes})
    except Exception as e:
        print(f"Watch history POST error: {e}")
        return jsonify({'error': str(e)}), 500
