import { Component, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { AuthService } from '../../services/auth.service';
import { LayoutComponent } from '../../shared/layout/layout.component';
import { NotificationService } from '../../services/notification.service';

const FINANCE_API = '/api';
const POWERBI_PAGES: Record<string, string> = {
  'Finance1': 'https://app.fabric.microsoft.com/reportEmbed?reportId=0e37afac-90c4-4d30-92db-8d26c7514f00&autoAuth=true&ctid=604f1a96-cbe8-43f8-abbf-f8eaf5d85730&pageName=Finance1&filterPaneEnabled=false&navContentPaneEnabled=false',
  'Finance Avancais': 'https://app.fabric.microsoft.com/reportEmbed?reportId=0e37afac-90c4-4d30-92db-8d26c7514f00&autoAuth=true&ctid=604f1a96-cbe8-43f8-abbf-f8eaf5d85730&pageName=Finance%20Avancais&filterPaneEnabled=false&navContentPaneEnabled=false',
};
const POWERBI_FINANCE_URL = POWERBI_PAGES['Finance1'];

@Component({
  selector: 'app-dashboard-finance',
  standalone: true,
  imports: [CommonModule, FormsModule, LayoutComponent],
  templateUrl: './dashboard-finance.component.html',
  styleUrls: ['./dashboard-finance.component.css']
})
export class DashboardFinanceComponent implements OnInit, OnDestroy {
  user: any = null;
  activeTab = 'accueil'; // Changed default tab to 'accueil'
  apiStatus = 'checking';

  // ── Navigation ──────────────────────────────────────────
  navItems = [
    { label: 'Accueil', icon: '🏠', tab: 'accueil' },
    { label: 'Analyse ROI', icon: '💹', tab: 'audit' },
    { label: 'Prévisions CA', icon: '📈', tab: 'forecast' },
    { label: 'Tableau de Bord', icon: '📊', tab: 'powerbi' },
  ];

  // ── Accueil (Home) ──────────────────────────────────────
  todayLabel = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());
  kpiReady = false;
  finMonths = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin'];

  // ── Power BI ──────────────────────────────────────────
  powerBIUrl: SafeResourceUrl;
  activePowerBIPage = 'Finance1';
  powerBIPages = ['Finance1', 'Finance Avancais'];

  // ── Audit BI ──────────────────────────────────────────
  audit = { revenue: 50000, marketing_spend: 10000 };
  auditResult: any = null;
  auditLoading = false;

  // ── Forecast ──────────────────────────────────────────
  forecast = { marketing_spend: 15000 };
  forecastResult: any = null;
  forecastLoading = false;

  // ── MLOps Metrics ─────────────────────────────────────
  mlopsLoading = false;
  mlopsError = false;

  mlopsMetrics = {
    totalRequests: 0,
    requestRate: '0',
    errorRate: '0',
    p95Latency: '0',
    activeRequests: 0,
  };

  financeModels = {
    finance_audit: { accuracy: 0, baseline: 0.90, drop: 0, label: '--', requests: 0 },
  };

  driftScores: { feature: string; score: number; status: string }[] = [];
  recentPredictions: { model: string; label: string; count: number }[] = [];
  alerts: { severity: string; name: string; message: string; time: string }[] = [];

  private refreshInterval: any;
  private prometheusUrl = '/prometheus/api/v1';

  constructor(
    private auth: AuthService,
    private http: HttpClient,
    private router: Router,
    private sanitizer: DomSanitizer,
    private notif: NotificationService
  ) {
    this.powerBIUrl = this.sanitizer.bypassSecurityTrustResourceUrl(POWERBI_FINANCE_URL);
  }

  ngOnInit() {
    this.user = this.auth.getUser();
    if (!this.user) { this.router.navigate(['/login']); return; }

    // Trigger animations for the home tab
    setTimeout(() => this.kpiReady = true, 150);

    this.http.get(`${FINANCE_API}/health`).subscribe({
      next: () => this.apiStatus = 'online',
      error: () => this.apiStatus = 'offline'
    });
    this.loadMlopsMetrics();
    this.refreshInterval = setInterval(() => this.loadMlopsMetrics(), 15000);
  }

  ngOnDestroy() {
    if (this.refreshInterval) clearInterval(this.refreshInterval);
  }

  logout() { this.auth.logout(); }
  setTab(tab: string) { this.activeTab = tab; }

  // ── Finance API calls ─────────────────────────────────
  predictAudit() {
    this.auditLoading = true;
    this.auditResult = null;
    this.http.post(`${FINANCE_API}/audit`, this.audit, {
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }
    }).subscribe({
      next: (res: any) => {
        this.auditResult = res;
        this.auditLoading = false;
        this.notif.predictionSuccess('Audit Finance', `${res.result_seg} — ROI ${res.result_roi}x`, 'Finance');
        setTimeout(() => this.loadMlopsMetrics(), 1000);
      },
      error: (err) => {
        console.error(err);
        this.auditResult = { error: 'Erreur API Finance' };
        this.auditLoading = false;
        this.notif.predictionError('Audit Finance', 'Finance');
      }
    });
  }

  predictForecast() {
    this.forecastLoading = true;
    this.forecastResult = null;
    this.http.post(`${FINANCE_API}/forecast`, this.forecast, {
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }
    }).subscribe({
      next: (res: any) => {
        this.forecastResult = res;
        this.forecastLoading = false;
        this.notif.predictionSuccess('Forecast Finance', `${res.predictions?.length || 0} mois générés`, 'Finance');
        setTimeout(() => this.loadMlopsMetrics(), 1000);
      },
      error: (err) => {
        console.error(err);
        this.forecastResult = { error: 'Erreur API Finance' };
        this.forecastLoading = false;
        this.notif.predictionError('Forecast Finance', 'Finance');
      }
    });
  }

  getRoiClass(): string {
    if (!this.auditResult) return '';
    const roi = this.auditResult.result_roi;
    if (roi >= 3) return 'high';
    if (roi >= 1.5) return 'medium';
    return 'low';
  }

  // ── MLOps: Prometheus queries ─────────────────────────
  loadMlopsMetrics() {
    this.mlopsLoading = true;
    this.mlopsError = false;

    // Total requests
    this.queryPrometheus('sum(eventzilla_requests_total)').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.mlopsMetrics.totalRequests = Math.round(parseFloat(val));
      },
      error: () => { this.mlopsError = true; this.mlopsLoading = false; }
    });

    // Request rate
    this.queryPrometheus('sum(rate(eventzilla_requests_total[1m]))').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.mlopsMetrics.requestRate = parseFloat(val).toFixed(3);
        this.mlopsLoading = false;
      },
      error: () => { this.mlopsError = true; this.mlopsLoading = false; }
    });

    // Error rate
    this.queryPrometheus(
      'sum(rate(eventzilla_requests_total{status=~"5.."}[2m])) / sum(rate(eventzilla_requests_total[2m]))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        const rate = isNaN(parseFloat(val)) ? 0 : parseFloat(val) * 100;
        this.mlopsMetrics.errorRate = rate.toFixed(1);
      }
    });

    // P95 latency
    this.queryPrometheus(
      'histogram_quantile(0.95, sum(rate(eventzilla_request_duration_seconds_bucket{endpoint=~"/audit|/forecast"}[1m])) by (le))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val && !isNaN(parseFloat(val))) {
          this.mlopsMetrics.p95Latency = (parseFloat(val) * 1000).toFixed(0);
        }
      }
    });

    // Finance-specific predictions
    this.queryPrometheus('sum by (model_type, result_label) (eventzilla_predictions_total{model_type=~"finance.*"})').subscribe({
      next: (res: any) => {
        if (res?.data?.result) {
          this.recentPredictions = res.data.result
            .filter((r: any) => Math.round(parseFloat(r.value[1])) > 0)
            .map((r: any) => ({
              model: r.metric.model_type || 'Finance Audit',
              label: r.metric.result_label,
              count: Math.round(parseFloat(r.value[1]))
            }));
        }
      }
    });

    // Finance drift
    this.queryPrometheus('eventzilla_drift_score').subscribe({
      next: (res: any) => {
        if (res?.data?.result) {
          this.driftScores = res.data.result.map((r: any) => {
            const score = parseFloat(r.value[1]);
            return {
              feature: r.metric.feature,
              score: parseFloat(score.toFixed(3)),
              status: score > 0.7 ? 'critical' : score > 0.4 ? 'warning' : 'ok'
            };
          });
          this.buildAlerts();
        }
      }
    });

    // Model accuracy
    this.queryPrometheus('eventzilla_model_accuracy_current{model_type="finance_audit"}').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        const acc = val ? parseFloat(val) : 0;
        this.financeModels.finance_audit.accuracy = acc > 0 ? acc : this.financeModels.finance_audit.baseline;
        this.financeModels.finance_audit.label = this.getAccuracyLabel(this.financeModels.finance_audit.accuracy);
      },
      error: () => {
        this.financeModels.finance_audit.accuracy = this.financeModels.finance_audit.baseline;
        this.financeModels.finance_audit.label = 'Baseline';
      }
    });

    this.queryPrometheus('eventzilla_accuracy_drop{model_type="finance_audit"}').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.financeModels.finance_audit.drop = parseFloat(parseFloat(val).toFixed(2));
      }
    });
  }

  buildAlerts() {
    this.alerts = [];
    const errorRate = parseFloat(this.mlopsMetrics.errorRate);
    const latency = parseFloat(this.mlopsMetrics.p95Latency);
    const now = new Date().toLocaleTimeString('fr-FR');

    if (errorRate > 25) this.alerts.push({ severity: 'critical', name: 'ErrorRate Critique', message: `Taux d'erreur ${errorRate.toFixed(1)}% > 25%`, time: now });
    else if (errorRate > 10) this.alerts.push({ severity: 'warning', name: 'ErrorRate Élevé', message: `Taux d'erreur ${errorRate.toFixed(1)}% > 10%`, time: now });

    if (latency > 3000) this.alerts.push({ severity: 'critical', name: 'Latence Critique', message: `P95 ${latency}ms > 3000ms`, time: now });
    else if (latency > 1000) this.alerts.push({ severity: 'warning', name: 'Latence Élevée', message: `P95 ${latency}ms > 1000ms`, time: now });

    if (this.financeModels.finance_audit.drop > 10)
      this.alerts.push({ severity: 'critical', name: 'Modèle Finance — Dégradation', message: `Accuracy drop ${this.financeModels.finance_audit.drop}% > 10%`, time: now });
    else if (this.financeModels.finance_audit.drop > 5)
      this.alerts.push({ severity: 'warning', name: 'Modèle Finance — Attention', message: `Accuracy drop ${this.financeModels.finance_audit.drop}% > 5%`, time: now });

    this.driftScores.forEach(d => {
      if (d.score > 0.7) this.alerts.push({ severity: 'critical', name: `Drift Critique — ${d.feature}`, message: `Score ${d.score} > seuil 0.7`, time: now });
      else if (d.score > 0.4) this.alerts.push({ severity: 'warning', name: `Drift Détecté — ${d.feature}`, message: `Score ${d.score} > seuil 0.4`, time: now });
    });
  }

  queryPrometheus(query: string) {
    return this.http.get(`${this.prometheusUrl}/query`, { params: { query } });
  }

  getAccuracyLabel(acc: number): string {
    if (acc >= 0.85) return 'Excellent';
    if (acc >= 0.75) return 'Bon';
    if (acc >= 0.65) return 'Moyen';
    return 'Faible';
  }

  switchPowerBIPage(page: string) {
    this.activePowerBIPage = page;
    this.powerBIUrl = this.sanitizer.bypassSecurityTrustResourceUrl(POWERBI_PAGES[page]);
  }

  getDriftColor(score: number): string {
    if (score > 0.7) return '#dc2626';
    if (score > 0.4) return '#d97706';
    return '#16a34a';
  }

  getDriftBarWidth(score: number): string {
    return Math.min(score * 100, 100) + '%';
  }

  getBarWidth(count: number): string {
    const max = Math.max(...this.recentPredictions.map(p => p.count), 1);
    return Math.min((count / max) * 100, 100) + '%';
  }

  getAccuracyPct(acc: number): string {
    return (acc * 100).toFixed(1);
  }

  getFinanceModelKeys(): string[] {
    return Object.keys(this.financeModels);
  }
}