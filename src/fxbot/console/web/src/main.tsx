import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { AuthProvider } from './contexts/AuthContext'
import { ThemeProvider } from './contexts/ThemeContext'
import { authApi } from './lib/api/auth'
import './index.css'
import './styles/themes.css'
import { LuminousGlassFilter } from './components/ui/LuminousGlassFilter'
import { LiquidGlassFilter } from './components/ui/LiquidGlassFilter'
import { LiquidRefraction } from './components/ui/LiquidRefraction'

authApi.importUrlToken()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ThemeProvider>
      <LuminousGlassFilter />
      <LiquidGlassFilter />
      <LiquidRefraction />
      <AuthProvider><App /></AuthProvider>
    </ThemeProvider>
  </React.StrictMode>,
)
