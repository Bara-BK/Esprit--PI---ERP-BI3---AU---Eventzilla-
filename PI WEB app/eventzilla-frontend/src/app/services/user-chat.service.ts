import { Injectable, OnDestroy } from '@angular/core';
import { BehaviorSubject } from 'rxjs';
import { io, Socket } from 'socket.io-client';
import { AuthService } from './auth.service';

export interface UserChatMessage {
  id: string;
  from: string;
  fromName: string;
  to: string | 'all';
  text: string;
  time: string;
  read: boolean;
  type?: 'text' | 'audio' | 'call';
  audioUrl?: string;
  audioDuration?: number;
  callDuration?: string;
}

export interface OnlineUser {
  role: string;
  name: string;
}

const ROLE_COLORS: Record<string, string> = {
  qualite:   '#6366f1',
  finance:   '#10b981',
  produit:   '#f59e0b',
  marketing: '#ec4899',
};

const ROLE_LABELS: Record<string, string> = {
  qualite:   'Qualité',
  finance:   'Finance',
  produit:   'Produit',
  marketing: 'Marketing',
};

@Injectable({ providedIn: 'root' })
export class UserChatService implements OnDestroy {
  socket!: Socket;   // public pour partage avec WebRTC
  private readonly STORAGE_KEY = 'ez-chat-messages';

  private _messages = new BehaviorSubject<UserChatMessage[]>(this.loadMessages());
  messages$ = this._messages.asObservable();

  private _onlineUsers = new BehaviorSubject<OnlineUser[]>([]);
  onlineUsers$ = this._onlineUsers.asObservable();

  private _connected = new BehaviorSubject<boolean>(false);
  connected$ = this._connected.asObservable();

  private currentUser: any = null;
  private socketReadyCallbacks: ((socket: Socket) => void)[] = [];

  constructor(private auth: AuthService) {}

  // ── Callback quand le socket est prêt ─────────────────
  onSocketReady(cb: (socket: Socket) => void) {
    if (this.socket?.connected) {
      cb(this.socket);
    } else {
      this.socketReadyCallbacks.push(cb);
    }
  }

  // ── Connexion ─────────────────────────────────────────
  connect() {
    this.currentUser = this.auth.getUser();
    if (!this.currentUser || this.socket?.connected) return;

    this.socket = io('http://localhost:5000', {
      transports: ['polling'],
      query: {
        role: this.currentUser.role,
        name: this.currentUser.name
      },
      withCredentials: false
    });

    this.socket.on('connect', () => {
      this._connected.next(true);
      this.socket.emit('user_join', {
        role: this.currentUser.role,
        name: this.currentUser.name
      });
      // Notifie les callbacks en attente (WebRTC)
      this.socketReadyCallbacks.forEach(cb => cb(this.socket));
      this.socketReadyCallbacks = [];
    });

    this.socket.on('disconnect', () => {
      this._connected.next(false);
    });

    this.socket.on('online_users', (users: OnlineUser[]) => {
      this._onlineUsers.next(users.filter(u => u.role !== this.currentUser.role));
    });

    this.socket.on('receive_message', (msg: UserChatMessage) => {
      const updated = [...this._messages.value, { ...msg, read: false }].slice(-200);
      this._messages.next(updated);
      this.saveMessages(updated);
    });

    this.socket.on('connect_error', () => {
      this._connected.next(false);
    });
  }

  disconnect() {
    if (this.socket) {
      this.socket.emit('user_leave', { role: this.currentUser?.role });
      this.socket.disconnect();
      this._connected.next(false);
    }
  }

