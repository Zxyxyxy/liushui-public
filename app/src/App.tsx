import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { lazy, Suspense } from 'react'
import { AppProvider } from './store/AppContext'
import { AuthProvider } from './store/AuthContext'
import { SkillsProvider } from './store/SkillsContext'
import { SceneCatalogProvider } from './store/SceneCatalogContext'
import { AuthModal } from './components/AuthModal'
import { Layout } from './components/layout/Layout'
import { Home } from './pages/Home'
import { Market }from './pages/Market'
import { ToolDetail } from './pages/ToolDetail'
import { ToolRun } from './pages/ToolRun'
import { Community } from './pages/Community'
import { PostDetail } from './pages/PostDetail'
import { PostNew } from './pages/PostNew'
import { Workspace } from './pages/Workspace'
import { LegacyRedirect } from './pages/LegacyRedirect'
import { CreatorStatus } from './pages/CreatorStatus'

const AdminApp = lazy(() => import('./admin/AdminApp'))

export default function App() {
  return (
    <AuthProvider>
      <AppProvider>
      <SkillsProvider>
      <SceneCatalogProvider>
        <BrowserRouter>
          <AuthModal />
          <Routes>
            <Route element={<Layout />}>
              <Route path="/admin/*" element={<Suspense fallback={<p className="p-8">正在加载管理中心…</p>}><AdminApp /></Suspense>} />
              <Route path="/" element={<Home />} />
              {/* 旧地址：独立对话页、场景页、副本 demo，统一跳到工作台对应的位置 */}
              <Route path="/chat/:threadId?" element={<LegacyRedirect />} />
              <Route path="/market" element={<Market />} />
              <Route path="/tool/:id" element={<ToolDetail />} />
              <Route path="/tool/:id/run" element={<ToolRun />} />
              <Route path="/s/:scene" element={<LegacyRedirect />} />
              <Route path="/v2" element={<LegacyRedirect />} />
              <Route path="/workspace" element={<Workspace />} />
              <Route path="/community" element={<Community />} />
              <Route path="/community/new" element={<PostNew />} />
              <Route path="/community/:id" element={<PostDetail />} />
              <Route path="/creator" element={<CreatorStatus />} />
              {/* 形态 demo 已经落成场景页：旧的分享链接跳到对应位置 */}
              <Route path="/demo" element={<Navigate to="/" replace />} />
              <Route path="/demo/:scene" element={<LegacyRedirect />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </SceneCatalogProvider>
      </SkillsProvider>
      </AppProvider>
    </AuthProvider>
  )
}
