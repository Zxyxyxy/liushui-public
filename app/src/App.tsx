import { BrowserRouter, Navigate, Route, Routes, useParams } from 'react-router-dom'
import { AppProvider } from './store/AppContext'
import { AuthProvider } from './store/AuthContext'
import { SkillsProvider } from './store/SkillsContext'
import { AuthModal } from './components/AuthModal'
import { Layout } from './components/layout/Layout'
import { Home } from './pages/Home'
import { Chat } from './pages/Chat'
import { Market }from './pages/Market'
import { ToolDetail } from './pages/ToolDetail'
import { ToolRun } from './pages/ToolRun'
import { Community } from './pages/Community'
import { PostDetail } from './pages/PostDetail'
import { PostNew } from './pages/PostNew'
import { Creator } from './pages/Creator'
import { ScenePage } from './pages/Scene'
import { WorkspaceRedirect } from './pages/WorkspaceRedirect'

export default function App() {
  return (
    <AuthProvider>
      <AppProvider>
      <SkillsProvider>
        <BrowserRouter>
          <AuthModal />
          <Routes>
            <Route element={<Layout />}>
              <Route path="/" element={<Home />} />
              <Route path="/chat/:threadId?" element={<Chat />} />
              <Route path="/market" element={<Market />} />
              <Route path="/tool/:id" element={<ToolDetail />} />
              <Route path="/tool/:id/run" element={<ToolRun />} />
              <Route path="/s/:scene" element={<ScenePage />} />
              {/* 工作台并进了场景页：旧链接按工作台类型跳到对应场景 */}
              <Route path="/workspace" element={<WorkspaceRedirect />} />
              <Route path="/community" element={<Community />} />
              <Route path="/community/new" element={<PostNew />} />
              <Route path="/community/:id" element={<PostDetail />} />
              <Route path="/creator" element={<Creator />} />
              {/* 形态 demo 已经落成场景页：旧的分享链接跳到对应位置 */}
              <Route path="/demo" element={<Navigate to="/" replace />} />
              <Route path="/demo/:scene" element={<DemoRedirect />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </SkillsProvider>
      </AppProvider>
    </AuthProvider>
  )
}

function DemoRedirect() {
  const { scene } = useParams()
  return <Navigate to={`/s/${scene ?? 'job'}`} replace />
}
