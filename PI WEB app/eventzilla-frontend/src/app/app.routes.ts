import { Routes } from '@angular/router';
import { LoginComponent } from './pages/login/login.component';
import { DashboardComponent } from './pages/dashboard/dashboard.component';
import { DashboardFinanceComponent } from './pages/dashboard-finance/dashboard-finance.component';
import { DashboardProduitComponent } from './pages/dashboard-produit/dashboard-produit.component';
import { DashboardMlopsComponent } from './pages/dashboard-mlops/dashboard-mlops.component';
import { DashboardMarketingComponent } from './pages/dashboard-marketing/dashboard-marketing.component';
import { authGuard, roleGuard } from './auth.guard';

export const routes: Routes = [
  { path: '', redirectTo: 'login', pathMatch: 'full' },
  { path: 'login', component: LoginComponent },

  {
    path: 'dashboard',
    component: DashboardComponent,
    canActivate: [authGuard, roleGuard],
    data: { role: 'qualite' }
  },
  {
    path: 'dashboard-finance',
    component: DashboardFinanceComponent,
    canActivate: [authGuard, roleGuard],
    data: { role: 'finance' }
  },
  {
    path: 'dashboard-mlops',
    component: DashboardMlopsComponent,
    canActivate: [authGuard]
  },
  {
    path: 'dashboard-produit',
    component: DashboardProduitComponent,
    canActivate: [authGuard, roleGuard],
    data: { role: 'produit' }
  },
  {
    path: 'dashboard-marketing',
    component: DashboardMarketingComponent,
    canActivate: [authGuard, roleGuard],
    data: { role: 'marketing' }
  },

  { path: '**', redirectTo: 'login' }
];
