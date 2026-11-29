import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { Layout } from './components/Layout'
import { CheckPage } from './pages/CheckPage'
import { ClaimView } from './pages/ClaimView'
import { NewClaim } from './pages/NewClaim'
import { NotFound } from './pages/NotFound'

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<NewClaim />} />
          <Route path="new" element={<Navigate to="/" replace />} />
          <Route path="claims/:claimId" element={<ClaimView />} />
          {/* Reached from a certificate's QR code, not from the navigation. */}
          <Route path="verify" element={<CheckPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
