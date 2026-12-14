import { AuthContext, useAuthProvider } from './features/auth/hooks'
import { AppRouter } from './navigation'
import { QueryAuthSync } from './shared/query'

function App() {
  const auth = useAuthProvider()

  return (
    <AuthContext.Provider value={auth}>
      <QueryAuthSync />
      <AppRouter />
    </AuthContext.Provider>
  )
}

export default App
