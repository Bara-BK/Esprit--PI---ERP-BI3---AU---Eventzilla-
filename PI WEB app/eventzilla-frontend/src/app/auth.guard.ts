import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './services/auth.service';

/**
 * Blocks any unauthenticated access and redirects to /login.
 * Usage: canActivate: [authGuard]
 */
export const authGuard: CanActivateFn = () => {
  const auth   = inject(AuthService);
  const router = inject(Router);

  if (!auth.isLoggedIn()) {
    router.navigate(['/login']);
    return false;
  }
  return true;
};

/**
 * Blocks access to a route if the logged-in user's role does not match
 * the allowed role declared in route data.
 *
 * Usage:
 *   {
 *     path: 'dashboard-finance',
 *     component: DashboardFinanceComponent,
 *     canActivate: [authGuard, roleGuard],
 *     data: { role: 'finance' }
 *   }
 *
 * A user who is authenticated but has the wrong role is sent back to
 * their own dashboard rather than the login page.
 */
export const roleGuard: CanActivateFn = (route) => {
  const auth   = inject(AuthService);
  const router = inject(Router);

  const requiredRole: string = route.data?.['role'];
  const user = auth.getUser();

  // No role restriction declared — let through
  if (!requiredRole) return true;

  if (user?.role === requiredRole) return true;

  // Redirect to the user's own dashboard
  const roleToDashboard: Record<string, string> = {
    finance:   '/dashboard-finance',
    produit:   '/dashboard-produit',
    marketing: '/dashboard-marketing',
    qualite:   '/dashboard',
  };
  router.navigate([roleToDashboard[user?.role ?? ''] ?? '/login']);
  return false;
};
