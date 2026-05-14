with open('/app/app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# ── 1. Import flask_socketio ──────────────────────────────────────────────────
if 'flask_socketio' not in content:
    content = content.replace(
        'from flask_cors import CORS',
        'from flask_cors import CORS\nfrom flask_socketio import SocketIO, emit'
    )

# ── 2. SocketIO init + chat + call routes ─────────────────────────────────────
socketio_block = '''
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading",
                    logger=False, engineio_logger=False, allow_upgrades=False)

# ── Mapping role -> sid ───────────────────────────────────────────────────────
_online = {}
_role_to_sid = {}

@socketio.on("connect")
def _on_connect():
    from flask import request as req
    role = req.args.get("role")
    if role:
        _role_to_sid[role] = req.sid

@socketio.on("disconnect")
def _on_disconnect():
    from flask import request as req
    role = req.args.get("role")
    if role:
        _online.pop(role, None)
        _role_to_sid.pop(role, None)
        emit("online_users", list(_online.values()), broadcast=True)

@socketio.on("user_join")
def _on_join(data):
    role = data.get("role")
    name = data.get("name")
    if role:
        _online[role] = {"role": role, "name": name}
        emit("online_users", list(_online.values()), broadcast=True)

@socketio.on("user_leave")
def _on_leave(data):
    role = data.get("role")
    if role:
        _online.pop(role, None)
        emit("online_users", list(_online.values()), broadcast=True)

@socketio.on("send_message")
def _on_message(msg):
    emit("receive_message", msg, broadcast=True, include_self=False)

# ── WebRTC signaling ──────────────────────────────────────────────────────────
@socketio.on("call_offer")
def _call_offer(data):
    sid = _role_to_sid.get(data.get("to"))
    if sid:
        emit("call_offer", data, to=sid)

@socketio.on("call_answer")
def _call_answer(data):
    sid = _role_to_sid.get(data.get("to"))
    if sid:
        emit("call_answer", data, to=sid)

@socketio.on("ice_candidate")
def _ice_candidate(data):
    sid = _role_to_sid.get(data.get("to"))
    if sid:
        emit("ice_candidate", data, to=sid)

@socketio.on("call_rejected")
def _call_rejected(data):
    sid = _role_to_sid.get(data.get("to"))
    if sid:
        emit("call_rejected", {}, to=sid)

@socketio.on("call_ended")
def _call_ended(data):
    sid = _role_to_sid.get(data.get("to"))
    if sid:
        emit("call_ended", {}, to=sid)

@socketio.on("call_busy")
def _call_busy(data):
    sid = _role_to_sid.get(data.get("to"))
    if sid:
        emit("call_busy", {}, to=sid)

'''

if 'socketio = SocketIO' not in content:
    content = content.replace(
        'CORS(app, resources={r"/*": {"origins": "*"}})',
        'CORS(app, resources={r"/*": {"origins": "*"}})' + socketio_block
    )

# ── 3. Remplacer app.run par socketio.run ─────────────────────────────────────
content = content.replace(
    'app.run(host="0.0.0.0", port=5000, debug=False)',
    'socketio.run(app, host="0.0.0.0", port=5000, debug=False, allow_unsafe_werkzeug=True)'
)

with open('/app/app.py', 'w', encoding='utf-8') as f:
    f.write(content)

# Vérification
c = open('/app/app.py').read()
print("flask_socketio:", 'flask_socketio' in c)
print("socketio init:", 'socketio = SocketIO' in c)
print("user_join:", 'user_join' in c)
print("call_offer:", 'call_offer' in c)
print("socketio.run:", 'socketio.run' in c)
print("PATCH COMPLETE")
