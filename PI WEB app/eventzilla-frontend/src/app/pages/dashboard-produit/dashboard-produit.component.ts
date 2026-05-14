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

const POWERBI_PRODUIT_URL = 'https://app.fabric.microsoft.com/reportEmbed?reportId=0e37afac-90c4-4d30-92db-8d26c7514f00&autoAuth=true&ctid=604f1a96-cbe8-43f8-abbf-f8eaf5d85730&pageName=Product_Engagment&filterPaneEnabled=false&navContentPaneEnabled=false';

@Component({
  selector: 'app-dashboard-produit',
  standalone: true,
  imports: [CommonModule, FormsModule, LayoutComponent],
  templateUrl: './dashboard-produit.component.html',
  styleUrls: ['./dashboard-produit.component.css']
})
export class DashboardProduitComponent implements OnInit, OnDestroy {
  user: any = null;
  activeTab = 'accueil';
  apiStatus = 'checking';

  navItems = [
    { label: 'Accueil', icon: '🏠', tab: 'accueil' },
    { label: 'Confirmation Réservation', icon: '✅', tab: 'classification' },
    { label: 'Estimation Prix', icon: '💰', tab: 'regression' },
    { label: 'Segment de Marché', icon: '🎯', tab: 'clustering' },
    { label: 'Tableau de Bord', icon: '📊', tab: 'powerbi' },
  ];

  // ── Accueil Data ──
  todayLabel = '';
  kpiReady = false;

  produitEvents = [
    { label: 'Wedding', val: 82 }, { label: 'Corp.', val: 68 },
    { label: 'Gala', val: 74 }, { label: 'B\'Day', val: 55 },
    { label: 'Conf.', val: 61 },
  ];

  produitFeed = [
    { title: 'Réservation #2041 confirmée', time: 'Il y a 8 min', color: '#f59e0b', tag: '✓ OK' },
    { title: 'Prix gala estimé: 4200 TND', time: 'Il y a 30 min', color: '#6366f1', tag: 'Prix' },
    { title: 'Segment Premium: +12 clients', time: 'Il y a 1h30', color: '#10b981', tag: 'Seg.' },
    { title: 'Annulation Réf#1987 traitée', time: 'Il y a 3h', color: '#ef4444', tag: 'Annul.' },
    { title: 'Pipeline MLOps v2 déployé', time: 'Hier 10h', color: '#8b5cf6', tag: 'MLOps' },
  ];

  // ── Power BI ──
  powerBIUrl: SafeResourceUrl;

  // Encodings based on MLOps v2 index.html
  EVENT_TYPES = [
    { label: 'Birthday', value: 0 },
    { label: 'Conference', value: 1 },
    { label: 'Corporate', value: 2 },
    { label: 'Gala', value: 3 },
    { label: 'Wedding', value: 4 }
  ];
  SUBCATEGORIES = [
    { label: 'Budget', value: 0 },
    { label: 'Premium', value: 1 },
    { label: 'Standard', value: 2 }
  ];
  SERVICE_TYPES = [
    { label: 'Catering', value: 0 },
    { label: 'Decoration', value: 1 },
    { label: 'Music', value: 2 },
    { label: 'Photography', value: 3 },
    { label: 'Security', value: 4 }
  ];
  CITIES = [
    { label: 'Bizerte', value: 0 },
    { label: 'Nabeul', value: 1 },
    { label: 'Sfax', value: 2 },
    { label: 'Sousse', value: 3 },
    { label: 'Tunis', value: 4 }
  ];
  MONTHS = [
    { label: 'January', value: 1 }, { label: 'February', value: 2 },
    { label: 'March', value: 3 }, { label: 'April', value: 4 },
    { label: 'May', value: 5 }, { label: 'June', value: 6 },
    { label: 'July', value: 7 }, { label: 'August', value: 8 },
    { label: 'September', value: 9 }, { label: 'October', value: 10 },
    { label: 'November', value: 11 }, { label: 'December', value: 12 }
  ];

  form = {
    bookedcount: 15,
    capacity: 200,
    ticket_price: 80,
    budget: 8000,
    month: 6,
    quarter: 2,
    year: 2024,
    avg_provider_rating: 4.2,
    avg_resolution_days: 3.0,
    service_type_enc: 3, // Photography
    city_enc: 4,         // Tunis
    event_type_enc: 4,   // Wedding
    subcategory_enc: 1   // Premium
  };

  clfResult: any = null; clfLoading = false;
  regResult: any = null; regLoading = false;
  clustResult: any = null; clustLoading = false;

  // ── MLOps ─────────────────────────────────────────────
  mlopsLoading = false;
  mlopsError = false;

  mlopsMetrics = {
    totalRequests: 0,
    requestRate: '0',
    errorRate: '0',
    p95Latency: '0'
  };

  produitModels: Record<string, { accuracy: number; baseline: number; drop: number; label: string }> = {
    produit_clf: { accuracy: 0.87, baseline: 0.87, drop: 0, label: 'Bon' },
    produit_reg: { accuracy: 0.99, baseline: 0.99, drop: 0, label: 'Excellent' },
    produit_clust: { accuracy: 0.47, baseline: 0.47, drop: 0, label: 'Moyen' },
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
    this.powerBIUrl = this.sanitizer.bypassSecurityTrustResourceUrl(POWERBI_PRODUIT_URL);
  }

