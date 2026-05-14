import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';
import { io, Socket } from 'socket.io-client';
import { AuthService } from './auth.service';
import { UserChatService } from './user-chat.service';

export type CallState = 'idle' | 'calling' | 'receiving' | 'in-call';

export interface CallInfo {
  from: string;
  fromName: string;
  to: string;
}

@Injectable({ providedIn: 'root' })
export class WebrtcCallService {
  private socket!: Socket;
  private pc: RTCPeerConnection | null = null;
  private localStream: MediaStream | null = null;
  private remoteAudio = new Audio();

  private _state = new BehaviorSubject<CallState>('idle');
  state$ = this._state.asObservable();

  private _callInfo = new BehaviorSubject<CallInfo | null>(null);
  callInfo$ = this._callInfo.asObservable();

  private _callDuration = new BehaviorSubject<number>(0);
  callDuration$ = this._callDuration.asObservable();
  private durationInterval: any;

  private currentUser: any = null;

  constructor(private auth: AuthService, private chatService: UserChatService) {}

  // ── Connexion au socket (partagé avec le chat) ────────
  connectSocket(socket: Socket) {
    this.socket = socket;
    this.currentUser = this.auth.getUser();
    this.requestNotificationPermission();
    this.setupSignaling();
    console.log('[WebRTC] Socket connecté, signaling prêt');
  }

  private requestNotificationPermission() {
    if ('Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission();
    }
  }

  private showBrowserNotif(title: string, body: string, onClick?: () => void) {
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    const notif = new Notification(title, {
      body,
      icon: '/favicon.ico',
      badge: '/favicon.ico',
      tag: 'eventzilla-call',
      requireInteraction: true   // reste visible jusqu'à interaction
    });
    if (onClick) notif.onclick = () => { onClick(); notif.close(); window.focus(); };
    return notif;
  }

  private setupSignaling() {
    // Appel entrant
    this.socket.on('call_offer', async (data: { from: string; fromName: string; offer: RTCSessionDescriptionInit }) => {
      if (this._state.value !== 'idle') {
        this.socket.emit('call_busy', { to: data.from });
        return;
      }
      this._callInfo.next({ from: data.from, fromName: data.fromName, to: this.currentUser.role });
      this._state.next('receiving');
      (this as any)._pendingOffer = data.offer;

      // Notification système — appel entrant
      this.showBrowserNotif(
        `📞 Appel entrant`,
        `${data.fromName} vous appelle`,
        () => this.acceptCall()
      );
    });

    // Appel accepté
    this.socket.on('call_answer', async (data: { answer: RTCSessionDescriptionInit }) => {
      if (this.pc) {
        await this.pc.setRemoteDescription(new RTCSessionDescription(data.answer));
      }
    });

    // ICE candidate
    this.socket.on('ice_candidate', async (data: { candidate: RTCIceCandidateInit }) => {
      if (this.pc) {
        try { await this.pc.addIceCandidate(new RTCIceCandidate(data.candidate)); } catch {}
      }
    });

    // Appel refusé
    this.socket.on('call_rejected', () => {
      // Notification appel refusé
      this.showBrowserNotif('📵 Appel refusé', 'Votre correspondant est occupé ou a refusé l\'appel');
      this.cleanup();
      this._state.next('idle');
    });

    // Appel terminé par l'autre
    this.socket.on('call_ended', () => {
      this.endCall();
    });

    // Occupé
    this.socket.on('call_busy', () => {
      this.showBrowserNotif('📵 Ligne occupée', 'Votre correspondant est déjà en communication');
      this._state.next('idle');
      this._callInfo.next(null);
    });
  }

