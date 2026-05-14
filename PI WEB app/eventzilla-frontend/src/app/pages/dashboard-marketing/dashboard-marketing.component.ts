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

const POWERBI_MARKETING_URL =
  'https://app.fabric.microsoft.com/reportEmbed?reportId=0e37afac-90c4-4d30-92db-8d26c7514f00&autoAuth=true&ctid=604f1a96-cbe8-43f8-abbf-f8eaf5d85730&pageName=Marketing&filterPaneEnabled=false&navContentPaneEnabled=false';

@Component({
  selector: 'app-dashboard-marketing',
  standalone: true,
  imports: [CommonModule, FormsModule, LayoutComponent],
  templateUrl: './dashboard-marketing.component.html',
  styleUrls: ['./dashboard-marketing.component.css']
})
export class DashboardMarketingComponent implements OnInit, OnDestroy {
  user: any = null;
  activeTab = 'accueil'; // Default tab changed to accueil
  apiStatus = 'checking';

  // ── Accueil Properties ───────────────────────────────
  todayLabel = '';
  kpiReady = false;

  navItems = [
    { label: 'Accueil', icon: '🏠', tab: 'accueil' },
    { label: "Coût d'Acquisition", icon: '🎯', tab: 'classification' },
    { label: 'Taux de Conversion', icon: '🔄', tab: 'regression' },
    { label: 'Canaux Marketing', icon: '📦', tab: 'clustering' },
    { label: 'Prévisions CAC', icon: '📈', tab: 'forecast' },
    { label: 'Tableau de Bord', icon: '📊', tab: 'powerbi' },
  ];

  mktChannels = [
    { name: 'Social', val: 72, color: '#ec4899' },
    { name: 'SEA', val: 58, color: '#8b5cf6' },
    { name: 'Email', val: 45, color: '#f59e0b' },
    { name: 'Display', val: 38, color: '#3b82f6' },
    { name: 'Referral', val: 25, color: '#10b981' },
  ];

  mktEvents = [
    { title: 'CAC optimisé — campagne Insta', time: 'Il y a 15 min', color: '#ec4899', tag: 'CAC' },
    { title: 'Lead scoring mis à jour', time: 'Il y a 1h', color: '#8b5cf6', tag: 'ML' },
    { title: 'Conversion SEA : +3.1%', time: 'Il y a 2h', color: '#10b981', tag: '↑ CVR' },
    { title: 'Prévision CAC mai générée', time: 'Hier 16h', color: '#3b82f6', tag: 'ARIMA' },
    { title: 'Segmentation canaux terminée', time: 'Hier 11h', color: '#f59e0b', tag: 'Segment' },
  ];

  powerBIUrl: SafeResourceUrl;

  // ── Formulaire Classification (CAC) ──────────────────
  clfForm = {
    marketing_spend: 15000,
    revenue: 80000,
    new_users: 500,
    leads_generated: 120,
    service_price: 4000,
    budget: 40000,
    roi_marketing: 5.3,
    taux_conversion_leads: 0.25,
    budget_deviation: 0.05,
    conversion_rate: 0.18,
    bookings: 30,
    top_lead_type: 'Social',
    event_type: 'CORPORATE',
    nom_categorie: 'Venue',
    service_type: 'CATERING',
    city: 'Tunis',
    month: 6,
    quarter: 2,
    year: 2024
  };
  clfResult: any = null;
  clfLoading = false;

  // ── Formulaire Régression (Taux Conversion) ──────────
  regForm = {
    marketing_spend: 15000,
    revenue: 80000,
    new_users: 500,
    leads_generated: 120,
    service_price: 4000,
    budget: 40000,
    roi_marketing: 5.3,
    taux_conversion_leads: 0.25,
    budget_deviation: 0.05,
    bookings: 30,
    total_capacity: 200,
    top_lead_type: 'Social',
    event_type: 'CORPORATE',
    nom_categorie: 'Venue',
    service_type: 'CATERING',
    city: 'Tunis',
    month: 6,
    quarter: 2,
    year: 2024
  };
  regResult: any = null;
  regLoading = false;

  // ── Formulaire Clustering (Segmentation Canaux) ──────
  clustForm = {
    marketing_spend: 15000,
    revenue: 80000,
    new_users: 500,
    leads_generated: 120,
    conversion_rate: 0.18,
    cac: 125,
    roi_marketing: 5.3,
    taux_conversion_leads: 0.25
  };
  clustResult: any = null;
  clustLoading = false;

  // ── Listes de choix ──────────────────────────────────
  EVENT_TYPES = ['BIRTHDAY', 'CONFERENCE', 'CORPORATE', 'GALA', 'PRIVATE PARTY', 'WEDDING'];
  CATEGORIES = ['Catering', 'Decoration', 'Entertainment', 'Venue'];
  SERVICE_TYPES = ['CATERING', 'DECORATION', 'DJ', 'PHOTOGRAPHY', 'VENUE'];
  CITIES = ['Tunis', 'Ariana', 'Ben arous', 'Sousse', 'Sfax', 'Monastir', 'Nabeul', 'Hammamet', 'La marsa', 'Djerba'];
  LEAD_TYPES = ['Email', 'Phone', 'Social', 'Walk-in'];

