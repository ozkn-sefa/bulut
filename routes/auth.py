import time
import datetime
from flask import request, session, flash, redirect, url_for, jsonify

from extensions import (
    supabase, user_clients_cache, verified_tokens_cache,
    stream_tokens, get_signed_avatar_url, get_supabase_client, log_event,
    render_response, is_json_requested, enforce_cache_limits
)

def refresh_supabase_session_if_needed():
    # RAM Limit Kontrolü Devrede
    enforce_cache_limits()
    
    if 'user' in session and session.get('refresh_token'):
        expires_at = session.get('expires_at')
        now_ts = time.time()
        
        if not expires_at or now_ts > (float(expires_at) - 300):
            try:
                refresh_token = session.get('refresh_token')
                res = supabase.auth.refresh_session(refresh_token)
                if res and res.session:
                    old_token = session.get('access_token')
                    
                    session['access_token'] = res.session.access_token
                    session['refresh_token'] = res.session.refresh_token
                    session['expires_at'] = res.session.expires_at
                    
                    if old_token in user_clients_cache:
                        del user_clients_cache[old_token]
                    
                    print(f"⚡ {session.get('user_name')} için oturum token'ı başarıyla yenilendi.")
                else:
                    print("⚠️ Oturum yenileme başarısız, session temizleniyor.")
                    session.clear()
            except Exception as e:
                print(f"⚠️ Oturum yenileme sırasında hata oluştu: {e}")

def handle_mobile_auth():
    token = None
    auth_header = request.headers.get('Authorization')
    if auth_header and auth_header.startswith('Bearer '):
        token = auth_header.split(' ')[1]
    else:
        token = request.args.get('token') or request.args.get('jwt')
        
    if token:
        if session.get('access_token') == token and session.get('user'):
            return

        try:
            if token in stream_tokens:
                token_data = stream_tokens[token]
                if datetime.datetime.now() < token_data['expires']:
                    session['user'] = token_data['user']
                    session['user_email'] = "mobile_stream_user@hdfilmcenneti.app"
                    session['user_name'] = "Mobile Stream User"
                    session['is_admin'] = False
                    session['avatar_url'] = None
                    return
                else:
                    del stream_tokens[token]
                    return

            now_ts = time.time()
            cached_user = None
            if token in verified_tokens_cache:
                user_obj, exp = verified_tokens_cache[token]
                if now_ts < exp:
                    cached_user = user_obj

            if cached_user:
                user_res_user = cached_user
            else:
                user_res = supabase.auth.get_user(token)
                user_res_user = user_res.user if user_res else None
                if user_res_user:
                    verified_tokens_cache[token] = (user_res_user, now_ts + 300)

            if user_res_user:
                session['user'] = user_res_user.id
                session['user_email'] = user_res_user.email
                session['access_token'] = token
                
                try:
                    client = get_supabase_client()
                    profile_res = client.table('profiles').select('*').eq('id', user_res_user.id).execute()
                    if profile_res.data:
                        profile = profile_res.data[0]
                        session['user_name'] = profile.get('username') or user_res_user.email.split('@')[0]
                        avatar_path = profile.get('avatar_url')
                        session['avatar_path'] = avatar_path
                        session['avatar_url'] = get_signed_avatar_url(avatar_path)
                        try:
                            session['is_admin'] = int(profile.get('role') or 0) == 1
                        except Exception:
                            session['is_admin'] = False
                    else:
                        user_name = user_res_user.user_metadata.get('username', user_res_user.email.split('@')[0])
                        session['user_name'] = user_name
                        session['is_admin'] = False
                        session['avatar_url'] = None
                except Exception as e:
                    print(f"Mobile auth profile sync error: {e}")
                    session['user_name'] = user_res_user.email.split('@')[0].capitalize()
                    session['is_admin'] = False
        except Exception as e:
            print(f"Mobile Bearer token validation failed: {e}")