  // ── Envoyer un message texte ──────────────────────────
  sendMessage(text: string, to: string = 'all') {
    if (!text.trim() || !this.socket?.connected) return;
    const msg: UserChatMessage = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      from: this.currentUser.role,
      fromName: this.currentUser.name,
      to,
      text: text.trim(),
      type: 'text',
      time: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }),
      read: true
    };
    this.socket.emit('send_message', msg);
    const updated = [...this._messages.value, msg].slice(-200);
    this._messages.next(updated);
    this.saveMessages(updated);
  }

  // ── Enregistrer un appel terminé ──────────────────────
  addCallRecord(withRole: string, duration: string) {
    const me = this.currentUser;
    if (!me) return;
    const msg: UserChatMessage = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      from: me.role,
      fromName: me.name,
      to: withRole,
      text: `📞 Appel vocal · ${duration}`,
      type: 'call',
      callDuration: duration,
      time: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }),
      read: true
    };
    const updated = [...this._messages.value, msg].slice(-200);
    this._messages.next(updated);
    this.saveMessages(updated);
  }

  // ── Enregistrer un appel manqué ───────────────────────
  addMissedCall(fromRole: string) {
    const me = this.currentUser;
    if (!me) return;
    const msg: UserChatMessage = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      from: fromRole,
      fromName: ROLE_LABELS[fromRole] ?? fromRole,
      to: me.role,
      text: `📵 Appel manqué`,
      type: 'call',
      callDuration: 'manqué',
      time: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }),
      read: false
    };
    const updated = [...this._messages.value, msg].slice(-200);
    this._messages.next(updated);
    this.saveMessages(updated);
  }

  // ── Envoyer un message audio ──────────────────────────
  sendAudioMessage(audioBlob: Blob, duration: number, to: string = 'all') {
    const audioUrl = URL.createObjectURL(audioBlob);
    const msg: UserChatMessage = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      from: this.currentUser.role,
      fromName: this.currentUser.name,
      to,
      text: `🎙️ Message vocal (${duration}s)`,
      type: 'audio',
      audioUrl,
      audioDuration: duration,
      time: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }),
      read: true
    };
    this.socket.emit('send_message', { ...msg, audioUrl: undefined });
    const updated = [...this._messages.value, msg].slice(-200);
    this._messages.next(updated);
  }

  // ── Conversations ─────────────────────────────────────
  getConversation(with_role: string): UserChatMessage[] {
    const me = this.currentUser?.role;
    if (with_role === 'all') {
      return this._messages.value.filter(m => m.to === 'all');
    }
    return this._messages.value.filter(m =>
      (m.from === me && m.to === with_role) ||
      (m.from === with_role && m.to === me)
    );
  }

  unreadCount(with_role: string): number {
    const me = this.currentUser?.role;
    if (with_role === 'all') {
      return this._messages.value.filter(m => m.to === 'all' && m.from !== me && !m.read).length;
    }
    return this._messages.value.filter(m => m.from === with_role && m.to === me && !m.read).length;
  }

  markRead(with_role: string) {
    const me = this.currentUser?.role;
    const updated = this._messages.value.map(m => {
      if (with_role === 'all' && m.to === 'all' && m.from !== me) return { ...m, read: true };
      if (m.from === with_role && m.to === me) return { ...m, read: true };
      return m;
    });
    this._messages.next(updated);
    this.saveMessages(updated);
  }

  clearAll() {
    this._messages.next([]);
    localStorage.removeItem(this.STORAGE_KEY);
  }

  // ── Helpers ───────────────────────────────────────────
  getRoleColor(role: string): string { return ROLE_COLORS[role] ?? '#6366f1'; }
  getRoleLabel(role: string): string { return ROLE_LABELS[role] ?? role; }
  getRoleInitial(role: string): string { return (ROLE_LABELS[role] ?? role).charAt(0).toUpperCase(); }
  getCurrentRole(): string { return this.currentUser?.role ?? ''; }

  get totalUnread(): number {
    const me = this.currentUser?.role;
    return this._messages.value.filter(m => m.from !== me && !m.read).length;
  }

  private loadMessages(): UserChatMessage[] {
    try {
      const raw = localStorage.getItem(this.STORAGE_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch { return []; }
  }

  private saveMessages(msgs: UserChatMessage[]) {
    try { localStorage.setItem(this.STORAGE_KEY, JSON.stringify(msgs)); } catch {}
  }

  ngOnDestroy() { this.disconnect(); }
}
