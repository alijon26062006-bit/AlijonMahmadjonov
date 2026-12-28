import './app.css'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { setup } from './lib/telegram'

setup()
createRoot(document.getElementById('root')!).render(<App />)
