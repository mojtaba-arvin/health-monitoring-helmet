import {
  Link,
  useRouter,
  type ErrorComponentProps,
} from '@tanstack/react-router'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/lib/i18n'

export function NotFoundPage() {
  const { t, lang } = useI18n()
  return (
    <main className="grid min-h-svh place-items-center px-6 py-16">
      <div className="max-w-md space-y-6 text-center">
        <h1 className="text-3xl font-semibold">{t('error.missing')}</h1>
        <p className="text-muted-foreground">{t('error.missingBody')}</p>
        <Button asChild>
          <Link to="/" search={{ lang }}>
            {t('nav.home')}
          </Link>
        </Button>
      </div>
    </main>
  )
}

export function RouteErrorPage({ reset }: ErrorComponentProps) {
  const router = useRouter()
  const { t } = useI18n()

  return (
    <main className="grid min-h-svh place-items-center px-6 py-16">
      <div className="max-w-md space-y-6 text-center">
        <h1 className="text-3xl font-semibold">{t('error.failed')}</h1>
        <p role="alert" className="text-muted-foreground">
          {t('error.failedBody')}
        </p>
        <div className="flex flex-wrap justify-center gap-3">
          <Button
            onClick={() => {
              void router.invalidate()
              reset()
            }}
          >
            {t('error.retry')}
          </Button>
          <Button variant="outline" asChild>
            <a href="/">{t('nav.home')}</a>
          </Button>
        </div>
      </div>
    </main>
  )
}
