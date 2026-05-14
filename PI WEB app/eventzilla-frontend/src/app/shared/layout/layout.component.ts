import { Component, Input, OnInit, OnDestroy, ViewEncapsulation, ViewChild, ElementRef } from '@angular/core';
import { CommonModule, AsyncPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule } from '@angular/router';
import { AuthService } from '../../services/auth.service';
import { I18nService, Lang } from '../../services/i18n.service';
import { TranslatePipe } from '../translate.pipe';
import { NotificationService, Notification } from '../../services/notification.service';
import { ChatbotService, ChatMessage } from '../../services/chatbot.service';
import { UserChatService, UserChatMessage } from '../../services/user-chat.service';
import { WebrtcCallService, CallState, CallInfo } from '../../services/webrtc-call.service';
import { Observable } from 'rxjs';

export interface NavItem {
  label: string;
  icon: string;
  tab: string;
}

@Component({
  selector: 'app-layout',
  standalone: true,
  imports: [CommonModule, RouterModule, TranslatePipe, AsyncPipe, FormsModule],
  templateUrl: './layout.component.html',
  styleUrls: ['./layout.component.css'],
  encapsulation: ViewEncapsulation.None
})
export class LayoutComponent implements OnInit, OnDestroy {
  @Input() title = 'Dashboard';
  @Input() subtitle = '';
  @Input() accentColor = '#6366f1';
  @Input() navItems: NavItem[] = [];
  @Input() activeTab = '';
  @Input() apiStatus = 'checking';
  @Input() onTabChange!: (tab: string) => void;

  user: any = null;
  sidebarCollapsed = false;
  isDark = false;
  currentTime = '';
  langMenuOpen = false;
  notifPanelOpen = false;
  notifs$!: Observable<Notification[]>;
  unread$!: Observable<number>;

  // ── Chatbot ───────────────────────────────────────────
  chatOpen = false;
  chatMessages: ChatMessage[] = [];
  chatInput = '';
  chatTyping = false;

  // ── User Chat ─────────────────────────────────────────
  userChatOpen = false;
  activeChatWith = 'all';
  userChatInput = '';
  isRecording = false;
  isRecordingBot = false;

  // Liste fixe de tous les responsables
  readonly allMembers = [
    { role: 'qualite',   name: 'Responsable Qualité' },
    { role: 'finance',   name: 'Responsable Finance' },
    { role: 'produit',   name: 'Responsable Produit' },
    { role: 'marketing', name: 'Responsable Marketing' },
  ];

  // ── Voice recording (MediaRecorder) ───────────────────
  isVoiceRecording = false;
  voiceTimer = 0;
  private mediaRecorder: MediaRecorder | null = null;
  private audioChunks: Blob[] = [];
  private voiceTimerInterval: any = null;

  private recognition: any = null;
  private recognitionBot: any = null;

  @ViewChild('userChatBody') userChatBody!: ElementRef;

  @ViewChild('chatBody') chatBody!: ElementRef;

  private timeInterval: any;

  readonly langs: { code: Lang; flag: string; label: string }[] = [
    { code: 'fr', flag: 'FR', label: 'Français' },
    { code: 'en', flag: 'AN', label: 'English' },
    { code: 'ar', flag: 'AR', label: 'العربية' },
  ];

  constructor(private auth: AuthService, private router: Router, public i18n: I18nService, public notifService: NotificationService, private chatbot: ChatbotService, public userChat: UserChatService, public callService: WebrtcCallService) {}

  ngOnInit() {
    this.user = this.auth.getUser();
    const role = this.user?.role ?? '';
    this.notifs$ = this.notifService.notifs$(role);
    this.unread$ = this.notifService.unread$(role);
    this.updateTime();
    this.timeInterval = setInterval(() => this.updateTime(), 1000);
    const saved = localStorage.getItem('ez-theme');
    this.isDark = saved === 'dark';
    this.applyTheme();
    // Message de bienvenue chatbot
    this.chatMessages = [
      this.chatbot.newMessage('bot', `Bonjour **${this.user?.name || ''}** ! 👋\n\nJe suis l'assistant IA d'**EventZilla**. Posez-moi vos questions sur la plateforme !`)
    ];
    // Connexion chat utilisateurs
    this.userChat.connect();
    // Partage le socket avec WebRTC dès que connecté
    this.userChat.onSocketReady((socket) => {
      this.callService.connectSocket(socket);
    });
  }

  ngOnDestroy() {
    if (this.timeInterval) clearInterval(this.timeInterval);
    this.userChat.disconnect();
  }

