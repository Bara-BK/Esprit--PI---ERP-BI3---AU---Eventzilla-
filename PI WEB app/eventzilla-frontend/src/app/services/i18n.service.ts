import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';

export type Lang = 'fr' | 'en' | 'ar';

const TRANSLATIONS: Record<Lang, Record<string, string>> = {
  fr: {
    // Layout
    'nav.navigation':    'Navigation',
    'nav.logout':        'Déconnexion',
    'nav.api_online':    'API En ligne',
    'nav.api_offline':   'API Hors ligne',
    'nav.api_checking':  'Vérification...',
    'theme.dark':        'Passer en mode sombre',
    'theme.light':       'Passer en mode clair',
    // Nav items — Qualité
    'nav.classification': 'Classification',
    'nav.regression':     'Régression',
    'nav.clustering':     'Clustering',
    'nav.mlops':          'MLOps',
    'nav.powerbi':        'Power BI',
    // Nav items — Finance
    'nav.audit':          'Audit BI',
    'nav.forecast':       'Prévisions',
    // Nav items — Produit
    'nav.confirmation':   'Confirmation',
    'nav.prix_service':   'Prix Service',
    'nav.segment_marche': 'Segment Marché',
    // Nav items — Marketing
    'nav.cac':            'CAC Prédiction',
    'nav.conversion':     'Taux Conversion',
    'nav.segmentation':   'Segmentation',
    'nav.prevision':      'Prévision ARIMA',
    // Common buttons
    'btn.predict':        'Prédire',
    'btn.analyze':        'Analyser',
    'btn.calculate':      'Calculer ROI',
    'btn.refresh':        'Actualiser',
    'btn.load':           'Charger Prévisions',
    'btn.loading':        'Chargement...',
    'btn.analyzing':      'Analyse...',
    'btn.calculating':    'Calcul...',
    // Labels
    'lbl.model':          'Modèle',
    'lbl.result':         'Résultat',
    'lbl.probability':    'Probabilité',
    'lbl.month':          'Mois',
    'lbl.quarter':        'Trimestre',
    'lbl.city':           'Ville',
    'lbl.baseline':       'Baseline',
    // MLOps
    'mlops.title':        'Monitoring MLOps',
    'mlops.subtitle':     'Métriques temps réel',
    'mlops.total_req':    'Requêtes Totales',
    'mlops.req_rate':     'Taux de Requêtes',
    'mlops.error_rate':   "Taux d'Erreur",
    'mlops.latency':      'Latence P95',
    'mlops.model_health': 'Santé des Modèles',
    'mlops.drift':        'Data Drift',
    'mlops.predictions':  'Prédictions',
    'mlops.alerts':       'Alertes Actives',
    'mlops.no_alerts':    '✅ Aucune alerte — Système nominal',
    'mlops.no_data':      'Aucune donnée — lancer une prédiction',
    'mlops.refresh':      'Actualiser',
    // Login
    'login.welcome':      'Bienvenue 👋',
    'login.subtitle':     'Connectez-vous à votre espace',
    'login.email':        'Adresse email',
    'login.password':     'Mot de passe',
    'login.btn':          'Se connecter',
    'login.connecting':   'Connexion en cours...',
    'login.error':        'Email ou mot de passe incorrect',
    'login.accounts':     'Comptes disponibles',
    'login.pass_hint':    'Mot de passe',
    // Roles
    'role.qualite':       'Responsable Qualité',
    'role.finance':       'Responsable Finance',
    'role.produit':       'Responsable Produit',
    'role.marketing':     'Responsable Marketing',
  },
  en: {
    'nav.navigation':    'Navigation',
    'nav.logout':        'Logout',
    'nav.api_online':    'API Online',
    'nav.api_offline':   'API Offline',
    'nav.api_checking':  'Checking...',
    'theme.dark':        'Switch to dark mode',
    'theme.light':       'Switch to light mode',
    'nav.classification': 'Classification',
    'nav.regression':     'Regression',
    'nav.clustering':     'Clustering',
    'nav.mlops':          'MLOps',
    'nav.powerbi':        'Power BI',
    'nav.audit':          'BI Audit',
    'nav.forecast':       'Forecast',
    'nav.confirmation':   'Confirmation',
    'nav.prix_service':   'Service Price',
    'nav.segment_marche': 'Market Segment',
    'nav.cac':            'CAC Prediction',
    'nav.conversion':     'Conversion Rate',
    'nav.segmentation':   'Segmentation',
    'nav.prevision':      'ARIMA Forecast',
    'btn.predict':        'Predict',
    'btn.analyze':        'Analyze',
    'btn.calculate':      'Calculate ROI',
    'btn.refresh':        'Refresh',
    'btn.load':           'Load Forecast',
    'btn.loading':        'Loading...',
    'btn.analyzing':      'Analyzing...',
    'btn.calculating':    'Calculating...',
    'lbl.model':          'Model',
    'lbl.result':         'Result',
    'lbl.probability':    'Probability',
    'lbl.month':          'Month',
    'lbl.quarter':        'Quarter',
    'lbl.city':           'City',
    'lbl.baseline':       'Baseline',
    'mlops.title':        'MLOps Monitoring',
    'mlops.subtitle':     'Real-time metrics',
    'mlops.total_req':    'Total Requests',
    'mlops.req_rate':     'Request Rate',
    'mlops.error_rate':   'Error Rate',
    'mlops.latency':      'P95 Latency',
    'mlops.model_health': 'Model Health',
    'mlops.drift':        'Data Drift',
    'mlops.predictions':  'Predictions',
    'mlops.alerts':       'Active Alerts',
    'mlops.no_alerts':    '✅ No alerts — System nominal',
    'mlops.no_data':      'No data — run a prediction first',
    'mlops.refresh':      'Refresh',
    'login.welcome':      'Welcome 👋',
    'login.subtitle':     'Sign in to your workspace',
    'login.email':        'Email address',
    'login.password':     'Password',
    'login.btn':          'Sign in',
    'login.connecting':   'Signing in...',
    'login.error':        'Invalid email or password',
    'login.accounts':     'Available accounts',
    'login.pass_hint':    'Password',
    'role.qualite':       'Quality Manager',
    'role.finance':       'Finance Manager',
    'role.produit':       'Product Manager',
    'role.marketing':     'Marketing Manager',
  },
  ar: {
    'nav.navigation':    'التنقل',
    'nav.logout':        'تسجيل الخروج',
    'nav.api_online':    'API متصل',
    'nav.api_offline':   'API غير متصل',
    'nav.api_checking':  'جارٍ التحقق...',
    'theme.dark':        'الوضع الداكن',
    'theme.light':       'الوضع الفاتح',
    'nav.classification': 'التصنيف',
    'nav.regression':     'الانحدار',
    'nav.clustering':     'التجميع',
    'nav.mlops':          'MLOps',
    'nav.powerbi':        'Power BI',
    'nav.audit':          'تدقيق BI',
    'nav.forecast':       'التوقعات',
    'nav.confirmation':   'التأكيد',
    'nav.prix_service':   'سعر الخدمة',
    'nav.segment_marche': 'شريحة السوق',
    'nav.cac':            'توقع CAC',
    'nav.conversion':     'معدل التحويل',
    'nav.segmentation':   'التجزئة',
    'nav.prevision':      'توقع ARIMA',
    'btn.predict':        'تنبؤ',
    'btn.analyze':        'تحليل',
    'btn.calculate':      'حساب العائد',
    'btn.refresh':        'تحديث',
    'btn.load':           'تحميل التوقعات',
    'btn.loading':        'جارٍ التحميل...',
    'btn.analyzing':      'جارٍ التحليل...',
    'btn.calculating':    'جارٍ الحساب...',
    'lbl.model':          'النموذج',
    'lbl.result':         'النتيجة',
    'lbl.probability':    'الاحتمالية',
    'lbl.month':          'الشهر',
    'lbl.quarter':        'الربع',
    'lbl.city':           'المدينة',
    'lbl.baseline':       'القيمة المرجعية',
    'mlops.title':        'مراقبة MLOps',
    'mlops.subtitle':     'مقاييس في الوقت الفعلي',
    'mlops.total_req':    'إجمالي الطلبات',
    'mlops.req_rate':     'معدل الطلبات',
    'mlops.error_rate':   'معدل الأخطاء',
    'mlops.latency':      'زمن الاستجابة P95',
    'mlops.model_health': 'صحة النماذج',
    'mlops.drift':        'انجراف البيانات',
    'mlops.predictions':  'التنبؤات',
    'mlops.alerts':       'التنبيهات النشطة',
    'mlops.no_alerts':    '✅ لا تنبيهات — النظام مستقر',
    'mlops.no_data':      'لا بيانات — قم بتشغيل تنبؤ أولاً',
    'mlops.refresh':      'تحديث',
    'login.welcome':      'مرحباً 👋',
    'login.subtitle':     'سجّل دخولك إلى مساحتك',
    'login.email':        'البريد الإلكتروني',
    'login.password':     'كلمة المرور',
    'login.btn':          'تسجيل الدخول',
    'login.connecting':   'جارٍ الاتصال...',
    'login.error':        'البريد الإلكتروني أو كلمة المرور غير صحيحة',
    'login.accounts':     'الحسابات المتاحة',
    'login.pass_hint':    'كلمة المرور',
    'role.qualite':       'مسؤول الجودة',
    'role.finance':       'مسؤول المالية',
    'role.produit':       'مسؤول المنتج',
    'role.marketing':     'مسؤول التسويق',
  }
};

@Injectable({ providedIn: 'root' })
export class I18nService {
  private _lang = new BehaviorSubject<Lang>('fr');
  lang$ = this._lang.asObservable();

  constructor() {
    const saved = localStorage.getItem('ez-lang') as Lang;
    if (saved && ['fr', 'en', 'ar'].includes(saved)) {
      this._lang.next(saved);
      this.applyDir(saved);
    }
  }

  get lang(): Lang { return this._lang.value; }

  setLang(lang: Lang) {
    this._lang.next(lang);
    localStorage.setItem('ez-lang', lang);
    this.applyDir(lang);
  }

  t(key: string): string {
    return TRANSLATIONS[this._lang.value]?.[key] ?? TRANSLATIONS['fr'][key] ?? key;
  }

  private applyDir(lang: Lang) {
    document.documentElement.setAttribute('dir', lang === 'ar' ? 'rtl' : 'ltr');
    document.documentElement.setAttribute('lang', lang);
  }
}
