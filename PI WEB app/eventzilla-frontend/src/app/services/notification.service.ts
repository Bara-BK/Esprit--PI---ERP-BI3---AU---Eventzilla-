import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable, map } from 'rxjs';
import { AuthService } from './auth.service';

export type NotifType = 'success' | 'warning' | 'error' | 'info';

export interface Notification {
  id: string;
  type: NotifType;
  title: string;
  message: string;
  time: string;
  read: boolean;
  role: string;
}

@Injectable({ providedIn: 'root' })
export class NotificationService {
  private readonly STORAGE_KEY = 'ez-notifications';
  private _all = new BehaviorSubject<Notification[]>(this.loadFromStorage());

  constructor(private auth: AuthService) {}

  // ── Persistance localStorage ──────────────────────────
  private loadFromStorage(): Notification[] {
    try {
      const raw = localStorage.getItem(this.STORAGE_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  }

  private saveToStorage(notifs: Notification[]) {
    try {
      localStorage.setItem(this.STORAGE_KEY, JSON.stringify(notifs));
    } catch {}
  }

  private update(notifs: Notification[]) {
    this._all.next(notifs);
    this.saveToStorage(notifs);
  }

  private currentRole(): string {
    return this.auth.getUser()?.role ?? '';
  }

  // Normalise le rôle label → clé auth (ex: 'Qualité' → 'qualite')
  private normalizeRole(role: string): string {
    const map: Record<string, string> = {
      'qualité': 'qualite', 'qualite': 'qualite',
      'finance': 'finance',
      'produit': 'produit',
      'marketing': 'marketing',
    };
    return map[role.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')] ?? role.toLowerCase();
  }

  // ── Observable filtré pour le template (async pipe) ──
  notifs$(role: string): Observable<Notification[]> {
    return this._all.pipe(map(all => all.filter(n => n.role === role)));
  }

  unread$(role: string): Observable<number> {
    return this._all.pipe(map(all => all.filter(n => n.role === role && !n.read).length));
  }

  // ── Getters synchrones (pour le layout) ──────────────
  get forCurrentUser(): Notification[] {
    const role = this.currentRole();
    return this._all.value.filter(n => n.role === role);
  }

  get unread(): number {
    return this.forCurrentUser.filter(n => !n.read).length;
  }

  // ── Ajouter ───────────────────────────────────────────
  add(type: NotifType, title: string, message: string, role?: string) {
    const rawRole = role ?? this.currentRole();
    const targetRole = this.normalizeRole(rawRole);
    const notif: Notification = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      type, title, message,
      role: targetRole,
      time: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }),
      read: false
    };
    this.update([notif, ...this._all.value].slice(0, 50));
  }

  markAllRead() {
    const role = this.currentRole();
    this.update(this._all.value.map(n => n.role === role ? { ...n, read: true } : n));
  }

  markRead(id: string) {
    this.update(this._all.value.map(n => n.id === id ? { ...n, read: true } : n));
  }

  clearForCurrentUser() {
    const role = this.currentRole();
    this.update(this._all.value.filter(n => n.role !== role));
  }

  // ── Helpers ───────────────────────────────────────────
  predictionSuccess(model: string, result: string, role?: string) {
    this.add('success', 'Prédiction réussie', `${model} → ${result}`, role);
  }

  predictionError(model: string, role?: string) {
    this.add('error', 'Erreur de prédiction', `${model} n'a pas pu traiter la requête`, role);
  }
}