  updateTime() {
    this.currentTime = new Date().toLocaleTimeString('fr-FR', {
      hour: '2-digit',
      minute: '2-digit'
    });
  }

  toggleSidebar() {
    this.sidebarCollapsed = !this.sidebarCollapsed;
  }

  toggleTheme() {
    this.isDark = !this.isDark;
    localStorage.setItem('ez-theme', this.isDark ? 'dark' : 'light');
    this.applyTheme();
  }

  switchLang(lang: Lang) {
    this.i18n.setLang(lang);
    this.langMenuOpen = false;
  }

  toggleLangMenu() {
    this.langMenuOpen = !this.langMenuOpen;
    if (this.langMenuOpen) this.notifPanelOpen = false;
  }

  toggleNotifPanel() {
    this.notifPanelOpen = !this.notifPanelOpen;
    if (this.notifPanelOpen) {
      this.langMenuOpen = false;
      this.chatOpen = false;
      this.notifService.markAllRead();
    }
  }

  toggleChat() {
    this.chatOpen = !this.chatOpen;
    if (this.chatOpen) {
      this.notifPanelOpen = false;
      this.langMenuOpen = false;
      this.userChatOpen = false;
      setTimeout(() => this.scrollChat(), 100);
    }
  }

  toggleUserChat() {
    this.userChatOpen = !this.userChatOpen;
    if (this.userChatOpen) {
      this.chatOpen = false;
      this.notifPanelOpen = false;
      this.langMenuOpen = false;
      this.selectConversation(this.activeChatWith);
    }
  }

  selectConversation(role: string) {
    this.activeChatWith = role;
    this.userChat.markRead(role);
    setTimeout(() => this.scrollUserChat(), 100);
  }

  sendUserMessage() {
    if (!this.userChatInput.trim()) return;
    this.userChat.sendMessage(this.userChatInput, this.activeChatWith);
    this.userChatInput = '';
    setTimeout(() => this.scrollUserChat(), 50);
  }

