import App from './App'
import { PrivacyPolicy } from './components/PrivacyPolicy'

export function Root({ pathname }: { pathname: string }) {
  return pathname === '/privacy' || pathname === '/privacy/' ? <PrivacyPolicy /> : <App />
}