  // ── MLOps ─────────────────────────────────────────────
  mlopsLoading = false;
  mlopsError = false;
  mlopsMetrics = { totalRequests: 0, requestRate: '0', errorRate: '0', p95Latency: '0' };
  marketingModels: Record<string, { accuracy: number; baseline: number; drop: number; label: string }> = {
    marketing_clf: { accuracy: 0.85, baseline: 0.85, drop: 0, label: 'Bon' },
    marketing_reg: { accuracy: 0.83, baseline: 0.83, drop: 0, label: 'Bon' },
    marketing_clust: { accuracy: 0.78, baseline: 0.78, drop: 0, label: 'Bon' }
  };
  driftScores: { feature: string; score: number; status: string }[] = [];
  recentPredictions: { model: string; label: string; count: number }[] = [];
  alerts: { severity: string; name: string; message: string; time: string }[] = [];

  private refreshInterval: any;
  private prometheusUrl = '/prometheus/api/v1';

  constructor(
    private auth: AuthService,
    private ml: MlService,
    private http: HttpClient,
    private router: Router,
    private sanitizer: DomSanitizer,
    private notif: NotificationService
  ) {
    this.powerBIUrl = this.sanitizer.bypassSecurityTrustResourceUrl(POWERBI_MARKETING_URL);
  }

