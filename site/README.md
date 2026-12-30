# Salamatbaan website

This directory contains the static public website and interactive demonstration for Salamatbaan.

## Local development

Use Node.js 24 and pnpm 10.28.1:

```sh
pnpm install --frozen-lockfile
pnpm dev
```

## Verification

```sh
pnpm lint
pnpm typecheck
pnpm test
pnpm build
```

The production build is written to `dist/`. The build also creates `dist/404.html` from the application entry point so GitHub Pages can serve client-side routes such as `/demo` on direct navigation and refresh.

## Publishing

The repository's GitHub Actions Pages workflow builds this directory and deploys the artifact. The `public/CNAME` file binds the published site to `salamat.cv`; DNS remains managed by the domain owner.

The website is a browser-only static application. It does not require Netlify Functions, Netlify image transforms, or a separately hosted application server.