def signup():
    if request.method == 'POST':
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form
            
        email = data.get('email')
        password = data.get('password')
        username = data.get('username')
        
        try:
            res = supabase.auth.sign_up({
                "email": email,
                "password": password,
                "options": {
                    "data": {"username": username}
                }
            })
            
            if res.user:
                try:
                    supabase.table('profiles').upsert({
                        "id": res.user.id,
                        "username": username,
                        "updated_at": "now()"
                    }).execute()
                except Exception as e:
                    print(f"Initial profile creation error: {e}")
                    
            log_event("USER_SIGNUP", f"Yeni kullanıcı kayıt oldu: {email}", level="info")
            
            if is_json_requested():
                return jsonify({
                    "status": "success",
                    "message": "Kayıt başarılı! Lütfen e-posta adresinizi doğrulayın.",
                    "user": {"id": res.user.id, "email": res.user.email}
                }), 201
                
            flash('Kayıt başarılı! Lütfen e-posta adresinizi doğrulayın.', 'success')
            return redirect(url_for('login'))
        
        except Exception as e:
            if is_json_requested():
                return jsonify({"error": f"Kayıt hatası: {str(e)}"}), 400
            flash(f'Kayıt hatası: {str(e)}', 'danger')
            
    return render_response('signup.html', message="Lütfen POST metodu ile email, password ve username göndererek kayıt olun.")


def login():
    if 'user' in session and not is_json_requested():
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form
            
        email = data.get('email')
        password = data.get('password')
        
        try:
            res = supabase.auth.sign_in_with_password({
                "email": email,
                "password": password
            })
            session['user'] = res.user.id
            session['user_email'] = res.user.email
            if res.session:
                session['access_token'] = res.session.access_token
                session['refresh_token'] = res.session.refresh_token
                session['expires_at'] = res.session.expires_at
            
            try:
                client = get_supabase_client()
                profile_res = client.table('profiles').select('*').eq('id', res.user.id).execute()
                
                if not profile_res.data:
                    user_name = res.user.user_metadata.get('username', res.user.email.split('@')[0])
                    client.table('profiles').insert({
                        "id": res.user.id,
                        "username": user_name,
                        "updated_at": "now()"
                    }).execute()
                    session['user_name'] = user_name
                    session['is_admin'] = False
                    session['avatar_url'] = None
                else:
                    profile = profile_res.data[0]
                    session['user_name'] = profile.get('username') or res.user.email.split('@')[0]
                    avatar_path = profile.get('avatar_url') 
                    session['avatar_path'] = avatar_path
                    session['avatar_url'] = get_signed_avatar_url(avatar_path)
                    try:
                        session['is_admin'] = int(profile.get('role') or 0) == 1
                    except Exception:
                        session['is_admin'] = False
                
                log_event("USER_LOGIN", f"Kullanıcı sisteme giriş yaptı: {session.get('user_name')}", level="info")
                    
            except Exception as e:
                print(f"Profile sync error: {e}")
                session['user_name'] = res.user.email.split('@')[0].capitalize()
                session['is_admin'] = False
                
            if is_json_requested():
                return jsonify({
                    "status": "success",
                    "access_token": res.session.access_token if res.session else None,
                    "refresh_token": res.session.refresh_token if res.session else None,
                    "user": {
                        "id": res.user.id,
                        "email": res.user.email,
                        "username": session.get('user_name'),
                        "avatar_url": session.get('avatar_url'),
                        "is_admin": session.get('is_admin', False)
                    }
                })
                
            return redirect(url_for('index'))
        except Exception as e:
            if is_json_requested():
                return jsonify({"error": "Giriş başarısız. Lütfen bilgilerinizi kontrol edin.", "detail": str(e)}), 401
            flash('Giriş başarısız. Lütfen bilgilerinizi kontrol edin.', 'danger')
            
    if is_json_requested():
        return jsonify({"message": "Lütfen POST metodu ile email ve password gönderin."}), 400
    return render_response('login.html')


def logout():
    supabase.auth.sign_out()
    session.clear()
    return redirect(url_for('index'))


def reset_password():
    if request.method == 'POST':
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form
            
        email = data.get('email')
        try:
            supabase.auth.reset_password_for_email(email)
            if is_json_requested():
                return jsonify({"status": "success", "message": "Şifre sıfırlama bağlantısı gönderildi! Lütfen e-postanızı kontrol edin."})
            flash('Şifre sıfırlama bağlantısı gönderildi! Lütfen e-postanızı kontrol edin.', 'info')
        except Exception as e:
            if is_json_requested():
                return jsonify({"error": f"Hata: {str(e)}"}), 400
            flash(f'Hata: {str(e)}', 'danger')
            
    return render_response('reset_password.html', message="Lütfen POST metodu ile sıfırlama e-postası gönderin.")