  ngOnInit() {
    this.user = this.auth.getUser();
    if (!this.user) { this.router.navigate(['/login']); return; }

    // Init for Accueil Tab
    this.todayLabel = new Date().toLocaleDateString('fr-FR', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
    setTimeout(() => this.kpiReady = true, 400);

    this.ml.healthCheck().subscribe({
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

  // ── Prédictions ──────────────────────────────────────
  predictClassification() {
    this.clfLoading = true; this.clfResult = null;
    this.ml.produitClassification(this.form).subscribe({
      next: (res) => {
        this.clfResult = res; this.clfLoading = false;
        this.notif.predictionSuccess('Confirmation Produit', res.label, 'Produit');
      },
      error: () => {
        this.clfResult = { error: 'Erreur API Produit' }; this.clfLoading = false;
        this.notif.predictionError('Confirmation Produit', 'Produit');
      }
    });
  }

  predictRegression() {
    this.regLoading = true; this.regResult = null;
    this.ml.produitRegression(this.form).subscribe({
      next: (res) => {
        this.regResult = res; this.regLoading = false;
        this.notif.predictionSuccess('Prix Service', `${res.predicted_price_tnd?.toFixed(0)} TND`, 'Produit');
      },
      error: () => {
        this.regResult = { error: 'Erreur API Produit' }; this.regLoading = false;
        this.notif.predictionError('Prix Service', 'Produit');
      }
    });
  }

  predictClustering() {
    this.clustLoading = true; this.clustResult = null;
    this.ml.produitClustering(this.form).subscribe({
      next: (res) => {
        this.clustResult = res; this.clustLoading = false;
        const profileStr = res.profile ? ` [${res.profile}]` : '';
        this.notif.predictionSuccess('Segment Marché', `Cluster ${res.kmeans_cluster}${profileStr}`, 'Produit');
      },
      error: () => {
        this.clustResult = { error: 'Erreur API Produit' }; this.clustLoading = false;
        this.notif.predictionError('Segment Marché', 'Produit');
      }
    });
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
      'histogram_quantile(0.95, sum(rate(eventzilla_request_duration_seconds_bucket{endpoint=~"/produit.*"}[1m])) by (le))'
    ).subscribe({
      next: (res: any) => {
        const val = res?.data?.result?.[0]?.value?.[1];
        if (val && !isNaN(parseFloat(val)))
          this.mlopsMetrics.p95Latency = (parseFloat(val) * 1000).toFixed(0);
      }
    });

    this.queryPrometheus(
      'sum by (model_type, result_label) (eventzilla_predictions_total{model_type=~"produit.*"})'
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

    ['produit_clf', 'produit_reg'].forEach(modelType => {
      this.queryPrometheus(`eventzilla_model_accuracy_current{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          const acc = val ? parseFloat(val) : 0;
          this.produitModels[modelType].accuracy =
            acc > 0 ? acc : this.produitModels[modelType].baseline;
          this.produitModels[modelType].label = this.getAccuracyLabel(
            this.produitModels[modelType].accuracy
          );
        }
      });
      this.queryPrometheus(`eventzilla_accuracy_drop{model_type="${modelType}"}`).subscribe({
        next: (res: any) => {
          const val = res?.data?.result?.[0]?.value?.[1];
          if (val) this.produitModels[modelType].drop = parseFloat(parseFloat(val).toFixed(2));
        }
      });
    });
  }

  buildAlerts() {
    this.alerts = [];
    const errorRate = parseFloat(this.mlopsMetrics.errorRate);
    const latency = parseFloat(this.mlopsMetrics.p95Latency);
    const now = new Date().toLocaleTimeString('fr-FR');
    if (errorRate > 25)
      this.alerts.push({ severity: 'critical', name: 'ErrorRate Critique', message: `Taux d'erreur ${errorRate.toFixed(1)}% > 25%`, time: now });
    else if (errorRate > 10)
      this.alerts.push({ severity: 'warning', name: 'ErrorRate Élevé', message: `Taux d'erreur ${errorRate.toFixed(1)}% > 10%`, time: now });
    if (latency > 3000)
      this.alerts.push({ severity: 'critical', name: 'Latence Critique', message: `P95 ${latency}ms > 3000ms`, time: now });
    else if (latency > 1000)
      this.alerts.push({ severity: 'warning', name: 'Latence Élevée', message: `P95 ${latency}ms > 1000ms`, time: now });
    this.driftScores.forEach(d => {
      if (d.score > 0.7)
        this.alerts.push({ severity: 'critical', name: `Drift — ${d.feature}`, message: `Score ${d.score} > 0.7`, time: now });
      else if (d.score > 0.4)
        this.alerts.push({ severity: 'warning', name: `Drift — ${d.feature}`, message: `Score ${d.score} > 0.4`, time: now });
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

  getProduitModelKeys(): string[] {
    return Object.keys(this.produitModels);
  }
}