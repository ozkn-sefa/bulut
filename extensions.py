import os
import time
import json
import uuid
import datetime
import threading
from collections import OrderedDict
from functools import wraps

from flask import session, jsonify, redirect, url_for, render_template, g, has_request_context
from supabase import create_client, Client
from dotenv import load_dotenv
from google.cloud import dialogflow_v2 as dialogflow
from flask_socketio import SocketIO
import redis
import sentry_sdk
from sentry_sdk.integrations.flask import FlaskIntegration
import boto3
from botocore.config import Config

# Load environment variables
load_dotenv()

# --- OBSERVABILITY: SENTRY HATA İZLEME SİSTEMİ ---
sentry_sdk.init(
    dsn=os.getenv('SENTRY_DSN'), 
    integrations=[FlaskIntegration()],
    traces_sample_rate=1.0,
    profiles_sample_rate=1.0,
)

# --- CLOUDFLARE R2 ENTEGRASYONU ---
R2_ACCOUNT_ID = os.getenv('R2_ACCOUNT_ID')
R2_ACCESS_KEY_ID = os.getenv('R2_ACCESS_KEY_ID')
R2_SECRET_ACCESS_KEY = os.getenv('R2_SECRET_ACCESS_KEY')
R2_BUCKET_NAME = os.getenv('R2_BUCKET_NAME', 'bulut')

r2_client = None
if R2_ACCOUNT_ID and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY:
    try:
        r2_client = boto3.client(
            service_name='s3',
            endpoint_url=f'https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com',
            aws_access_key_id=R2_ACCESS_KEY_ID,
            aws_secret_access_key=R2_SECRET_ACCESS_KEY,
            region_name='auto',
            config=Config(signature_version='s3v4')
        )
        print("Cloudflare R2 client successfully initialized.")
    except Exception as e:
        print(f"Error initializing Cloudflare R2 client: {e}")
else:
    print("Warning: Cloudflare R2 environment variables are missing.")

# --- GOOGLE DIALOGFLOW AYARLARI ---
if os.path.exists("/etc/secrets/key.json"):
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "/etc/secrets/key.json"
elif os.path.exists("etc/secrets/key.json"):
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "etc/secrets/key.json"
else:
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "key.json"
DIALOGFLOW_PROJECT_ID = "filmasistan-idnl" 

# --- SUPABASE CONFIGURATION ---
SUPABASE_URL = os.getenv('SUPABASE_URL')
SUPABASE_KEY = os.getenv('SUPABASE_KEY')
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# --- PROFESYONEL BULUT REDIS (DISTRIBUTED CACHE) BAĞLANTISI ---
REDIS_URL = os.getenv('REDIS_URL')
redis_client = None
if REDIS_URL:
    try:
        redis_client = redis.from_url(REDIS_URL, decode_responses=True, ssl_cert_reqs=None)
        print("Bulut Redis (Upstash) bağlantısı BAŞARILI!")
    except Exception as e:
        print(f"Redis Bağlantı Hatası: {e}")

# --- SOCKETIO INSTANCE ---
socketio = SocketIO()

# --- CACHE MANAGEMENT & LRU CACHES ---
local_memory_cache = {}
user_clients_cache = OrderedDict()      
movie_drive_id_cache = OrderedDict()    
playlist_cache = OrderedDict()          
verified_tokens_cache = OrderedDict()
avatar_url_cache = OrderedDict()
stream_tokens = OrderedDict()

homepage_movies_cache = {
    "movies": None,
    "categories": None,
    "expires_at": 0
}

categories_cache = {
    "data": None,
    "expires_at": 0
}

cache_lock = threading.Lock()

def enforce_cache_limits():
    """RAM'deki sözlükleri limitler dahilinde tutar, en az kullanılanları (LRU) kilit mekanizmasıyla siler."""
    limit = 1000
    with cache_lock:
        caches = [user_clients_cache, movie_drive_id_cache, playlist_cache, verified_tokens_cache, avatar_url_cache, stream_tokens]
        for cache_dict in caches:
            while len(cache_dict) > limit:
                try:
                    cache_dict.popitem(last=False)
                except KeyError:
                    break

def cache_set(key, value, expiry=3600):
    if redis_client:
        redis_client.setex(key, expiry, json.dumps(value))
    else:
        local_memory_cache[key] = {"val": value, "exp": time.time() + expiry}

def cache_get(key):
    if redis_client:
        data = redis_client.get(key)
        return json.loads(data) if data else None
    else:
        cached = local_memory_cache.get(key)
        if cached and time.time() < cached["exp"]:
            return cached["val"]
        return None

