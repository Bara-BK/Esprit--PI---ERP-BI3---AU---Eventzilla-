import { Injectable } from '@angular/core';

export interface ChatMessage {
  id: string;
  role: 'user' | 'bot';
  text: string;
  time: string;
}

// ── Base de connaissances EventZilla ─────────────────────────────────────────
const KB: { patterns: RegExp[]; answer: string }[] = [
  // ── Général ──
  {
    patterns: [/qu.*est.*eventzilla|c.*quoi.*eventzilla|présente.*app|describe.*app|what.*eventzilla/i],
    answer: `**EventZilla** est une plateforme intelligente de gestion d'événements basée sur l'IA.\n\nElle permet à 4 responsables de piloter leur activité grâce à des modèles ML :\n• 🔵 **Qualité** — fiabilité prestataires, gravité réclamations\n• 🟢 **Finance** — audit ROI, prévisions CA\n• 🟡 **Produit** — confirmation réservations, prix services\n• 🩷 **Marketing** — CAC, taux conversion, segmentation canaux`
  },
  // ── Rôles ──
  {
    patterns: [/responsable qualit|dashboard qualit|qualit/i],
    answer: `Le **Responsable Qualité** dispose de 3 modèles ML :\n\n• **Classification** (Random Forest) — prédit si un prestataire est fiable\n• **Régression** (XGBoost) — estime la gravité d'une réclamation (0–5)\n• **Clustering** (KMeans K=8) — segmente les prestataires en 8 profils\n\nIl accède aussi au **MLOps Monitoring** et au **Power BI** qualité.`
  },
  {
    patterns: [/responsable financ|dashboard financ|financ/i],
    answer: `Le **Responsable Finance** dispose de 2 outils :\n\n• **Audit BI** (KMeans) — segmente le ROI marketing (Top / Moyen / Critique)\n• **Prévisions** (Prophet) — génère 6 mois de prévisions CA selon le budget\n\nIl accède aussi au **MLOps Finance** et au **Power BI** finance.`
  },
  {
    patterns: [/responsable produit|dashboard produit|produit/i],
    answer: `Le **Responsable Produit** dispose de 3 modèles ML :\n\n• **Confirmation** (HistGradientBoosting) — prédit si une réservation sera confirmée\n• **Prix Service** (XGBoost, R²=0.99) — estime le prix optimal d'un service\n• **Segment Marché** (GaussianMixture) — identifie le segment de marché\n\nIl accède aussi au **MLOps Produit** et au **Power BI** produit.`
  },
  {
    patterns: [/responsable market|dashboard market|market/i],
    answer: `Le **Responsable Marketing** dispose de 4 outils :\n\n• **CAC Prédiction** (XGBoost) — prédit si le coût d'acquisition est bon ou mauvais\n• **Taux Conversion** (Random Forest) — estime le taux de conversion leads→clients\n• **Segmentation Canaux** (K-Means) — classe les canaux marketing en 3 segments\n• **Prévision ARIMA** — forecast CAC sur 6 mois\n\nIl accède aussi au **MLOps Marketing** et au **Power BI** marketing.`
  },
  // ── Connexion ──
  {
    patterns: [/connect|login|mot de passe|password|email|compte|identifiant/i],
    answer: `Pour vous connecter à EventZilla :\n\n| Rôle | Email |\n|------|-------|\n| Qualité | qualite@eventzilla.com |\n| Finance | finance@eventzilla.com |\n| Produit | produit@eventzilla.com |\n| Marketing | marketing@eventzilla.com |\n\n🔑 Mot de passe unique : **eventzilla123**`
  },
  // ── MLOps ──
  {
    patterns: [/mlops|prometheus|grafana|monitoring|drift|accuracy|métriques/i],
    answer: `Le **MLOps Monitoring** surveille en temps réel :\n\n• 📊 **Traffic** — requêtes totales, taux req/s, taux d'erreur, latence P95\n• 🤖 **Santé modèles** — accuracy vs baseline, accuracy drop\n• 🌊 **Data Drift** — détection de dérive des features (seuils 40% / 70%)\n• 🚨 **Alertes** — dégradation modèle, drift critique, latence élevée\n\nLes métriques viennent de **Prometheus** (port 9090) via Flask (/metrics).`
  },
  // ── Power BI ──
  {
    patterns: [/power.?bi|rapport|dashboard.*bi|bi.*dashboard/i],
    answer: `Chaque dashboard intègre un **rapport Power BI** Microsoft Fabric :\n\n• Qualité → analyse des prestataires et réclamations\n• Finance → analyse financière et ROI\n• Produit → analyse des réservations et prix\n• Marketing → analyse des campagnes et canaux\n\nCliquez sur **"🔗 Plein écran"** pour ouvrir le rapport en plein écran.`
  },
  // ── Prédiction ──
  {
    patterns: [/prédiction|prediction|comment.*prédire|faire.*prédiction|utiliser.*modèle/i],
    answer: `Pour faire une prédiction :\n\n1. Connectez-vous avec votre compte\n2. Allez dans l'onglet correspondant (ex: Classification)\n3. Remplissez le formulaire avec vos données\n4. Cliquez sur le bouton **Prédire**\n5. Le résultat s'affiche avec le label, la probabilité et le modèle utilisé\n\n💡 Une **notification** apparaît automatiquement après chaque prédiction.`
  },
  // ── Notifications ──
  {
    patterns: [/notification|cloche|alerte.*dashboard/i],
    answer: `Le système de **notifications** fonctionne ainsi :\n\n• 🔔 La cloche en haut à droite affiche le nombre de notifications non lues\n• Chaque prédiction réussie génère une notification ✅\n• Chaque erreur génère une notification ❌\n• Les notifications sont **filtrées par rôle** — chaque responsable voit uniquement les siennes\n• Cliquez sur la cloche pour voir la liste, cliquez sur une notif pour la marquer lue`
  },
  // ── Dark mode / langue ──
  {
    patterns: [/dark.?mode|mode.?sombre|thème|theme|nuit/i],
    answer: `Le bouton **🌙/☀️** dans la topbar permet de basculer entre :\n• Mode clair (par défaut)\n• Mode sombre\n\nLe choix est sauvegardé automatiquement dans le navigateur.`
  },
  {
    patterns: [/langue|language|traduction|translation|arabe|anglais|français/i],
    answer: `EventZilla supporte **3 langues** :\n\n• 🇫🇷 Français (par défaut)\n• 🇬🇧 English\n• 🇹🇳 العربية (avec support RTL)\n\nCliquez sur le bouton de langue dans la topbar pour changer. Le choix est sauvegardé.`
  },
  // ── API / Flask ──
  {
    patterns: [/api|flask|serveur|backend|port.?5000|hors.?ligne|offline/i],
    answer: `L'**API Flask** tourne sur le port **5000** et expose :\n\n• \`/predict/classification\` — Qualité\n• \`/predict/regression\` — Qualité\n• \`/predict/clustering\` — Qualité\n• \`/audit\` \`/forecast\` — Finance\n• \`/produit/*\` — Produit\n• \`/marketing/*\` — Marketing\n• \`/metrics\` — Prometheus\n• \`/health\` — Statut\n\nSi l'API est **Hors ligne**, vérifiez que Docker est démarré.`
  },
  // ── Docker ──
  {
    patterns: [/docker|conteneur|container|démarrer.*service|lancer/i],
    answer: `Pour démarrer tous les services EventZilla :\n\n\`\`\`bash\ncd C:\\eventzilla_mlops\ndocker-compose up -d\n\`\`\`\n\nServices lancés :\n• **Flask API** → localhost:5000\n• **Prometheus** → localhost:9090\n• **Grafana** → localhost:3000\n• **MLflow** → localhost:5001\n• **Alertmanager** → localhost:9093`
  },
  // ── Modèles ML ──
  {
    patterns: [/random.?forest|xgboost|kmeans|k-means|histgradient|gaussian|prophet|arima/i],
    answer: `Modèles ML utilisés dans EventZilla :\n\n| Modèle | Usage | Performance |\n|--------|-------|-------------|\n| Random Forest | Classification Qualité | ROC-AUC 0.88 |\n| XGBoost | Régression Qualité | R²=0.85 |\n| KMeans K=8 | Clustering Qualité | Silhouette 0.35 |\n| KMeans | Audit Finance | — |\n| Prophet | Forecast Finance | — |\n| HistGBM | Confirmation Produit | ROC-AUC 0.61 |\n| XGBoost | Prix Service | R²=0.99 |\n| GaussianMixture | Segment Produit | Silhouette 0.47 |\n| XGBoost | CAC Marketing | Acc. 0.85 |\n| Random Forest | Conversion Marketing | R²=0.83 |\n| K-Means | Canaux Marketing | — |\n| ARIMA | Forecast CAC | — |`
  },
  // ── Aide générale ──
  {
    patterns: [/aide|help|comment.*utiliser|guide|tutoriel|comment.*ça.*marche/i],
    answer: `Voici comment utiliser **EventZilla** :\n\n1. **Connexion** — utilisez votre email et le mot de passe \`eventzilla123\`\n2. **Navigation** — utilisez la sidebar gauche pour changer d'onglet\n3. **Prédictions** — remplissez le formulaire et cliquez Prédire\n4. **MLOps** — surveillez vos modèles en temps réel\n5. **Power BI** — consultez les rapports analytiques\n6. **Notifications** — suivez vos prédictions via la cloche 🔔\n\nPosez-moi une question spécifique sur n'importe quelle fonctionnalité !`
  },
];

