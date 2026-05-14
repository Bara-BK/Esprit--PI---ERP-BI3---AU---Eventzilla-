import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

// Tous les appels passent par le proxy Vite → Flask sur :5000
const API = '/api';

@Injectable({ providedIn: 'root' })
export class MlService {
  constructor(private http: HttpClient) {}

  healthCheck(): Observable<any> {
    return this.http.get(`${API}/health`);
  }

  // ── QUALITE ──────────────────────────────────────────
  predictClassification(data: any): Observable<any> {
    return this.http.post(`${API}/predict/classification`, data);
  }
  predictRegression(data: any): Observable<any> {
    return this.http.post(`${API}/predict/regression`, data);
  }
  predictClustering(data: any): Observable<any> {
    return this.http.post(`${API}/predict/clustering`, data);
  }

  // ── FINANCE ──────────────────────────────────────────
  auditFinance(data: any): Observable<any> {
    return this.http.post(`${API}/audit`, data);
  }
  forecastFinance(data: any): Observable<any> {
    return this.http.post(`${API}/forecast`, data);
  }

  // ── PRODUIT ──────────────────────────────────────────
  produitClassification(data: any): Observable<any> {
    return this.http.post(`${API}/produit/classification`, data);
  }
  produitRegression(data: any): Observable<any> {
    return this.http.post(`${API}/produit/regression`, data);
  }
  produitClustering(data: any): Observable<any> {
    return this.http.post(`${API}/produit/clustering`, data);
  }

  // ── MARKETING ────────────────────────────────────────
  marketingClassification(data: any): Observable<any> {
    return this.http.post(`${API}/marketing/classification`, data);
  }
  marketingRegression(data: any): Observable<any> {
    return this.http.post(`${API}/marketing/regression`, data);
  }
  marketingClustering(data: any): Observable<any> {
    return this.http.post(`${API}/marketing/clustering`, data);
  }
  marketingForecast(): Observable<any> {
    return this.http.post(`${API}/marketing/forecast`, {});
  }
}
