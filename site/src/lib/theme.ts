const KEY = 'salamatbaan-theme'

/** Runs in <head> before the first paint, so dark mode never flashes white. */
export const themeScript = `try{var s=localStorage.getItem('${KEY}');if(s==='dark'||(!s&&matchMedia('(prefers-color-scheme: dark)').matches))document.documentElement.classList.add('dark')}catch(e){}`

export function toggleTheme() {
  const dark = document.documentElement.classList.toggle('dark')
  try {
    localStorage.setItem(KEY, dark ? 'dark' : 'light')
  } catch {
    // Private windows may block storage; the switch still works for this visit.
  }
}