const FALLBACK = `Je suis l'assistant **EventZilla** 🤖\n\nJe peux vous aider sur :\n• Les dashboards (Qualité, Finance, Produit, Marketing)\n• Les modèles ML et prédictions\n• Le MLOps Monitoring\n• La connexion et les comptes\n• L'API Flask et Docker\n\nPosez votre question !`;

const OUT_OF_SCOPE = `Je suis spécialisé uniquement sur la plateforme **EventZilla**.\n\nJe ne peux pas répondre à des questions hors de ce contexte.\n\nPosez-moi une question sur les dashboards, les modèles ML, le MLOps ou l'utilisation de la plateforme 😊`;

@Injectable({ providedIn: 'root' })
export class ChatbotService {

  getResponse(input: string): string {
    const trimmed = input.trim();
    if (!trimmed) return '';

    // Cherche une correspondance dans la KB
    for (const entry of KB) {
      if (entry.patterns.some(p => p.test(trimmed))) {
        return entry.answer;
      }
    }

    // Détecte les questions hors scope
    const outOfScope = [
      /météo|weather|sport|foot|politique|actualité|news|recette|cuisine|film|musique|jeu|game/i,
      /python|java|javascript|react|vue|angular.*tutorial|cours|apprendre/i,
      /blague|joke|histoire|story|poème/i,
    ];
    if (outOfScope.some(p => p.test(trimmed))) {
      return OUT_OF_SCOPE;
    }

    // Salutations
    if (/^(bonjour|salut|hello|hi|salam|مرحبا|bonsoir|hey)/i.test(trimmed)) {
      return `Bonjour ! 👋 Je suis l'assistant IA d'**EventZilla**.\n\nComment puis-je vous aider aujourd'hui ?`;
    }

    // Merci
    if (/merci|thank|شكرا/i.test(trimmed)) {
      return `De rien ! 😊 N'hésitez pas si vous avez d'autres questions sur EventZilla.`;
    }

    return FALLBACK;
  }

  newMessage(role: 'user' | 'bot', text: string): ChatMessage {
    return {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      role, text,
      time: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
    };
  }
}
