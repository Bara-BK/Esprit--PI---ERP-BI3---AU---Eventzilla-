import { Component, OnInit, OnDestroy, ElementRef, ViewChild, AfterViewInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { AuthService } from '../../services/auth.service';
import { CommonModule } from '@angular/common';
import { I18nService, Lang } from '../../services/i18n.service';
import { TranslatePipe } from '../../shared/translate.pipe';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [FormsModule, CommonModule, TranslatePipe],
  templateUrl: './login.component.html',
  styleUrls: ['./login.component.css']
})
export class LoginComponent implements OnInit, AfterViewInit, OnDestroy {
  @ViewChild('starCanvas') canvasRef!: ElementRef<HTMLCanvasElement>;

  email = '';
  password = '';
  error = '';
  loading = false;

  readonly loginLangs: { code: Lang; flag: string }[] = [
    { code: 'fr', flag: '🇫🇷' },
    { code: 'en', flag: '🇬🇧' },
    { code: 'ar', flag: '🇹🇳' },
  ];

  private animFrame = 0;
  private stars: {
    x: number;
    y: number;
    r: number;
    alpha: number;
    alphaDir: number;
    speed: number;
    vx: number;
    vy: number
  }[] = [];
  private shootInterval: any;

  constructor(
    private auth: AuthService,
    private router: Router,
    public i18n: I18nService
  ) { }

  ngOnInit() { }

  ngAfterViewInit() {
    this.initStarCanvas();
  }

  ngOnDestroy() {
    cancelAnimationFrame(this.animFrame);
    clearInterval(this.shootInterval);
  }

  onLogin() {
    this.loading = true;
    this.error = '';
    setTimeout(() => {
      const ok = this.auth.login(this.email, this.password);
      if (ok) {
        const user = this.auth.getUser();
        if (user?.role === 'finance') {
          this.router.navigate(['/dashboard-finance']);
        } else if (user?.role === 'produit') {
          this.router.navigate(['/dashboard-produit']);
        } else if (user?.role === 'marketing') {
          this.router.navigate(['/dashboard-marketing']);
        } else {
          this.router.navigate(['/dashboard']);
        }
      } else {
        this.error = this.i18n.t('login.error');
      }
      this.loading = false;
    }, 800);
  }

  // ── Star canvas ──────────────────────────────────────────────────────────
  private initStarCanvas() {
    const canvas = this.canvasRef?.nativeElement;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const resize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener('resize', resize);

    // Increased COUNT to 500 to accommodate the full-screen spread
    const COUNT = 500;
    this.stars = Array.from({ length: COUNT }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      r: Math.random() * 1.4 + 0.3,
      alpha: Math.random(),
      alphaDir: Math.random() > 0.5 ? 1 : -1,
      speed: Math.random() * 0.006 + 0.002,
      vx: (Math.random() - 0.5) * 0.3,
      vy: (Math.random() - 0.5) * 0.3
    }));

    const draw = () => {
      ctx.clearRect(0, 0, canvas.width, canvas.height);

      for (const s of this.stars) {
        s.alpha += s.speed * s.alphaDir;
        if (s.alpha >= 1) { s.alpha = 1; s.alphaDir = -1; }
        else if (s.alpha <= 0) { s.alpha = 0; s.alphaDir = 1; }

        s.x += s.vx;
        s.y += s.vy;

        if (s.x < 0) s.x = canvas.width;
        else if (s.x > canvas.width) s.x = 0;

        if (s.y < 0) s.y = canvas.height;
        else if (s.y > canvas.height) s.y = 0;

        ctx.beginPath();
        ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(255, 255, 255, ${s.alpha})`;
        ctx.fill();
      }

      this.animFrame = requestAnimationFrame(draw);
    };
    draw();

    this.shootInterval = setInterval(() => {
      this.launchShootingStar(canvas);
    }, 3200);
  }

  private launchShootingStar(canvas: HTMLCanvasElement) {
    const el = document.createElement('div');
    el.className = 'shooting-star';
    const startX = Math.random() * canvas.width * 0.8;
    const startY = Math.random() * canvas.height * 0.4;
    el.style.left = startX + 'px';
    el.style.top = startY + 'px';
    el.style.animationDuration = (Math.random() * 0.6 + 0.5) + 's';

    // Append to the login-page container instead of parentElement for better z-index control
    document.querySelector('.login-page')?.appendChild(el);
    setTimeout(() => el.remove(), 1200);
  }
}