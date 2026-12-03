import { useEffect, useState } from 'react'
import { Link, NavLink, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { IDENTITY_CHANGED_EVENT, type AdminIdentity } from '../lib/auth'
import { adminApi, display } from './api'
import RecordsPage from './RecordsPage'
import BusinessPage from './BusinessPage'
import { ProductPages } from './ProductPages'
import ConversationPages from './ConversationPages'
import { AnalyticsPage, ModelPage } from './AnalysisPages'
import './admin.css'

const groups: { title: string; items: [string, string][] }[] = [
  { title: '用户管理', items: [['users', '用户列表'], ['users/conversations', '会话与使用记录'], ['users/invites', '邀请码与渠道'], ['users/tickets', '反馈与工单']] },
  { title: '产品运营', items: [['skills', 'Skill 管理'], ['skills/scenes', '场景配置'], ['content', '内容管理']] },
  { title: '数据分析', items: [['analytics/users', '用户分析'], ['analytics/skills', 'Skill 分析'], ['analytics/community', '内容与社区'], ['analytics/creators', '创作者分析']] },
  { title: '商业化与权益', items: [['commercial/packages', '套餐与权益'], ['commercial/credits', '积分管理'], ['commercial/orders', '订单与退款']] },
  { title: '系统管理', items: [['system/api', '模型与 API'], ['system/admins', '管理员与权限'], ['system/audit', '操作审计']] },
]
const paths = new Set(groups.flatMap(g => g.items.map(([path]) => path)))
export default function AdminApp() {
  const { user, ready, openAuth } = useAuth()
  const { pathname } = useLocation()
  const path = pathname.replace(/^\/admin\/?/, '').replace(/\/$/, '')
  const [verified, setVerified] = useState<{ key: string; role: string } | null>(null)
  const [failure, setFailure] = useState<{ key: string; message: string } | null>(null)
  const [revision, setRevision] = useState(0)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const identityKey = `${user?.id}:${user?.admin?.role}:${path}:${revision}`
  const adminId = user?.admin?.id
  const adminRole = user?.admin?.role
  useEffect(() => {
    if (!adminId) return
    const controller = new AbortController()
    adminApi<{ admin: AdminIdentity }>('/me', 'GET', undefined, controller.signal).then(result => {
      if (!controller.signal.aborted) {
        setVerified({ key: identityKey, role: result.admin.role })
        if (result.admin.role !== adminRole) window.dispatchEvent(new Event(IDENTITY_CHANGED_EVENT))
      }
    }).catch(e => { if (!controller.signal.aborted) setFailure({ key: identityKey, message: e.message }) })
    return () => controller.abort()
  }, [identityKey, adminId, adminRole])
  if (!ready) return <div className="adm-gate" role="status">正在确认登录身份…</div>
  if (!user) return <div className="adm-gate"><h1>登录后进入管理中心</h1><p>使用流水账号登录。已获得管理权限的账号可进入此页面。</p><button onClick={openAuth}>登录流水</button><Link to="/">返回首页</Link></div>
  if (!user.admin) return <div className="adm-gate"><h1>当前账号没有管理权限</h1><p>请联系所有者，为 {user.email} 分配管理角色。</p><button onClick={() => window.dispatchEvent(new Event(IDENTITY_CHANGED_EVENT))}>重新检查权限</button><Link to="/">返回首页</Link></div>
  if (!path) return <Navigate to="/admin/users" replace />
  const conversationPath = path === 'users/conversations' || /^users\/conversations\/[^/]+$/.test(path) || !paths.has(path) && /^users\/[^/]+$/.test(path)
  if (!paths.has(path) && !conversationPath) return <div className="adm-gate"><h1>管理页面不存在</h1><Link to="/admin/users">返回用户列表</Link></div>
  const authorized = verified?.key === identityKey
  const error = failure?.key === identityKey ? failure.message : ''
  return <div className="adm-shell">
    <aside className="adm-sidebar"><div className="adm-heading"><strong>管理中心</strong><span>{display(authorized ? verified.role : user.admin.role)}</span><button className="adm-nav-toggle" type="button" aria-expanded={mobileNavOpen} aria-controls="adm-nav" onClick={() => setMobileNavOpen(v => !v)}>{mobileNavOpen ? '收起菜单' : '模块菜单'}</button></div><nav id="adm-nav" className={mobileNavOpen ? 'adm-nav-open' : ''} aria-label="管理中心导航">
      {groups.map(group => <details key={group.title} open><summary>{group.title}</summary>{group.items.filter(([p]) => p !== 'system/admins' || user.admin?.role === 'owner').map(([p, label]) => <NavLink key={p} to={'/admin/' + p} end={p !== 'users/conversations'} onClick={() => setMobileNavOpen(false)}>{label}</NavLink>)}</details>)}
    </nav><p className="adm-sidebar-foot">{user.email}<br />与用户端共用账号</p></aside>
    <main className="adm-content" aria-label="管理内容">
      {error ? <div className="adm-gate"><p role="alert">{error}</p><button onClick={() => setRevision(r => r + 1)}>重试</button></div>
        : !authorized ? <p role="status">正在验证管理权限…</p>
          : path === 'system/admins' && verified.role !== 'owner' ? <div className="adm-gate"><h1>仅所有者可管理权限</h1><Link to="/admin/users">返回用户列表</Link></div>
            : <div key={identityKey}>
              {conversationPath ? <ConversationPages path={path} /> : path.startsWith('analytics/') ? <AnalyticsPage kind={path.split('/')[1]} />
                : path.startsWith('commercial/') ? <BusinessPage kind={path.split('/')[1]} />
                  : path === 'system/api' ? <ModelPage /> : path === 'skills' || path === 'skills/scenes' ? <ProductPages scenes={path === 'skills/scenes'} /> : <RecordsPage path={path} />}
            </div>}
    </main>
  </div>
}