  ngOnInit() {
    this.user = this.auth.getUser();
    if (!this.user) { this.router.navigate(['/login']); return; }

    // Accueil initializations
    this.todayLabel = new Date().toLocaleDateString('fr-FR', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
    setTimeout(() => this.kpiReady = true, 400);

    this.ml.healthCheck().subscribe({
      next: () => (this.apiStatus = 'online'),
      error: () => (this.apiStatus = 'offline')
    });
    this.loadMlopsMetrics();
    this.refreshInterval = setInterval(() => this.loadMlopsMetrics(), 15000);
  }

  ngOnDestroy() {
    if (this.refreshInterval) clearInterval(this.refreshInterval);
  }

  logout() { this.auth.logout(); }
  setTab(tab: string) {
    this.activeTab = tab;
    if (tab === 'forecast' && !this.forecastResult) this.loadForecast();
  }

  // ── Forecast ─────────────────────────────────────────
  forecastResult: any = null;
  forecastLoading = false;

  loadForecast() {
    this.forecastLoading = true;
    this.forecastResult = null;
    this.ml.marketingForecast().subscribe({
      next: (res: any) => {
        this.forecastResult = res;
        this.forecastLoading = false;
        const nb = res?.forecast?.previsions?.length ?? 0;
        this.notif.add('info', 'Forecast ARIMA', `${nb} mois de prévisions chargés`, 'Marketing');
      },
      error: (err) => {
        this.forecastResult = { error: err?.error?.error || 'Erreur API Marketing' };
        this.forecastLoading = false;
        this.notif.predictionError('Forecast ARIMA', 'Marketing');
      }
    });
  }

  // ── Prédictions ──────────────────────────────────────
  predictClassification() {
    this.clfLoading = true;
    this.clfResult = null;
    this.ml.marketingClassification(this.clfForm).subscribe({
      next: (res: any) => {
        this.clfResult = res;
        this.clfLoading = false;
        this.notif.predictionSuccess('CAC Marketing', res.label, 'Marketing');
      },
      error: (err) => {
        this.clfResult = { error: err?.error?.error || 'Erreur API Marketing' };
        this.clfLoading = false;
        this.notif.predictionError('CAC Marketing', 'Marketing');
      }
    });
  }

  predictRegression() {
    this.regLoading = true;
    this.regResult = null;
    this.ml.marketingRegression(this.regForm).subscribe({
      next: (res: any) => {
        this.regResult = res;
        this.regLoading = false;
        const pct = ((res.predicted_conversion_rate ?? 0) * 100).toFixed(1);
        this.notif.predictionSuccess('Conversion Marketing', `${pct}%`, 'Marketing');
      },
      error: (err) => {
        this.regResult = { error: err?.error?.error || 'Erreur API Marketing' };
        this.regLoading = false;
        this.notif.predictionError('Conversion Marketing', 'Marketing');
      }
    });
  }

  predictClustering() {
    this.clustLoading = true;
    this.clustResult = null;
    this.ml.marketingClustering(this.clustForm).subscribe({
      next: (res: any) => {
        this.clustResult = res;
        this.clustLoading = false;
        this.notif.predictionSuccess('Segmentation Canal', res.canal_label || res.label || `Cluster ${res.cluster}`, 'Marketing');
      },
      error: (err) => {
        this.clustResult = { error: err?.error?.error || 'Erreur API Marketing' };
        this.clustLoading = false;
        this.notif.predictionError('Segmentation Canal', 'Marketing');
      }
    });
  }

  // ── Helpers affichage ────────────────────────────────
  getCacClass(): string {
    if (!this.clfResult) return '';
    const label = (this.clfResult.label || '').toLowerCase();
    if (label.includes('faible') || label.includes('bon')) return 'high';
    if (label.includes('eleve') || label.includes('élevé')) return 'low';
    return 'medium';
  }

  getConversionClass(): string {
    if (!this.regResult) return '';
    const rate = this.regResult.predicted_conversion_rate ?? 0;
    if (rate >= 0.3) return 'high';
    if (rate >= 0.1) return 'medium';
    return 'low';
  }

  getSegmentClass(): string {
    if (!this.clustResult) return '';
    const label = (this.clustResult.canal_label || '').toLowerCase();
    if (label.includes('premium') || label.includes('fort')) return 'premium';
    if (label.includes('moyen') || label.includes('correct')) return 'standard';
    return 'basic';
  }

  // ── MLOps ─────────────────────────────────────────────
  loadMlopsMetrics() {
    this.mlopsLoading = true;
    this.mlopsError = false;

    this.queryPrometheus('sum(eventzilla_requests_total)').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.mlopsMetrics.totalRequests = Math.round(parseFloat(val));
      },
      error: () => { this.mlopsError = true; this.mlopsLoading = false; }
    });

    this.queryPrometheus('sum(rate(eventzilla_requests_total[1m]))').subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val) this.mlopsMetrics.requestRate = parseFloat(val).toFixed(3);
        this.mlopsLoading = false;
      },
      error: () => { this.mlopsError = true; this.mlopsLoading = false; }
    });

    this.queryPrometheus(
      'sum(rate(eventzilla_requests_total{status=~"5.."}[2m])) / sum(rate(eventzilla_requests_total[2m]))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        const rate = isNaN(parseFloat(val)) ? 0 : parseFloat(val) * 100;
        this.mlopsMetrics.errorRate = rate.toFixed(1);
      }
    });

    this.queryPrometheus(
      'histogram_quantile(0.95, sum(rate(eventzilla_request_duration_seconds_bucket{endpoint=~"/marketing.*"}[1m])) by (le))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val && !isNaN(parseFloat(val)))
          this.mlopsMetrics.p95Latency = (parseFloat(val) * 1000).toFixed(0);
      }
    });

    this.queryPrometheus(
      'sum by (model_type, result_label) (eventzilla_predictions_total{model_type=~"marketing.*"})'
    ).subscribe({
      next: (res: any) => {
        if (res?.data?.result) {
          this.recentPredictions = res.data.result
            .filter((r: any) => Math.round(parseFloat(r.value[1])) > 0)
            .map((r: any) => ({
              model: r.metric.model_type,
              label: r.metric.result_label,
              count: Math.round(parseFloat(r.value[1]))
            }));
        }
      }
    });

    this.queryPrometheus('eventzilla_drift_score').subscribe({
      next: (res: any) => {
        if (res?.data?.result) {
          this.driftScores = res.data.result.map((r: any) => {
            const score = parseFloat(r.value[1]);
            return { feature: r.metric.feature, score: parseFloat(score.toFixed(3)), status: score > 0.7 ? 'critical' : score > 0.4 ? 'warning' : 'ok' };
          });
          this.buildAlerts();
        }
      }
    });

    ['marketing_clf', 'marketing_reg'].forEach((modelType) => {
      this.queryPrometheus(`eventzilla_model_accuracy_current{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          const acc = val ? parseFloat(val) : 0;
          this.marketingModels[modelType].accuracy = acc > 0 ? acc : this.marketingModels[modelType].baseline;
          this.marketingModels[modelType].label = this.getAccuracyLabel(this.marketingModels[modelType].accuracy);
        }
      });
      this.queryPrometheus(`eventzilla_accuracy_drop{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          if (val) this.marketingModels[modelType].drop = parseFloat(parseFloat(val).toFixed(2));
        }
      });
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
    this.driftScores.forEach((d) => {
      if (d.score > 0.7) this.alerts.push({ severity: 'critical', name: `Drift — ${d.feature}`, message: `Score ${d.score} > 0.7`, time: now });
      else if (d.score > 0.4) this.alerts.push({ severity: 'warning', name: `Drift — ${d.feature}`, message: `Score ${d.score} > 0.4`, time: now });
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

  getDriftColor(score: number): string {
    if (score > 0.7) return '#dc2626';
    if (score > 0.4) return '#d97706';
    return '#16a34a';
  }

  getDriftBarWidth(score: number): string { return Math.min(score * 100, 100) + '%'; }

  getBarWidth(count: number): string {
    const max = Math.max(...this.recentPredictions.map((p) => p.count), 1);
    return Math.min((count / max) * 100, 100) + '%';
  }

  getAccuracyPct(acc: number): string { return (acc * 100).toFixed(1); }
  getMarketingModelKeys(): string[] { return Object.keys(this.marketingModels); }
}