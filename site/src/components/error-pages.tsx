import {
  Link,
  useRouter,
  type ErrorComponentProps,
} from '@tanstack/react-router'
import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <main className="grid min-h-svh place-items-center px-6 py-16">
      <div className="max-w-md space-y-6 text-center">
        <p className="text-sm font-medium text-muted-foreground">404</p>
        <h1 className="text-3xl font-semibold tracking-tight">
          این صفحه پیدا نشد
        </h1>
        <p className="text-muted-foreground">
          نشانی را بررسی کنید یا به صفحهٔ اصلی برگردید.
          <span className="mt-1 block" lang="en" dir="ltr">
            This page doesn’t exist.
          </span>
        </p>
        <Button asChild>
          <Link to="/">صفحهٔ اصلی / Home</Link>
        </Button>
      </div>
    </main>
  )
}

export function RouteErrorPage({ reset }: ErrorComponentProps) {
  const router = useRouter()

  return (
    <main className="grid min-h-svh place-items-center px-6 py-16">
      <div className="max-w-md space-y-6 text-center">
        <h1 className="text-3xl font-semibold tracking-tight">
          صفحه بارگذاری نشد
        </h1>
        <p role="alert" className="text-muted-foreground">
          دوباره تلاش کنید یا به صفحهٔ اصلی برگردید.
          <span className="mt-1 block" lang="en" dir="ltr">
            This page couldn’t load. Please try again.
          </span>
        </p>
        <div className="flex flex-wrap justify-center gap-3">
          <Button
            onClick={() => {
              void router.invalidate()
              reset()
            }}
          >
            تلاش دوباره / Try again
          </Button>
          <Button variant="outline" asChild>
            <a href="/">صفحهٔ اصلی / Home</a>
          </Button>
        </div>
      </div>
    </main>
  )
}
