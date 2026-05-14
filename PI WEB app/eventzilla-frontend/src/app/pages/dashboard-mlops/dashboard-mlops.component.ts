import { Component, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { AuthService } from '../../services/auth.service';
import { LayoutComponent } from '../../shared/layout/layout.component';

const API_URL = '/api';

@Component({
  selector: 'app-dashboard-mlops',
  standalone: true,
  imports: [CommonModule, LayoutComponent],
  templateUrl: './dashboard-mlops.component.html',
  styleUrls: ['./dashboard-mlops.component.css']
})
export class DashboardMlopsComponent implements OnInit, OnDestroy {
  user: any = null;
  activeTab = 'traffic';
  apiStatus = 'checking';

  navItems = [
    { label: 'Activité',           icon: '📊', tab: 'traffic' },
    { label: 'Algorithmes',        icon: '🤖', tab: 'models' },
    { label: 'Qualité Données',    icon: '🌊', tab: 'drift' },
    { label: 'Alertes',            icon: '🚨', tab: 'alerts' },
    { label: 'Outils Techniques',  icon: '🔗', tab: 'tools' },
  ];

  // ── Métriques ─────────────────────────────────────────
  metrics: any = {
    totalRequests: 0,
    requestRate: '0',
    errorRate: '0',
    p95Latency: '0',
    activeRequests: 0,
  };

  // ── Modèles — tous les rôles ──────────────────────────
  models: Record<string, { accuracy: number; baseline: number; drop: number; label: string; role: string }> = {
    classification:  { accuracy: 0, baseline: 0.88, drop: 0, label: '--', role: 'Qualité' },
    regression:      { accuracy: 0, baseline: 0.85, drop: 0, label: '--', role: 'Qualité' },
    clustering:      { accuracy: 0, baseline: 0.35, drop: 0, label: '--', role: 'Qualité' },
    produit_clf:     { accuracy: 0, baseline: 0.87, drop: 0, label: '--', role: 'Produit' },
    finance_audit:   { accuracy: 0, baseline: 0.90, drop: 0, label: '--', role: 'Finance' },
    marketing_clf:   { accuracy: 0, baseline: 0.85, drop: 0, label: '--', role: 'Marketing' },
    marketing_reg:   { accuracy: 0, baseline: 0.83, drop: 0, label: '--', role: 'Marketing' },
  };

  // ── Drift ─────────────────────────────────────────────
  driftScores: { feature: string; score: number; status: string }[] = [];

  // ── Alertes ───────────────────────────────────────────
  alerts: { severity: string; name: string; message: string; time: string }[] = [];

  // ── Historique sparklines ─────────────────────────────
  trafficHistory: number[] = [];
  latencyHistory: number[] = [];
  errorHistory:   number[] = [];

  // ── Prédictions récentes ──────────────────────────────
  recentPredictions: { model: string; label: string; count: number }[] = [];

  private refreshInterval: any;
  private prometheusUrl = '/prometheus/api/v1';

  constructor(
    private auth: AuthService,
    private http: HttpClient,
    private router: Router
  ) {}

  ngOnInit() {
    this.user = this.auth.getUser();
    if (!this.user) { this.router.navigate(['/login']); return; }
    this.checkApiHealth();
    this.loadAllMetrics();
    this.refreshInterval = setInterval(() => this.loadAllMetrics(), 10000);
  }

  ngOnDestroy() {
    if (this.refreshInterval) clearInterval(this.refreshInterval);
  }

  logout() { this.auth.logout(); }
  setTab(tab: string) { this.activeTab = tab; }

  checkApiHealth() {
    this.http.get(`${API_URL}/health`).subscribe({
      next: () => this.apiStatus = 'online',
      error: () => this.apiStatus = 'offline'
    });
  }

  loadAllMetrics() {
    this.loadTrafficMetrics();
    this.loadModelMetrics();
    this.loadDriftMetrics();
  }

  // ── Traffic ───────────────────────────────────────────
  loadTrafficMetrics() {
    this.queryPrometheus('sum(eventzilla_requests_total)').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.metrics.totalRequests = Math.round(parseFloat(val));
      }
    });

    this.queryPrometheus('sum(rate(eventzilla_requests_total[1m]))').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) {
          this.metrics.requestRate = parseFloat(val).toFixed(3);
          this.trafficHistory = [...this.trafficHistory.slice(-9), parseFloat(val)];
        }
      }
    });

    this.queryPrometheus(
      'sum(rate(eventzilla_requests_total{status=~"5.."}[2m])) / sum(rate(eventzilla_requests_total[2m]))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        const rate = isNaN(parseFloat(val)) ? 0 : parseFloat(val) * 100;
        this.metrics.errorRate = rate.toFixed(1);
        this.errorHistory = [...this.errorHistory.slice(-9), rate];
      }
    });

    this.queryPrometheus(
      'histogram_quantile(0.95, sum(rate(eventzilla_request_duration_seconds_bucket[1m])) by (le))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val && !isNaN(parseFloat(val))) {
          this.metrics.p95Latency = (parseFloat(val) * 1000).toFixed(1);
          this.latencyHistory = [...this.latencyHistory.slice(-9), parseFloat(val) * 1000];
        }
      }
    });

    this.queryPrometheus('eventzilla_active_requests').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.metrics.activeRequests = parseInt(val);
      }
    });
  }

  // ── Modèles ───────────────────────────────────────────
  loadModelMetrics() {
    Object.keys(this.models).forEach(modelType => {
      this.queryPrometheus(`eventzilla_model_accuracy_current{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          if (val) {
            this.models[modelType].accuracy = parseFloat(val);
            this.models[modelType].label = this.getAccuracyLabel(parseFloat(val));
          }
        }
      });

      this.queryPrometheus(`eventzilla_accuracy_drop{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          if (val) {
            this.models[modelType].drop = parseFloat(parseFloat(val).toFixed(2));
            this.checkModelAlert(modelType, this.models[modelType].drop);
          }
        }
      });
    });

    this.queryPrometheus('sum by (model_type, result_label) (eventzilla_predictions_total)').subscribe({
      next: (res: any) => {
        if (res?.data?.result) {
          this.recentPredictions = res.data.result
            .filter((r: any) => Math.round(parseFloat(r.value[1])) > 0)
            .map((r: any) => ({
              model: r.metric.model_type,
              label: r.metric.result_label,
              count: Math.round(parseFloat(r.value[1]))
            })).slice(0, 10);
        }
      }
    });
  }

  // ── Drift ─────────────────────────────────────────────
  loadDriftMetrics() {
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
          this.driftScores.forEach(d => {
            if (d.score > 0.7) this.addAlert('critical', `Drift Critique — ${d.feature}`, `Score ${d.score} > 0.7`);
            else if (d.score > 0.4) this.addAlert('warning', `Drift — ${d.feature}`, `Score ${d.score} > 0.4`);
          });
        }
      }
    });
  }

  checkModelAlert(model: string, drop: number) {
    if (drop > 10) this.addAlert('critical', `Dégradation Critique — ${model}`, `Accuracy drop ${drop}% > 10%`);
    else if (drop > 5) this.addAlert('warning', `Dégradation — ${model}`, `Accuracy drop ${drop}% > 5%`);
  }

  addAlert(severity: string, name: string, message: string) {
    const now = new Date().toLocaleTimeString('fr-FR');
    if (!this.alerts.find(a => a.name === name)) {
      this.alerts.unshift({ severity, name, message, time: now });
      this.alerts = this.alerts.slice(0, 12);
    }
  }

  queryPrometheus(query: string) {
    return this.http.get(`${this.prometheusUrl}/query`, { params: { query } });
  }

  // ── Helpers ───────────────────────────────────────────
  getAccuracyLabel(acc: number): string {
    if (acc >= 0.85) return 'Excellent';
    if (acc >= 0.75) return 'Bon';
    if (acc >= 0.65) return 'Moyen';
    return 'Faible';
  }

  getAccuracyColor(acc: number): string {
    if (acc >= 0.85) return '#10b981';
    if (acc >= 0.75) return '#f59e0b';
    return '#ef4444';
  }

  getDriftColor(score: number): string {
    if (score > 0.7) return '#ef4444';
    if (score > 0.4) return '#f59e0b';
    return '#10b981';
  }

  getBarWidth(value: number, max: number): string {
    return Math.min((value / max) * 100, 100) + '%';
  }

  getAccuracyPct(acc: number): string {
    return (acc * 100).toFixed(1);
  }

  getSparkline(data: number[]): string {
    if (data.length < 2) return '';
    const max = Math.max(...data, 1);
    const min = Math.min(...data, 0);
    const range = max - min || 1;
    const w = 100, h = 32;
    const points = data.map((v, i) => {
      const x = (i / (data.length - 1)) * w;
      const y = h - ((v - min) / range) * h;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    return `M ${points.join(' L ')}`;
  }

  getModelKeys(): string[] { return Object.keys(this.models); }

  getModelRole(modelKey: string): string {
    return this.models[modelKey]?.role ?? '';
  }

  getFirstPredCount(): number {
    return this.recentPredictions.length > 0 ? this.recentPredictions[0].count : 1;
  }

  getRoleColor(role: string): string {
    const map: Record<string, string> = {
      'Qualité': '#6366f1', 'Finance': '#10b981',
      'Produit': '#f59e0b', 'Marketing': '#ec4899'
    };
    return map[role] || '#6366f1';
  }

  getRoleBg(role: string): string {
    const map: Record<string, string> = {
      'Qualité': '#e0e7ff', 'Finance': '#d1fae5',
      'Produit': '#fef3c7', 'Marketing': '#fce7f3'
    };
    return map[role] || '#e0e7ff';
  }

  getAlertCount(severity: string): number {
    return this.alerts.filter(a => a.severity === severity).length;
  }
}
