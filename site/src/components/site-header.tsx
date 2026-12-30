import { Link } from '@tanstack/react-router'
import { Moon, Sun } from 'lucide-react'
import { LogoMark } from '@/components/logo'
import { Button } from '@/components/ui/button'
import { LANGS, LANG_NAMES, useI18n } from '@/lib/i18n'
import { toggleTheme } from '@/lib/theme'
import { cn } from '@/lib/utils'

export function SiteHeader({ cta = false }: { cta?: boolean }) {
  const { t, lang } = useI18n()
  return (
    <header className="relative z-10 mx-auto flex w-full max-w-content flex-wrap items-center gap-x-4 gap-y-2 px-4 py-4 sm:px-6">
      <Link
        to="/"
        search={{ lang }}
        aria-label={`${t('brand')} · ${t('nav.home')}`}
        className="focus-ring me-auto flex items-center gap-2.5 rounded-md text-xl font-bold"
      >
        <LogoMark className="size-10" />
        <span className="max-sm:hidden">{t('brand')}</span>
      </Link>
      <nav aria-label={t('nav.language')} className="flex">
        {LANGS.map((item) => (
          <Link
            key={item}
            to="."
            search={(previous) => ({ ...previous, lang: item })}
            resetScroll={false}
            lang={item}
            hrefLang={item}
            aria-current={item === lang ? 'true' : undefined}
            className={cn(
              'focus-ring grid min-h-11 place-items-center rounded-md px-2.5 text-sm',
              item === lang
                ? 'font-bold underline decoration-amber decoration-3 underline-offset-8'
                : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {LANG_NAMES[item]}
          </Link>
        ))}
      </nav>
      <Button
        variant="ghost"
        className="size-11"
        onClick={toggleTheme}
        aria-label={t('nav.theme')}
      >
        <Moon className="size-5 dark:hidden" />
        <Sun className="hidden size-5 dark:block" />
      </Button>
      {cta && (
        <Button asChild className="h-11 px-5 max-sm:hidden">
          <Link to="/demo" search={{ lang }}>
            {t('nav.demo')}
          </Link>
        </Button>
      )}
    </header>
  )
}
