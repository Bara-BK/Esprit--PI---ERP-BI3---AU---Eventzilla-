import { Injectable } from '@angular/core';
import { Router } from '@angular/router';

export interface User {
  email: string;
  name: string;
  role: string;
}

const USERS: User[] = [
  { email: 'qualite@eventzilla.com',    name: 'Responsable Qualité',    role: 'qualite'    },
  { email: 'finance@eventzilla.com',    name: 'Responsable Finance',    role: 'finance'    },
  { email: 'produit@eventzilla.com',    name: 'Responsable Produit',    role: 'produit'    },
  { email: 'marketing@eventzilla.com',  name: 'Responsable Marketing',  role: 'marketing'  }
];

@Injectable({ providedIn: 'root' })
export class AuthService {
  constructor(private router: Router) {}

  login(email: string, password: string): boolean {
    const user = USERS.find(u => u.email === email);
    if (user && password === 'eventzilla123') {
      localStorage.setItem('currentUser', JSON.stringify(user));
      return true;
    }
    return false;
  }

  getUser(): User | null {
    const u = localStorage.getItem('currentUser');
    return u ? JSON.parse(u) : null;
  }

  logout(): void {
    localStorage.removeItem('currentUser');
    this.router.navigate(['/login']);
  }

  isLoggedIn(): boolean {
    return !!localStorage.getItem('currentUser');
  }
}