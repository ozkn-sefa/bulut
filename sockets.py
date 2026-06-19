import datetime
from flask import request, session
from flask_socketio import emit, join_room

from extensions import (
    socketio, get_supabase_client, is_admin,
    add_admin_to_pool, remove_admin_from_pool, get_admin_count, get_random_admin,
    add_user_to_party, remove_user_from_party
)

@socketio.on('join')
def on_join(data):
    room = data.get('room')
    if room:
        join_room(room)
        sid = request.sid

        if room == 'admin_room':
            try:
                add_admin_to_pool(sid)
                socketio.emit('admins_count', {'count': get_admin_count()})
            except Exception:
                pass

        if room != 'admin_room':
            ts = datetime.datetime.now(datetime.UTC).isoformat()
            emit('new_admin_message', {
                'message': '🔔 Kullanıcı canlı desteğe aktarıldı, yardımınızı bekliyor.',
                'user_room': room,
                'timestamp': ts
            }, room='admin_room')

            if get_admin_count() == 0:
                emit('admin_reply_to_user', {
                    'reply': 'Şu anda tüm temsilciler meşgul veya çevrimdışı. Lütfen daha sonra tekrar deneyin veya mesaj bırakın.',
                    'timestamp': ts
                }, room=room)
            else:
                try:
                    admin_sid = get_random_admin()
                    if admin_sid:
                        emit('assign_user', {'user_room': room, 'timestamp': ts}, room=admin_sid)
                except Exception:
                    pass

@socketio.on('user_live_message')
def handle_user_live_message(data):
    user_msg = data.get('message')
    room = data.get('room')
    if user_msg and room:
        ts = datetime.datetime.now(datetime.UTC).isoformat()
        emit('new_admin_message', {'message': user_msg, 'user_room': room, 'timestamp': ts}, room='admin_room')
        
        try:
            client = get_supabase_client()
            user_id = session.get('user')
            
            insert_data = {
                "user_message": user_msg,
                "session_id": room,
                "sender_type": "user"
            }
            if user_id:
                insert_data["user_id"] = user_id
                
            client.table('chat_logs').insert(insert_data).execute()
        except Exception as e:
            print("Canlı destek log hatası:", e)


@socketio.on('typing')
def handle_user_typing(data):
    room = data.get('room')
    if not room:
        return
    try:
        socketio.emit('user_typing', {'room': room}, room='admin_room')
    except Exception:
        pass


@socketio.on('stop_typing')
def handle_user_stop_typing(data):
    room = data.get('room')
    if not room:
        return
    try:
        socketio.emit('user_stop_typing', {'room': room}, room='admin_room')
    except Exception:
        pass

@socketio.on('admin_live_reply')
def handle_admin_live_reply(data):
    reply_msg = data.get('message')
    target_room = data.get('target_room')
    if reply_msg and target_room:
        ts = datetime.datetime.now(datetime.UTC).isoformat()
        emit('admin_reply_to_user', {'reply': reply_msg, 'timestamp': ts, 'session_id': target_room}, room=target_room)
        
        try:
            client = get_supabase_client()
            client.table('chat_logs').insert({
                "bot_response": reply_msg,
                "session_id": target_room,
                "sender_type": "admin"
            }).execute()
        except Exception as e:
            print("Canlı destek log hatası (Admin):", e)

@socketio.on('admin_connect')
def handle_admin_connect():
    join_room('admin_room')
    try:
        sid = request.sid
        add_admin_to_pool(sid)
        socketio.emit('admins_count', {'count': get_admin_count()})
    except Exception:
        pass


@socketio.on('disconnect')
def handle_disconnect():
    sid = request.sid
    # 1. Canlı Destek / Admin disconnect logic
    try:
        remove_admin_from_pool(sid)
        socketio.emit('admins_count', {'count': get_admin_count()})
    except Exception as e:
        print("Admin/Chat disconnect error:", e)
        
    # 2. Watch Party (Birlikte İzle) disconnect logic
    try:
        party_id = remove_user_from_party(sid)
        if party_id:
            user_name = session.get('user_name', 'Bir arkadaş')
            # Odayı terk eden kişinin ayrıldığını diğer oda üyelerine duyur
            socketio.emit('member_left', {'user_name': user_name}, room=party_id)
    except Exception as e:
        print("Watch party disconnect error:", e)
    
# ==========================================
# WATCH PARTY (BİRLİKTE İZLE) SOCKET.IO OLAYLARI
# ==========================================

@socketio.on('join_watch_party')
def on_join_watch_party(data):
    party_id = data.get('party_id')
    user_name = session.get('user_name', 'Bir arkadaş')
    avatar_url = session.get('avatar_url') or ''
    
    if party_id:
        join_room(party_id)
        # Store user's room mapping for disconnect handling
        add_user_to_party(request.sid, party_id)
        # Odaya katılan kişinin varlığını duyur (kendisi dahil herkese)
        emit('announce_presence', {
            'user_name': user_name,
            'avatar_url': avatar_url
        }, room=party_id)

@socketio.on('respond_presence')
def on_respond_presence(data):
    party_id = data.get('party_id')
    user_name = data.get('user_name')
    avatar_url = data.get('avatar_url')
    
    if party_id:
        # Varlık bildirimine cevap olarak kendi bilgimizi duyur (kendimiz hariç herkese)
        emit('announce_presence', {
            'user_name': user_name,
            'avatar_url': avatar_url
        }, room=party_id, include_self=False)

@socketio.on('party_play')
def on_party_play(data):
    party_id = data.get('party_id')
    current_time = data.get('time', 0)
    emit('sync_play', {'time': current_time}, room=party_id, include_self=False)

@socketio.on('party_pause')
def on_party_pause(data):
    party_id = data.get('party_id')
    current_time = data.get('time', 0)
    emit('sync_pause', {'time': current_time}, room=party_id, include_self=False)

@socketio.on('party_seek')
def on_party_seek(data):
    party_id = data.get('party_id')
    current_time = data.get('time', 0)
    emit('sync_seek', {'time': current_time}, room=party_id, include_self=False)

@socketio.on('party_sync')
def on_party_sync(data):
    party_id = data.get('party_id')
    current_time = data.get('time', 0)
    emit('sync_check', {'time': current_time}, room=party_id, include_self=False)