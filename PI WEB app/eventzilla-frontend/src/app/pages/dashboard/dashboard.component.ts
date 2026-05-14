import { Component, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { AuthService } from '../../services/auth.service';
import { MlService } from '../../services/ml.service';
import { LayoutComponent } from '../../shared/layout/layout.component';
import { NotificationService } from '../../services/notification.service';

const API_URL = '/api';
const PROMETHEUS_URL = '/prometheus/api/v1';
const POWERBI_URL = 'https://app.fabric.microsoft.com/reportEmbed?reportId=0e37afac-90c4-4d30-92db-8d26c7514f00&autoAuth=true&ctid=604f1a96-cbe8-43f8-abbf-f8eaf5d85730&pageName=Quality%20MG&filterPaneEnabled=false&navContentPaneEnabled=false';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [CommonModule, FormsModule, LayoutComponent],
  templateUrl: './dashboard.component.html',
  styleUrls: ['./dashboard.component.css']
})
export class DashboardComponent implements OnInit, OnDestroy {
  user: any = null;
  activeTab = 'accueil'; // Changed to 'accueil'
  apiStatus = 'checking';

  // ── Navigation ──────────────────────────────────────
  navItems = [
    { label: 'Accueil', icon: '🏠', tab: 'accueil' },
    { label: 'Évaluation Prestataire', icon: '🔍', tab: 'classification' },
    { label: 'Analyse Réclamation', icon: '📋', tab: 'regression' },
    { label: 'Profil Prestataire', icon: '🎯', tab: 'clustering' },
    { label: 'Tableau de Bord', icon: '📊', tab: 'powerbi' },
  ];

