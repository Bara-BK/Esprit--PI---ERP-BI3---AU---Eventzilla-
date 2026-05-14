import { Pipe, PipeTransform, ChangeDetectorRef, OnDestroy } from '@angular/core';
import { Subscription } from 'rxjs';
import { I18nService } from '../services/i18n.service';

@Pipe({ name: 't', standalone: true, pure: false })
export class TranslatePipe implements PipeTransform, OnDestroy {
  private sub: Subscription;
  private lastLang = '';

  constructor(private i18n: I18nService, private cd: ChangeDetectorRef) {
    // Re-render when language changes
    this.sub = this.i18n.lang$.subscribe(lang => {
      if (lang !== this.lastLang) {
        this.lastLang = lang;
        this.cd.markForCheck();
      }
    });
  }

  transform(key: string): string {
    return this.i18n.t(key);
  }

  ngOnDestroy() {
    this.sub.unsubscribe();
  }
}
