with open('/app/app.py', 'r', encoding='utf-8') as f:
    content = f.read()

call_block = '''
# ── Mapping role -> sid pour WebRTC ──────────────────────────────────────────
_role_to_sid = {}

@socketio.on('connect')
def _track_connect():
    from flask import request as req
    role = req.args.get('role')
    if role:
        _role_to_sid[role] = req.sid

@socketio.on('disconnect')
def _track_disconnect():
    from flask import request as req
    role = req.args.get('role')
    if role and role in _role_to_sid:
        del _role_to_sid[role]

@socketio.on('call_offer')
def _call_offer(data):
    sid = _role_to_sid.get(data.get('to'))
    if sid:
        emit('call_offer', data, to=sid)

@socketio.on('call_answer')
def _call_answer(data):
    sid = _role_to_sid.get(data.get('to'))
    if sid:
        emit('call_answer', data, to=sid)

@socketio.on('ice_candidate')
def _ice_candidate(data):
    sid = _role_to_sid.get(data.get('to'))
    if sid:
        emit('ice_candidate', data, to=sid)

@socketio.on('call_rejected')
def _call_rejected(data):
    sid = _role_to_sid.get(data.get('to'))
    if sid:
        emit('call_rejected', {}, to=sid)

@socketio.on('call_ended')
def _call_ended(data):
    sid = _role_to_sid.get(data.get('to'))
    if sid:
        emit('call_ended', {}, to=sid)

@socketio.on('call_busy')
def _call_busy(data):
    sid = _role_to_sid.get(data.get('to'))
    if sid:
        emit('call_busy', {}, to=sid)

'''

# Insérer avant socketio.run
marker = "if __name__"
if '_call_offer' not in content:
    content = content.replace(marker, call_block + marker)
    with open('/app/app.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Call events ADDED OK')
else:
    print('Already present')
