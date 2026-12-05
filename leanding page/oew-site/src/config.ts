const configuredApplicationUrl = import.meta.env.VITE_OEW_APP_URL?.trim()
const defaultApplicationUrl =
  typeof window !== 'undefined' && window.location.port === '5173'
    ? 'http://localhost:3002/login'
    : '/login'

export const OEW_APPLICATION_URL =
  configuredApplicationUrl || defaultApplicationUrl
