// React entry point: create the root once and render the top-level App component.
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

// Import global styles before rendering the application.
import './index.css'
import App from './App.jsx'

// StrictMode helps surface common React issues during local development.
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