  // ── Initier un appel ──────────────────────────────────
  async startCall(toRole: string, toName: string) {
    if (this._state.value !== 'idle') return;
    this._callInfo.next({ from: this.currentUser.role, fromName: this.currentUser.name, to: toRole });
    this._state.next('calling');

    try {
      this.localStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      this.pc = this.createPeerConnection(toRole);
      this.localStream.getTracks().forEach(t => this.pc!.addTrack(t, this.localStream!));

      const offer = await this.pc.createOffer();
      await this.pc.setLocalDescription(offer);

      this.socket.emit('call_offer', {
        to: toRole,
        from: this.currentUser.role,
        fromName: this.currentUser.name,
        offer
      });
    } catch {
      this._state.next('idle');
      this._callInfo.next(null);
    }
  }

  // ── Accepter un appel ─────────────────────────────────
  async acceptCall() {
    const pendingOffer = (this as any)._pendingOffer;
    const info = this._callInfo.value;
    if (!pendingOffer || !info) return;

    try {
      this.localStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      this.pc = this.createPeerConnection(info.from);
      this.localStream.getTracks().forEach(t => this.pc!.addTrack(t, this.localStream!));

      await this.pc.setRemoteDescription(new RTCSessionDescription(pendingOffer));
      const answer = await this.pc.createAnswer();
      await this.pc.setLocalDescription(answer);

      this.socket.emit('call_answer', { to: info.from, answer });
      this._state.next('in-call');
      this.startTimer();
    } catch {
      this.rejectCall();
    }
  }

  // ── Refuser un appel ──────────────────────────────────
  rejectCall() {
    const info = this._callInfo.value;
    if (info) {
      this.socket.emit('call_rejected', { to: info.from });
      // Enregistre appel manqué dans la conversation
      this.chatService.addMissedCall(info.from);
    }
    this._state.next('idle');
    this._callInfo.next(null);
  }

  // ── Terminer un appel ─────────────────────────────────
  endCall() {
    const info = this._callInfo.value;
    const duration = this._callDuration.value;
    const wasInCall = this._state.value === 'in-call';

    if (info && wasInCall) {
      const target = info.from === this.currentUser.role ? info.to : info.from;
      this.socket.emit('call_ended', { to: target });

      // Ajoute un message dans la conversation
      const durationStr = this.formatDuration(duration);
      const remoteRole = target;
      this.chatService.addCallRecord(remoteRole, durationStr);
    }

    this.cleanup();
  }

  private cleanup() {
    clearInterval(this.durationInterval);
    this._callDuration.next(0);
    this.pc?.close();
    this.pc = null;
    this.localStream?.getTracks().forEach(t => t.stop());
    this.localStream = null;
    this.remoteAudio.srcObject = null;
    this._state.next('idle');
    this._callInfo.next(null);
  }

  private createPeerConnection(remoteRole: string): RTCPeerConnection {
    const pc = new RTCPeerConnection({
      iceServers: [
        { urls: 'stun:stun.l.google.com:19302' },
        { urls: 'stun:stun1.l.google.com:19302' }
      ]
    });

    pc.onicecandidate = (e) => {
      if (e.candidate) {
        this.socket.emit('ice_candidate', { to: remoteRole, candidate: e.candidate });
      }
    };

    pc.ontrack = (e) => {
      this.remoteAudio.srcObject = e.streams[0];
      this.remoteAudio.play().catch(() => {});
      if (this._state.value === 'calling') {
        this._state.next('in-call');
        this.startTimer();
      }
    };

    pc.onconnectionstatechange = () => {
      if (pc.connectionState === 'disconnected' || pc.connectionState === 'failed') {
        this.endCall();
      }
    };

    return pc;
  }

  private startTimer() {
    this._callDuration.next(0);
    this.durationInterval = setInterval(() => {
      this._callDuration.next(this._callDuration.value + 1);
    }, 1000);
  }

  formatDuration(s: number): string {
    const m = Math.floor(s / 60);
    const sec = s % 60;
    return `${m.toString().padStart(2, '0')}:${sec.toString().padStart(2, '0')}`;
  }

  get isMuted(): boolean { return this.localStream?.getAudioTracks()[0]?.enabled === false; }

  toggleMute() {
    if (this.localStream) {
      const track = this.localStream.getAudioTracks()[0];
      if (track) track.enabled = !track.enabled;
    }
  }
}