  // ── Accueil (Home) ──────────────────────────────────
  todayLabel = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());
  kpiReady = false;

  qualiteMonths = [
    { label: 'Jan', val: 75 },
    { label: 'Fév', val: 80 },
    { label: 'Mar', val: 78 },
    { label: 'Avr', val: 85 },
    { label: 'Mai', val: 88 }
  ];

  qualiteEvents = [
    { color: '#10b981', title: 'Nouveau prestataire fiable identifié', time: 'Il y a 10 min', tag: 'Évaluation' },
    { color: '#f59e0b', title: 'Réclamation niveau 4 détectée', time: 'Il y a 1 heure', tag: 'Analyse' },
    { color: '#8b5cf6', title: 'Mise à jour des profils terminée', time: 'Il y a 3 heures', tag: 'Système' }
  ];

  // ── Power BI ──────────────────────────────────────
  powerBIUrl: SafeResourceUrl;

  // ── Classification ──────────────────────────────────
  clf = { taux_reclamation_hist: 0.2, taux_acceptation_prest: 0.8, taux_annulation_hist: 0.1, nb_reservations_total: 50, qualite_score: 0.75, month: 4, quarter: 2 };
  clfResult: any = null;
  clfLoading = false;

  // ── Regression ──────────────────────────────────────
  reg = { taux_reclamation_hist: 0.3, taux_acceptation_prest: 0.7, taux_annulation_hist: 0.2, nb_reservations_total: 30, qualite_score: 0.6, bookedcount: 10, month: 4, quarter: 2 };
  regResult: any = null;
  regLoading = false;

  // ── Clustering ──────────────────────────────────────
  clust = { rating: 3.5, is_resolue: 1, delai_resolution: 3, is_annulee: 0, is_acceptee: 1, qualite_score: 0.75, taux_acceptation_prest: 0.8 };
  clustResult: any = null;
  clustLoading = false;

  // ── MLOps Monitoring ────────────────────────────────
  mlopsMetrics: any = {
    totalRequests: 0,
    requestRate: '0',
    errorRate: '0',
    p95Latency: '0',
    activeRequests: 0,
  };

  models: any = {
    classification: { accuracy: 0.88, baseline: 0.88, drop: 0, label: 'Excellent' },
    regression: { accuracy: 0.85, baseline: 0.85, drop: 0, label: 'Bon' },
    clustering: { accuracy: 0.35, baseline: 0.35, drop: 0, label: 'Bon' },
  };

  driftScores: { feature: string; score: number; status: string }[] = [];
  mlopsAlerts: { severity: string; name: string; message: string; time: string }[] = [];
  recentPredictions: { model: string; label: string; count: number }[] = [];
  trafficHistory: number[] = [];
  latencyHistory: number[] = [];
  errorHistory: number[] = [];
  mlopsLoading = false;

  private refreshInterval: any;

  constructor(
    private auth: AuthService,
    private ml: MlService,
    private http: HttpClient,
    private router: Router,
    private sanitizer: DomSanitizer,
    private notif: NotificationService
  ) {
    this.powerBIUrl = this.sanitizer.bypassSecurityTrustResourceUrl(POWERBI_URL);
  }

  ngOnInit() {
    this.user = this.auth.getUser();
    if (!this.user) { this.router.navigate(['/login']); return; }

    // Trigger animations for the home tab
    setTimeout(() => this.kpiReady = true, 150);

    this.ml.healthCheck().subscribe({
      next: () => this.apiStatus = 'online',
      error: () => this.apiStatus = 'offline'
    });
  }

  ngOnDestroy() {
    if (this.refreshInterval) clearInterval(this.refreshInterval);
  }

  logout() { this.auth.logout(); }

  setTab(tab: string) {
    this.activeTab = tab;
    if (tab === 'mlops') {
      this.loadMlopsMetrics();
      if (!this.refreshInterval) {
        this.refreshInterval = setInterval(() => this.loadMlopsMetrics(), 10000);
      }
    } else {
      if (this.refreshInterval) {
        clearInterval(this.refreshInterval);
        this.refreshInterval = null;
      }
    }
  }

  // ── MLOps ──────────────────────────────────────────
  loadMlopsMetrics() {
    this.mlopsLoading = true;
    this.loadTrafficMetrics();
    this.loadModelMetrics();
    this.loadDriftMetrics();
    setTimeout(() => this.mlopsLoading = false, 2000);
  }

  queryPrometheus(query: string) {
    return this.http.get(`${PROMETHEUS_URL}/query`, { params: { query } });
  }

  loadTrafficMetrics() {
    this.queryPrometheus('sum(eventzilla_requests_total)').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.mlopsMetrics.totalRequests = Math.round(parseFloat(val));
      }, error: () => { }
    });

    this.queryPrometheus('sum(rate(eventzilla_requests_total[1m]))').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) {
          this.mlopsMetrics.requestRate = parseFloat(val).toFixed(3);
          this.trafficHistory = [...this.trafficHistory.slice(-9), parseFloat(val)];
        }
      }, error: () => { }
    });

    this.queryPrometheus(
      'sum(rate(eventzilla_requests_total{status=~"5.."}[2m])) / sum(rate(eventzilla_requests_total[2m]))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        const rate = isNaN(parseFloat(val)) ? 0 : parseFloat(val) * 100;
        this.mlopsMetrics.errorRate = rate.toFixed(1);
        this.errorHistory = [...this.errorHistory.slice(-9), rate];
        if (rate > 25) this.addAlert('critical', 'CriticalErrorRate', `Taux d'erreur ${rate.toFixed(1)}% > 25%`);
        else if (rate > 10) this.addAlert('warning', 'HighErrorRate', `Taux d'erreur ${rate.toFixed(1)}% > 10%`);
      }, error: () => { }
    });

    this.queryPrometheus(
      'histogram_quantile(0.95, sum(rate(eventzilla_request_duration_seconds_bucket[1m])) by (le))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val && !isNaN(parseFloat(val))) {
          this.mlopsMetrics.p95Latency = (parseFloat(val) * 1000).toFixed(1);
          this.latencyHistory = [...this.latencyHistory.slice(-9), parseFloat(val) * 1000];
        }
      }, error: () => { }
    });

    this.queryPrometheus('eventzilla_active_requests').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.mlopsMetrics.activeRequests = parseInt(val);
      }, error: () => { }
    });
  }

  loadModelMetrics() {
    ['classification', 'regression', 'clustering'].forEach(modelType => {
      this.queryPrometheus(`eventzilla_model_accuracy_current{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          if (val) {
            this.models[modelType].accuracy = parseFloat(val);
            this.models[modelType].label = this.getAccuracyLabel(parseFloat(val));
          }
        }, error: () => { }
      });

      this.queryPrometheus(`eventzilla_accuracy_drop{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          if (val) {
            this.models[modelType].drop = parseFloat(val).toFixed(2);
            if (parseFloat(val) > 10) this.addAlert('critical', `ModelAccuracyCritical — ${modelType}`, `Accuracy drop ${parseFloat(val).toFixed(1)}% > 10%`);
            else if (parseFloat(val) > 5) this.addAlert('warning', `ModelAccuracyDrop — ${modelType}`, `Accuracy drop ${parseFloat(val).toFixed(1)}% > 5%`);
          }
        }, error: () => { }
      });
    });

    this.queryPrometheus('sum by (model_type, result_label) (eventzilla_predictions_total)').subscribe({
      next: (res: any) => {
        if (res?.data?.result) {
          this.recentPredictions = res.data.result
            .map((r: any) => ({
              model: r.metric.model_type,
              label: r.metric.result_label,
              count: Math.round(parseFloat(r.value[1]))
            })).slice(0, 6);
        }
      }, error: () => { }
    });
  }

  loadDriftMetrics() {
    this.queryPrometheus('eventzilla_drift_score').subscribe({
      next: (res: any) => {
        if (res?.data?.result) {
          this.driftScores = res.data.result.map((r: any) => {
            const score = parseFloat(r.value[1]);
            return {
              feature: r.metric.feature,
              score,
              status: score > 0.7 ? 'critical' : score > 0.4 ? 'warning' : 'ok'
            };
          });
          this.driftScores.forEach(d => {
            if (d.score > 0.7) this.addAlert('critical', `HighDataDrift — ${d.feature}`, `Score ${(d.score * 100).toFixed(0)}% > 70%`);
            else if (d.score > 0.4) this.addAlert('warning', `DataDrift — ${d.feature}`, `Score ${(d.score * 100).toFixed(0)}% > 40%`);
          });
        }
      }, error: () => { }
    });
  }

  addAlert(severity: string, name: string, message: string) {
    const now = new Date().toLocaleTimeString('fr-FR');
    if (!this.mlopsAlerts.find(a => a.name === name)) {
      this.mlopsAlerts.unshift({ severity, name, message, time: now });
      this.mlopsAlerts = this.mlopsAlerts.slice(0, 8);
    }
  }

  // ── Helpers ─────────────────────────────────────────
  getAccuracyLabel(acc: number): string {
    if (acc >= 0.85) return 'Excellent';
    if (acc >= 0.75) return 'Bon';
    if (acc >= 0.65) return 'Moyen';
    return 'Faible';
  }

  getAccuracyColor(acc: number): string {
    if (acc >= 0.85) return '#27ae60';
    if (acc >= 0.75) return '#f39c12';
    return '#e74c3c';
  }

  getDriftColor(score: number): string {
    if (score > 0.7) return '#e74c3c';
    if (score > 0.4) return '#f39c12';
    return '#27ae60';
  }

  getBarWidth(value: number, max: number): string {
    return Math.min((value / max) * 100, 100) + '%';
  }

  getModelKeys(): string[] { return Object.keys(this.models); }

  // ── Predictions ─────────────────────────────────────
  predictClassification() {
    this.clfLoading = true;
    this.clfResult = null;
    this.ml.predictClassification(this.clf).subscribe({
      next: (res) => {
        this.clfResult = res;
        this.clfLoading = false;
        this.notif.predictionSuccess('Classification', res.label, 'Qualité');
      },
      error: () => {
        this.clfResult = { error: 'Erreur API' };
        this.clfLoading = false;
        this.notif.predictionError('Classification', 'Qualité');
      }
    });
  }

  predictRegression() {
    this.regLoading = true;
    this.regResult = null;
    this.ml.predictRegression(this.reg).subscribe({
      next: (res) => {
        this.regResult = res;
        this.regLoading = false;
        this.notif.predictionSuccess('Régression', `Gravité ${res.gravite_reclamation}`, 'Qualité');
      },
      error: () => {
        this.regResult = { error: 'Erreur API' };
        this.regLoading = false;
        this.notif.predictionError('Régression', 'Qualité');
      }
    });
  }

  predictClustering() {
    this.clustLoading = true;
    this.clustResult = null;
    this.ml.predictClustering(this.clust).subscribe({
      next: (res) => {
        this.clustResult = res;
        this.clustLoading = false;
        this.notif.predictionSuccess('Clustering', res.segment, 'Qualité');
      },
      error: () => {
        this.clustResult = { error: 'Erreur API' };
        this.clustLoading = false;
        this.notif.predictionError('Clustering', 'Qualité');
      }
    });
  }
}