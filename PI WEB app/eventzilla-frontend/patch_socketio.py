import re

with open('/app/app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Import
if 'flask_socketio' not in content:
    content = content.replace(
        'from flask_cors import CORS',
        'from flask_cors import CORS\nfrom flask_socketio import SocketIO, emit'
    )

# 2. SocketIO init + chat routes
socketio_block = '''
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading", logger=False, engineio_logger=False)

# ── Chat temps reel ──────────────────────────────────────────
_online = {}

@socketio.on("connect")
def _on_connect():
    pass

@socketio.on("disconnect")
def _on_disconnect():
    from flask import request as req
    role = req.args.get("role")
    if role in _online:
        del _online[role]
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
    if role in _online:
        del _online[role]
        emit("online_users", list(_online.values()), broadcast=True)

@socketio.on("send_message")
def _on_message(msg):
    emit("receive_message", msg, broadcast=True, include_self=False)
'''

if 'socketio = SocketIO' not in content:
    content = content.replace(
        'CORS(app, resources={r"/*": {"origins": "*"}})',
        'CORS(app, resources={r"/*": {"origins": "*"}})' + socketio_block
    )

# 3. Remplacer app.run par socketio.run
content = content.replace(
    'app.run(host="0.0.0.0", port=5000, debug=False)',
    'socketio.run(app, host="0.0.0.0", port=5000, debug=False, allow_unsafe_werkzeug=True)'
)

with open('/app/app.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("PATCH OK")
