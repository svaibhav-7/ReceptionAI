import { useLayoutEffect, useMemo, useState } from 'react'
import { ThemeContext } from './ThemeContext'

const THEME_STORAGE_KEY = 'receptionai_theme'

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(() => (
    localStorage.getItem(THEME_STORAGE_KEY) === 'dark' ? 'dark' : 'light'
  ))

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem(THEME_STORAGE_KEY, theme)
  }, [theme])

  const value = useMemo(() => ({
    theme,
    toggleTheme() {
      setTheme((current) => current === 'dark' ? 'light' : 'dark')
    },
  }), [theme])

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}
