import eventlet
eventlet.monkey_patch()

import os
from flask import Flask

# Import extensions and initialize shared components
from extensions import socketio

# Import route handlers
from routes import auth, movies, admin, chat, telegram

# Import sockets to trigger Socket.IO event registrations
import sockets

app = Flask(__name__, 
            template_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates'),
            static_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static'))

# --- SECURITY ---
app.secret_key = os.getenv('SECRET_KEY')
if not app.secret_key:
    raise ValueError("KRİTİK HATA: SECRET_KEY bulunamadı! Lütfen .env dosyanızı kontrol edin. Güvenlik sebebiyle sistem durduruldu.")

# --- MULTI-WORKER SOCKET.IO INITIALIZATION ---
socketio_kwargs = {
    "cors_allowed_origins": "*",
    "async_mode": "eventlet"
}
redis_url_env = os.getenv('REDIS_URL')
if redis_url_env:
    socketio_kwargs["message_queue"] = redis_url_env

socketio.init_app(app, **socketio_kwargs)

# --- GLOBAL BEFORE REQUEST HOOKS ---
app.before_request(auth.refresh_supabase_session_if_needed)
app.before_request(auth.handle_mobile_auth)

# --- ROUTING TABLE ---

# Authentication Routes
app.add_url_rule('/signup', view_func=auth.signup, methods=['GET', 'POST'])
app.add_url_rule('/login', view_func=auth.login, methods=['GET', 'POST'])
app.add_url_rule('/logout', view_func=auth.logout)
app.add_url_rule('/reset-password', view_func=auth.reset_password, methods=['GET', 'POST'])
app.add_url_rule('/profile', view_func=auth.profile, methods=['GET', 'POST'])

# Movies & Catalog Routes
app.add_url_rule('/', view_func=movies.index)
app.add_url_rule('/stream/<movie_id>/<path:filename>', view_func=movies.stream_r2_file)
app.add_url_rule('/watch/<movie_id>', view_func=movies.watch)
app.add_url_rule('/api/movie/<movie_id>/interact', view_func=movies.interact, methods=['POST'])
app.add_url_rule('/api/movie/<movie_id>/comment', view_func=movies.add_comment, methods=['POST'])
app.add_url_rule('/api/movie/<movie_id>/watchlist', view_func=movies.movie_watchlist, methods=['GET', 'POST'])
app.add_url_rule('/api/user/watchlist', view_func=movies.user_watchlist, methods=['GET'])
app.add_url_rule('/api/movie/<movie_id>/watch-history', view_func=movies.movie_watch_history, methods=['GET', 'POST'])

# Chat & Support Routes
app.add_url_rule('/api/chat', view_func=chat.chat, methods=['POST'])
app.add_url_rule('/api/chat/feedback', view_func=chat.chat_feedback, methods=['POST'])
app.add_url_rule('/api/chat/session', view_func=chat.get_chat_session, methods=['GET'])
app.add_url_rule('/api/chat/session/start', view_func=chat.start_chat_session, methods=['POST'])
app.add_url_rule('/api/chat/session/close', view_func=chat.close_chat_session, methods=['POST'])
app.add_url_rule('/api/admin/chat/sessions', view_func=chat.get_admin_chat_sessions, methods=['GET'])
app.add_url_rule('/api/admin/chat/history/<session_id>', view_func=chat.get_admin_chat_history, methods=['GET'])

# Admin Dashboard & Analytics Routes
app.add_url_rule('/admin', view_func=admin.admin_panel)
app.add_url_rule('/admin/analytics', view_func=admin.admin_analytics)
app.add_url_rule('/admin/movies', view_func=admin.admin_movies)
app.add_url_rule('/api/admin/upload-r2-file', view_func=admin.upload_r2_file, methods=['POST'])
app.add_url_rule('/api/admin/movies/add', view_func=admin.api_admin_add_movie, methods=['POST'])
app.add_url_rule('/api/admin/movies/update/<movie_id>', view_func=admin.api_admin_update_movie, methods=['POST'])
app.add_url_rule('/api/admin/movies/delete/<movie_id>', view_func=admin.api_admin_delete_movie, methods=['DELETE'])
app.add_url_rule('/api/admin/analytics/top-liked', view_func=admin.api_admin_top_liked)
app.add_url_rule('/api/admin/analytics/top-genres', view_func=admin.api_admin_top_genres)
app.add_url_rule('/api/admin/analytics/active-users', view_func=admin.api_admin_active_users)

# Telegram Webhook Route
app.add_url_rule('/api/telegram/webhook', view_func=telegram.telegram_webhook, methods=['POST'])

if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    default_debug = "False" if "PORT" in os.environ else "True"
    debug_mode = os.environ.get("FLASK_DEBUG", default_debug).lower() in ("true", "1", "t")
    socketio.run(app, debug=debug_mode, host='0.0.0.0', port=port)