def get_supabase_client():
    if 'supabase_client' not in g:
        token = session.get('access_token')
        if not token:
            g.supabase_client = supabase
        else:
            if token not in user_clients_cache:
                try:
                    client = create_client(SUPABASE_URL, SUPABASE_KEY)
                    client.postgrest.headers["Authorization"] = f"Bearer {token}"
                    client.storage.session.headers["Authorization"] = f"Bearer {token}"
                    client.storage._headers["Authorization"] = f"Bearer {token}"
                    user_clients_cache[token] = client
                except Exception as e:
                    print(f"Error attaching auth token to dynamic client: {e}")
                    g.supabase_client = supabase
                    return g.supabase_client
            g.supabase_client = user_clients_cache[token]
    return g.supabase_client

AVATAR_EXPIRY = 3600 

def get_signed_avatar_url(avatar_path):
    if not avatar_path:
        return None
    
    now = time.time()
    if avatar_path in avatar_url_cache:
        cached_url, expires_at = avatar_url_cache[avatar_path]
        if now < expires_at - 300:  
            return cached_url
            
    try:
        client = get_supabase_client()
        res = client.storage.from_('avatars').create_signed_url(avatar_path, AVATAR_EXPIRY)
        signed_url = res.get('signedURL')
        if signed_url:
            avatar_url_cache[avatar_path] = (signed_url, now + AVATAR_EXPIRY)
        return signed_url
    except Exception as e:
        print(f"Error generating signed URL: {e}")
        return None

def generate_stream_token(user_id):
    token = uuid.uuid4().hex
    expires = datetime.datetime.now() + datetime.timedelta(hours=24)
    stream_tokens[token] = {
        "user": user_id,
        "expires": expires
    }
    return token

def is_json_requested():
    return False

def render_response(template_name, **context):
    return render_template(template_name, **context)

def login_required_hybrid(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            if is_json_requested():
                return jsonify({"error": "Unauthorized", "message": "Lütfen giriş yapın."}), 401
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def is_admin():
    """Return True if current session user is admin. DB yükünü önlemek için Session kullanır."""
    if 'user' not in session:
        return False
    return session.get('is_admin', False)

def detect_intent(text, user_session_id):
    session_client = dialogflow.SessionsClient()
    df_session = session_client.session_path(DIALOGFLOW_PROJECT_ID, user_session_id)
    
    text_input = dialogflow.TextInput(text=text, language_code="tr")
    query_input = dialogflow.QueryInput(text=text_input)
    
    response = session_client.detect_intent(
        request={"session": df_session, "query_input": query_input}
    )
    return response.query_result

def log_event(event_type, message, level="info"):
    try:
        user_name = session.get('user_name', 'Sistem') if has_request_context() else 'Sistem'
        print(f"[{level.upper()}] {event_type}: {message} (Kullanıcı: {user_name})")
        log_entry = {
            "event_type": event_type,
            "message": message,
            "level": level,
            "user_name": user_name
        }
        supabase.table('system_logs').insert(log_entry).execute()
        if level == "critical":
            socketio.emit('admin_alert', {
                'title': 'KRİTİK SİSTEM HATASI',
                'msg': message,
                'type': 'danger'
            }, namespace='/')
    except Exception as e:
        print(f"Loglama Hatası: {e}")

# Canlı Destek Adminlerini Redis'te tutan mantık (Eğer Redis çökerse veya yoksa RAM'e düşer)
fallback_admins_list = []
fallback_admin_rr_index = 0

def add_admin_to_pool(sid):
    if redis_client:
        redis_client.sadd('active_admins_set', sid)
    else:
        if sid not in fallback_admins_list: fallback_admins_list.append(sid)

def remove_admin_from_pool(sid):
    if redis_client:
        redis_client.srem('active_admins_set', sid)
    else:
        if sid in fallback_admins_list: fallback_admins_list.remove(sid)

def get_admin_count():
    if redis_client:
        return redis_client.scard('active_admins_set')
    return len(fallback_admins_list)

def get_random_admin():
    if redis_client:
        admin_sid = redis_client.srandmember('active_admins_set')
        return admin_sid if admin_sid else None
    else:
        global fallback_admin_rr_index
        if not fallback_admins_list: return None
        sid = fallback_admins_list[fallback_admin_rr_index % len(fallback_admins_list)]
        fallback_admin_rr_index = (fallback_admin_rr_index + 1) % len(fallback_admins_list)
        return sid

# Watch Party rooms tracking (Redis mapping or fallback dictionary)
fallback_party_users = {}

def add_user_to_party(sid, party_id):
    if redis_client:
        try:
            redis_client.setex(f"watch_party_user:{sid}", 86400, party_id)
        except Exception as e:
            print("Redis watch party join error:", e)
            fallback_party_users[sid] = party_id
    else:
        fallback_party_users[sid] = party_id

def remove_user_from_party(sid):
    if redis_client:
        try:
            party_id = redis_client.get(f"watch_party_user:{sid}")
            if party_id:
                redis_client.delete(f"watch_party_user:{sid}")
                return party_id
        except Exception as e:
            print("Redis watch party leave error:", e)
    return fallback_party_users.pop(sid, None)
