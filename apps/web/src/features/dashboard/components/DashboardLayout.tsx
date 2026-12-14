import { Outlet } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { MobileNav } from './MobileNav'
import { GuestDemoChrome } from './GuestDemoChrome'

export function DashboardLayout() {
  return (
    <div className="flex min-h-dvh bg-gray-950">
      <Sidebar className="hidden md:flex md:fixed md:inset-y-0 w-64" />
      {/* Bottom padding clears the mobile tab bar (--mobile-nav-h is 0 from md up). */}
      <main className="flex-1 min-w-0 md:ml-64 p-4 md:p-6 pb-[calc(1rem+var(--mobile-nav-h))] md:pb-6">
        <GuestDemoChrome />
        <Outlet />
      </main>
      <MobileNav />
    </div>
  )
}
