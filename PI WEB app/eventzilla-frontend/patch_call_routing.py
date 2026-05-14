with open('/app/app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Remplacer le bloc WebRTC par une version avec routing par role
old_block = """@socketio.on('call_offer')
def _on_call_offer(data):
    to_role = data.get('to')
    emit('call_offer', data, broadcast=True, include_self=False)

@socketio.on('call_answer')
def _on_call_answer(data):
    emit('call_answer', data, broadcast=True, include_self=False)

@socketio.on('ice_candidate')
def _on_ice(data):
    emit('ice_candidate', data, broadcast=True, include_self=False)

@socketio.on('call_rejected')
def _on_rejected(data):
    emit('call_rejected', {}, broadcast=True, include_self=False)

@socketio.on('call_ended')
def _on_ended(data):
    emit('call_ended', {}, broadcast=True, include_self=False)

@socketio.on('call_busy')
def _on_busy(data):
    emit('call_busy', {}, broadcast=True, include_self=False)"""

new_block = """# Mapping role -> sid pour le routing WebRTC
_role_to_sid = {}

@socketio.on('connect')
def _on_connect_track():
    from flask import request as req
    role = req.args.get('role')
    if role:
        _role_to_sid[role] = req.sid

@socketio.on('disconnect')
def _on_disconnect_track():
    from flask import request as req
    role = req.args.get('role')
    if role and role in _role_to_sid:
        del _role_to_sid[role]

@socketio.on('call_offer')
def _on_call_offer(data):
    to_role = data.get('to')
    sid = _role_to_sid.get(to_role)
    if sid:
        emit('call_offer', data, to=sid)

@socketio.on('call_answer')
def _on_call_answer(data):
    to_role = data.get('to')
    sid = _role_to_sid.get(to_role)
    if sid:
        emit('call_answer', data, to=sid)

@socketio.on('ice_candidate')
def _on_ice(data):
    to_role = data.get('to')
    sid = _role_to_sid.get(to_role)
    if sid:
        emit('ice_candidate', data, to=sid)

@socketio.on('call_rejected')
def _on_rejected(data):
    to_role = data.get('to')
    sid = _role_to_sid.get(to_role)
    if sid:
        emit('call_rejected', {}, to=sid)

@socketio.on('call_ended')
def _on_ended(data):
    to_role = data.get('to')
    sid = _role_to_sid.get(to_role)
    if sid:
        emit('call_ended', {}, to=sid)

@socketio.on('call_busy')
def _on_busy(data):
    to_role = data.get('to')
    sid = _role_to_sid.get(to_role)
    if sid:
        emit('call_busy', {}, to=sid)"""

if old_block in content:
    content = content.replace(old_block, new_block)
    with open('/app/app.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Call routing PATCHED OK')
else:
    print('Block not found - checking...')
    if '_on_call_offer' in content:
        print('WebRTC already present but different format')
    else:
        print('No WebRTC found at all')