  onUserChatKey(event: KeyboardEvent) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.sendUserMessage();
    }
  }

  private scrollUserChat() {
    if (this.userChatBody?.nativeElement) {
      this.userChatBody.nativeElement.scrollTop = this.userChatBody.nativeElement.scrollHeight;
    }
  }

  getConversationLabel(role: string): string {
    return role === 'all' ? '💬 Général' : `${this.userChat.getRoleLabel(role)}`;
  }

  isOnline(onlineUsers: any[], role: string): boolean {
    return onlineUsers.some(u => u.role === role);
  }

  // ── Voice message (MediaRecorder) ─────────────────────
  async startVoiceRecording() {
    if (this.isVoiceRecording) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      this.audioChunks = [];
      this.mediaRecorder = new MediaRecorder(stream);
      this.mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) this.audioChunks.push(e.data);
      };
      this.mediaRecorder.start();
      this.isVoiceRecording = true;
      this.voiceTimer = 0;
      this.voiceTimerInterval = setInterval(() => this.voiceTimer++, 1000);
    } catch {
      alert('Accès au microphone refusé.');
    }
  }

  stopVoiceRecording(send = true) {
    if (!this.mediaRecorder || !this.isVoiceRecording) return;
    clearInterval(this.voiceTimerInterval);
    const duration = this.voiceTimer;
    this.isVoiceRecording = false;
    this.voiceTimer = 0;

    this.mediaRecorder.onstop = () => {
      if (send && this.audioChunks.length > 0) {
        const blob = new Blob(this.audioChunks, { type: 'audio/webm' });
        this.userChat.sendAudioMessage(blob, duration, this.activeChatWith);
        setTimeout(() => this.scrollUserChat(), 50);
      }
      // Libère le micro
      this.mediaRecorder?.stream?.getTracks().forEach(t => t.stop());
      this.audioChunks = [];
    };
    this.mediaRecorder.stop();
  }

  cancelVoiceRecording() {
    this.stopVoiceRecording(false);
  }

  formatVoiceTimer(s: number): string {
    const m = Math.floor(s / 60);
    const sec = s % 60;
    return `${m}:${sec.toString().padStart(2, '0')}`;
  }

  getRemoteRole(): string {
    const info = this.callService['_callInfo'].value;
    if (!info) return '';
    return info.from === this.userChat.getCurrentRole() ? info.to : info.from;
  }

  playAudio(event: Event, url: string) {
    const btn = event.currentTarget as HTMLElement;
    const audio = new Audio(url);
    audio.play();
    btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>';
    audio.onended = () => {
      btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3"/></svg>';
    };
  }

  // ── Voice recognition ─────────────────────────────────
  private createRecognition(onResult: (text: string) => void, onEnd: () => void): any {
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRecognition) return null;
    const rec = new SpeechRecognition();
    rec.lang = this.i18n.lang === 'ar' ? 'ar-TN' : this.i18n.lang === 'en' ? 'en-US' : 'fr-FR';
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (event: any) => {
      // Affiche les résultats intermédiaires en temps réel
      const transcript = Array.from(event.results)
        .map((r: any) => r[0].transcript)
        .join('');
      onResult(transcript);
    };
    // onend se déclenche quand la reconnaissance est terminée → envoi auto
    rec.onend = onEnd;
    rec.onerror = () => onEnd();
    return rec;
  }

  toggleVoice() {
    if (this.isRecording) {
      this.recognition?.stop();
      this.isRecording = false;
      return;
    }
    this.recognition = this.createRecognition(
      (text) => { this.userChatInput = text; },
      () => {
        this.isRecording = false;
        // Envoie automatiquement si du texte a été capturé
        if (this.userChatInput.trim()) {
          this.sendUserMessage();
        }
      }
    );
    if (!this.recognition) { alert('Votre navigateur ne supporte pas la reconnaissance vocale.'); return; }
    this.isRecording = true;
    this.recognition.start();
  }

  toggleVoiceBot() {
    if (this.isRecordingBot) {
      this.recognitionBot?.stop();
      this.isRecordingBot = false;
      return;
    }
    this.recognitionBot = this.createRecognition(
      (text) => { this.chatInput = text; },
      () => {
        this.isRecordingBot = false;
        // Envoie automatiquement si du texte a été capturé
        if (this.chatInput.trim()) {
          this.sendMessage();
        }
      }
    );
    if (!this.recognitionBot) { alert('Votre navigateur ne supporte pas la reconnaissance vocale.'); return; }
    this.isRecordingBot = true;
    this.recognitionBot.start();
  }

  sendMessage() {
    const text = this.chatInput.trim();
    if (!text) return;
    this.chatMessages.push(this.chatbot.newMessage('user', text));
    this.chatInput = '';
    this.chatTyping = true;
    this.scrollChat();
    setTimeout(() => {
      const response = this.chatbot.getResponse(text);
      this.chatMessages.push(this.chatbot.newMessage('bot', response));
      this.chatTyping = false;
      this.scrollChat();
    }, 600);
  }

  onChatKey(event: KeyboardEvent) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.sendMessage();
    }
  }

  private scrollChat() {
    setTimeout(() => {
      if (this.chatBody?.nativeElement) {
        this.chatBody.nativeElement.scrollTop = this.chatBody.nativeElement.scrollHeight;
      }
    }, 50);
  }

  // Render markdown-like bold (**text**)
  renderText(text: string): string {
    return text
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\n/g, '<br>')
      .replace(/`([^`]+)`/g, '<code>$1</code>');
  }

  getNotifIcon(type: string): string {
    const map: Record<string, string> = {
      success: '✅', warning: '⚠️', error: '❌', info: 'ℹ️'
    };
    return map[type] ?? 'ℹ️';
  }

  getCurrentFlag(): string {
    return this.langs.find(l => l.code === this.i18n.lang)?.flag ?? '🇫🇷';
  }

  private applyTheme() {
    if (this.isDark) {
      document.documentElement.setAttribute('data-theme', 'dark');
    } else {
      document.documentElement.removeAttribute('data-theme');
    }
  }

  selectTab(tab: string) {
    if (this.onTabChange) this.onTabChange(tab);
  }

  logout() {
    this.auth.logout();
  }

  getRoleLabel(): string {
    const role = this.user?.role;
    const map: Record<string, string> = {
      qualite:   'role.qualite',
      finance:   'role.finance',
      produit:   'role.produit',
      marketing: 'role.marketing'
    };
    return this.i18n.t(map[role] || 'role.qualite');
  }

  getRoleColor(): string {
    const role = this.user?.role;
    const map: Record<string, string> = {
      qualite:   '#6366f1',
      finance:   '#10b981',
      produit:   '#f59e0b',
      marketing: '#ec4899'
    };
    return map[role] || '#6366f1';
  }

  getRoleInitial(): string {
    return (this.user?.name || 'U').charAt(0).toUpperCase();
  }
}
