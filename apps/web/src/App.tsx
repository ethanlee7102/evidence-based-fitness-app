import { AuthContext, useAuthProvider } from './features/auth/hooks'
import { RedirectErrorNotice, SaveProgressProvider } from './features/auth/components'
import { AppRouter } from './navigation'
import { QueryAuthSync } from './shared/query'

function App() {
  const auth = useAuthProvider()

  return (
    <AuthContext.Provider value={auth}>
      <QueryAuthSync />
      <SaveProgressProvider>
        <AppRouter />
      </SaveProgressProvider>
      <RedirectErrorNotice />
    </AuthContext.Provider>
  )
}

export default App
