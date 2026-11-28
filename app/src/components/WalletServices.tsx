import {useEffect,useState} from 'react'
import {authFetch} from '../lib/auth'
import {useAuth} from '../store/AuthContext'
interface Package {id:string;name:string;kind:string;credits:number;price_cents:number;valid_days:number;benefits:string[]}
interface Entitlement {id:string;package_name:string;benefits:string[];expires_at:string|null}
interface Lot {id:string;source:string;remaining:number;expires_at:string|null}
interface Ticket {id:string;subject:string;body:string;reply:string;status:string;created_at:string}
const sources:Record<string,string>={gift:'赠送',compensation:'补偿',purchased:'购买',legacy:'历史余额'}
export function WalletServices({open,refreshCredits}:{open:boolean;refreshCredits:()=>void}) {
  const {user,openAuth}=useAuth()
  const [tab,setTab]=useState('benefits'),[packages,setPackages]=useState<Package[]>([]),[entitlements,setEntitlements]=useState<Entitlement[]>([]),[lots,setLots]=useState<Lot[]>([]),[tickets,setTickets]=useState<Ticket[]>([])
  const [claimed,setClaimed]=useState<string[]>([])
  const [error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[subject,setSubject]=useState(''),[body,setBody]=useState('')
  async function load(){
    if(!user)return
    try{
      const responses=await Promise.all([authFetch('/packages'),authFetch('/credits'),authFetch('/feedback')])
      const [p,w,f]=await Promise.all(responses.map(r=>r.json()))
      if(!p.success||!w.success||!f.success)throw new Error(p.error||w.error||f.error||'读取失败，请重试')
      setPackages(p.packages);setEntitlements(w.wallet.entitlements);setLots(w.wallet.lots);setClaimed(w.wallet.claimed_package_ids||[]);setTickets(f.items);setError('')
    }catch(e){setError((e as Error).message)}
  }
  useEffect(()=>{if(open&&user){let active=true;Promise.all([authFetch('/packages'),authFetch('/credits'),authFetch('/feedback')]).then(rs=>Promise.all(rs.map(r=>r.json()))).then(([p,w,f])=>{if(!active)return;if(!p.success||!w.success||!f.success)throw new Error(p.error||w.error||f.error||'读取失败');setPackages(p.packages);setEntitlements(w.wallet.entitlements);setLots(w.wallet.lots);setClaimed(w.wallet.claimed_package_ids||[]);setTickets(f.items);setError('')}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}}},[open,user])
  async function claim(p:Package){setBusy(true);setNotice('');try{const r=await authFetch(`/packages/${p.id}/claim`,{method:'POST',body:JSON.stringify({request_key:`claim-${p.id}`})});const d=await r.json();if(!r.ok||!d.success)throw new Error(d.error||'领取失败');setNotice('套餐已领取，积分和权益已到账。');refreshCredits();await load()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  async function feedback(e:React.FormEvent){e.preventDefault();setBusy(true);try{const r=await authFetch('/feedback',{method:'POST',body:JSON.stringify({subject,body})});const d=await r.json();if(!r.ok||!d.success)throw new Error(d.error||'提交失败');setTickets(d.items);setSubject('');setBody('');setNotice('已提交，回复会显示在这里。');setError('')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  if(!user)return <button className="mt-4 text-sm text-water-700" onClick={()=>openAuth()}>登录后查看套餐与权益</button>
  return <div className="mt-4 border-t border-water-100 pt-3">
    <div className="mb-3 flex gap-4 text-xs">{[['benefits','套餐与权益'],['lots','积分来源'],['feedback','反馈与帮助']].map(([id,name])=><button key={id} onClick={()=>setTab(id)} className={tab===id?'font-bold text-water-700':'text-ink-400'}>{name}</button>)}<button onClick={()=>{refreshCredits();void load()}} className="ml-auto text-water-700">刷新</button></div>
    {error&&<p role="alert" className="mb-2 text-xs text-red-600">{error}</p>}{notice&&<p className="mb-2 text-xs text-water-700">{notice}</p>}
    <div className="max-h-60 space-y-3 overflow-y-auto">
      {tab==='benefits'&&<>{entitlements.map(e=><div key={e.id} className="rounded-xl bg-water-50 p-3 text-xs"><strong className="text-ink-700">已拥有 · {e.package_name}</strong><p className="mt-1 text-ink-400">{e.benefits.join(' · ')||'套餐积分权益'} · {e.expires_at?`到期 ${new Date(e.expires_at).toLocaleDateString()}`:'长期有效'}</p></div>)}{packages.map(p=><div key={p.id} className="flex items-start justify-between gap-3 rounded-xl border border-water-100 p-3"><div><p className="text-sm font-semibold text-ink-700">{p.name}</p><p className="mt-1 text-xs text-ink-400">{p.credits} 积分 · {p.valid_days?`${p.valid_days} 天有效`:'长期有效'}</p><p className="mt-1 text-xs text-ink-400">{p.benefits.join(' · ')}</p></div><button className="shrink-0 rounded-full bg-water-100 px-3 py-1.5 text-xs text-water-700 disabled:opacity-50" disabled={busy||p.price_cents>0||claimed.includes(p.id)} onClick={()=>void claim(p)}>{claimed.includes(p.id)?'已领取':p.price_cents>0?'支付未开放':'免费领取'}</button></div>)}{!packages.length&&!entitlements.length&&<p className="text-xs text-ink-400">暂无已上架套餐或已领取权益。</p>}<p className="text-[11px] text-ink-300">在线购买暂未开放。</p></>}
      {tab==='lots'&&<>{lots.map(l=><div key={l.id} className="flex justify-between text-xs"><div><p className="text-ink-600">{sources[l.source]||l.source}</p><p className="text-ink-300">{l.expires_at?`有效至 ${new Date(l.expires_at).toLocaleString()}`:'长期有效'}</p></div><strong className="text-water-700">{l.remaining} 积分</strong></div>)}{!lots.length&&<p className="text-xs text-ink-400">暂无可用积分</p>}</>}
      {tab==='feedback'&&<><form onSubmit={feedback} className="space-y-2"><input value={subject} onChange={e=>setSubject(e.target.value)} className="w-full rounded-lg border border-water-100 p-2 text-xs" placeholder="问题标题" aria-label="问题标题" maxLength={100} required/><textarea value={body} onChange={e=>setBody(e.target.value)} className="w-full rounded-lg border border-water-100 p-2 text-xs" placeholder="描述遇到的问题" aria-label="问题内容" rows={3} maxLength={2000} required/><button className="rounded-full bg-water-100 px-3 py-1.5 text-xs text-water-700 disabled:opacity-50" disabled={busy}>提交反馈</button></form>{tickets.map(t=><div key={t.id} className="rounded-xl bg-water-50 p-3 text-xs"><p className="font-semibold text-ink-600">{t.subject} · {t.status==='closed'?'已处理':'待处理'}</p><p className="mt-1 whitespace-pre-wrap text-ink-400">{t.body}</p>{t.reply&&<p className="mt-2 whitespace-pre-wrap text-water-700">管理员回复：{t.reply}</p>}</div>)}</>}
    </div>
  </div>
}
