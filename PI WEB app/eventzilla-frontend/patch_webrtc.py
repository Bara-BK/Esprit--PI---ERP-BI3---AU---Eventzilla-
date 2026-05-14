with open('/app/app.py', 'r', encoding='utf-8') as f:
    content = f.read()

if '_on_call_offer' in content:
    print('Already patched')
else:
    webrtc = '''
@socketio.on('call_offer')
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
    emit('call_busy', {}, broadcast=True, include_self=False)

'''
    marker = "@socketio.on('send_message')"
    content = content.replace(marker, webrtc + marker)
    with open('/app/app.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('WebRTC PATCH OK')