def profile():
    if 'user' not in session:
        if is_json_requested():
            return jsonify({"error": "Unauthorized", "message": "Giriş yapmalısınız."}), 401
        return redirect(url_for('login'))
        
    user_id = session['user']
    client = get_supabase_client()
    
    if request.method == 'POST':
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form
            
        action = data.get('action')
        
        if action == 'update_info':
            username = data.get('username')
            try:
                client.table('profiles').update({
                    "username": username,
                    "updated_at": "now()"
                }).eq('id', user_id).execute()
                session['user_name'] = username
                if is_json_requested():
                    return jsonify({"status": "success", "message": "Profil başarıyla güncellendi.", "username": username})
                flash('Profil başarıyla güncellendi.', 'success')
            except Exception as e:
                if is_json_requested():
                    return jsonify({"error": f"Hata: {str(e)}"}), 400
                flash(f'Hata: {str(e)}', 'danger')
                
        elif action == 'upload_avatar':
            file = request.files.get('avatar')
            if file:
                file_ext = file.filename.split('.')[-1]
                file_path = f"{user_id}/avatar.{file_ext}"
                
                try:
                    file_content = file.read()
                    res = client.storage.from_('avatars').upload(
                        path=file_path,
                        file=file_content,
                        file_options={"upsert": "true", "content-type": file.content_type}
                    )
                    
                    avatar_path = file_path
                    
                    client.table('profiles').update({
                        "avatar_url": avatar_path,
                        "updated_at": "now()"
                    }).eq('id', user_id).execute()
                    
                    session['avatar_path'] = avatar_path
                    session['avatar_url'] = get_signed_avatar_url(avatar_path)
                    if is_json_requested():
                        return jsonify({"status": "success", "message": "Profil resmi güncellendi.", "avatar_url": session['avatar_url']})
                    flash('Profil resmi güncellendi.', 'success')
                except Exception as e:
                    if is_json_requested():
                        return jsonify({"error": f"Resim yükleme hatası: {str(e)}"}), 400
                    flash(f'Resim yükleme hatası: {str(e)}', 'danger')
            else:
                if is_json_requested():
                    return jsonify({"error": "Yüklenecek resim bulunamadı."}), 400
                    
        elif action == 'change_password':
            new_password = data.get('new_password')
            confirm_password = data.get('confirm_password')
            
            if new_password == confirm_password:
                try:
                    client.auth.update_user({"password": new_password})
                    if is_json_requested():
                        return jsonify({"status": "success", "message": "Şifreniz başarıyla değiştirildi."})
                    flash('Şifreniz başarıyla değiştirildi.', 'success')
                except Exception as e:
                    if is_json_requested():
                        return jsonify({"error": f"Şifre değiştirme hatası: {str(e)}"}), 400
                    flash(f'Şifre değiştirme hatası: {str(e)}', 'danger')
            else:
                if is_json_requested():
                    return jsonify({"error": "Şifreler uyuşmuyor."}), 400
                flash('Şifreler uyuşmuyor.', 'warning')
                
    try:
        res = client.table('profiles').select('*').eq('id', user_id).execute()
        
        if not res.data:
            user_name = session.get('user_name') or session.get('user_email').split('@')[0]
            create_res = client.table('profiles').insert({
                "id": user_id,
                "username": user_name,
                "updated_at": "now()"
            }).execute()
            user_profile = create_res.data[0]
        else:
            user_profile = res.data[0]
 
        if user_profile.get('avatar_url'):
            session['avatar_url'] = get_signed_avatar_url(user_profile['avatar_url'])
            user_profile['avatar_url'] = session['avatar_url']
            
        session['user_name'] = user_profile.get('username')
        try:
            session['is_admin'] = int(user_profile.get('role') or 0) == 1
        except Exception:
            session['is_admin'] = False
 
    except Exception as e:
        print(f"Profile fetch error: {e}")
        if is_json_requested():
            return jsonify({"error": "Internal Server Error", "message": str(e)}), 500
        flash('Profil bilgileri alınırken bir hata oluştu.', 'danger')
        user_profile = {}
    
    watchlist = []
    try:
        wl_res = client.table('watchlists').select('*, movies(*)').eq('user_id', user_id).order('created_at', desc=True).execute()
        if wl_res.data:
            for entry in wl_res.data:
                movie = entry.get('movies')
                if isinstance(movie, list) and movie:
                    movie = movie[0]
                if not movie:
                    continue
                watchlist.append({
                    'id': movie.get('id'),
                    'title': movie.get('title'),
                    'image_url': movie.get('image_url'),
                    'year': movie.get('year'),
                    'quality': movie.get('quality')
                })
    except Exception as e:
        print(f"Profile watchlist fetch error: {e}")
        watchlist = []
        
    return render_response('profile.html', profile=user_profile, watchlist=watchlist)
