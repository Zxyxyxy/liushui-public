import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { ChatBubble } from './ChatBubble'
import { ChatFormCard } from './ChatForm'
import { SkillChoice } from './SkillChoice'
import { SaveToWorkspace } from './SaveToWorkspace'
import { ProgressConfirm } from './ProgressConfirm'
import { MAX_ATTACH, type ChatSession } from '../lib/useChatSession'
import type { ChatArtifact } from '../lib/api'

/**
 * 对话的界面：消息列表 + 输入框。状态全在 useChatSession 里，这里只负责画。
 * 独立对话页和场景页右栏共用；两处不同的只有空状态和「找不到对话」时怎么回去，由调用方传。
 */
export function ChatPanel({
  chat,
  emptyState,
  missingState,
  bodyOverride,
  placeholder = '说说你想完成的事…',
  compact = false,
  composerActions,
  onProgressApplied,
  onSend,
  onBeforeSend,
  onPreview,
}: {
  chat: ChatSession
  /** 新会话还没发任何消息时显示什么 */
  emptyState: ReactNode
  /** 会话编号不存在时显示什么 */
  missingState: ReactNode
  /** 切到工作台等视图时替换消息区，输入框仍常驻、草稿和滚动状态不丢 */
  bodyOverride?: ReactNode
  placeholder?: string
  /** 场景页右栏比较窄：收紧边距、去掉居中的最大宽度 */
  compact?: boolean
  /** 场景工具入口紧贴输入框上方；点击后只填入草稿，不会自动发送 */
  composerActions?: ReactNode
  /** 用户确认了对话里识别出的进度、写进了工作台：场景页借此刷新左栏 */
  onProgressApplied?: () => void
  /** 输入框发送时改走这里（比如新对话要先认场景再发）；不传就直接发 */
  onSend?: (text: string) => void
  /** 常驻输入框发出消息前，将工作区切回对话 */
  onBeforeSend?: () => void
  onPreview?: (artifact: ChatArtifact) => void
}) {
  const { user, ready, openAuth } = useAuth()
  const { skillsMap } = useSkills()
  const {
    threadId, messages, q, setQ, sending, loading, missing, failure, toolProgress,
    form, setForm, lastInputs, saveArt, setSaveArt, progress, setProgress,
    atts, uploading, readyIds, scrollRef, onScroll, showJump, jumpToBottom,
    send, regenerate, stop, pickChoice, submitForm, addFiles, removeAtt, actions,
  } = chat

  const [dragOver, setDragOver] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const taRef = useRef<HTMLTextAreaElement>(null)

  // 输入框随内容长高，最多 200px
  useEffect(() => {
    const el = taRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [q])

  // 带附件时照常直接发：先认场景只针对纯文字的第一句
  const submit = () => {
    if ((!q.trim() && !readyIds.length) || sending || loading || uploading) return
    onBeforeSend?.()
    if (onSend && q.trim() && !atts.length) onSend(q)
    else send()
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  // 有表单在填时也不算空：此时该让表单居中显示，而不是下面还挂着空状态和示例问题
  const empty = messages.length === 0 && !sending && !loading && !missing && !form
  const lastIdx = messages.length - 1
  // 输入框沿用原本的阅读列宽；只有消息正文再单独限宽。
  const width = compact ? '' : 'mx-auto max-w-3xl'
  // 长消息限制行宽，避免大屏上横向铺满；对话正文和输入框各自保持独立宽度。
  const messageWidth = 'chat-message-column'

  return (
    <div className="flex h-full w-full min-h-0 min-w-0 flex-col">
      <div className={`relative min-h-0 flex-1 ${bodyOverride ? 'hidden' : ''}`}>
        <div ref={scrollRef} onScroll={onScroll} className={`h-full overflow-y-auto ${compact ? 'px-3 py-3' : 'px-4 py-4'}`}>
          <div data-chat-message-column className={`${messageWidth} space-y-4`}>
            {ready && !user && (
              <div className="glass mx-auto mt-16 max-w-sm p-6 text-center">
                <p className="font-bold text-ink-900">登录后开始对话</p>
                <p className="mt-1.5 text-xs leading-relaxed text-ink-500">对话会保存在你的账号里，换设备也能接着聊。</p>
                <button onClick={openAuth} className="btn-water mt-4 px-6 py-2.5">登录 / 注册</button>
              </div>
            )}

            {user && loading && <div className="py-10 text-center text-sm text-ink-400">加载对话中…</div>}

            {user && missing && missingState}

            {user && empty && emptyState}

            {messages.map((m, i) => (
              <div key={i} data-msg-idx={i} className="scroll-mt-3 space-y-3">
                <ChatBubble
                  message={m}
                  actions={{ ...actions, preview: onPreview }}
                  isLast={i === lastIdx}
                  busy={sending}
                  lastInputs={lastInputs}
                  onRegenerate={
                    // 表单运行出来的结果没有「重新生成」（那是重跑模型对话），只有「重新运行」
                    m.role === 'assistant' && i === lastIdx && !sending && !failure && threadId &&
                    !m.run && !messages[i - 1]?.run && !m.choice
                      ? regenerate
                      : undefined
                  }
                />
                {m.choice && (
                  <SkillChoice
                    skillIds={m.choice.skill_ids}
                    disabled={sending || i !== lastIdx}
                    onPick={(t) => pickChoice(t.id, m.choice!.prefill, m.recommendationId)}
                  />
                )}
              </div>
            ))}

            {progress && (progress.thread === (threadId ?? '') || !progress.thread) && (
              <ProgressConfirm
                key={progress.pid}
                pid={progress.pid}
                items={progress.items}
                onDone={(applied) => { setProgress(null); if (applied) onProgressApplied?.() }}
              />
            )}

            {form && skillsMap[form.skillId] && (
              <ChatFormCard
                key={form.skillId + JSON.stringify(form.prefill ?? {})}
                tool={skillsMap[form.skillId]}
                prefill={form.prefill}
                busy={sending}
                onSubmit={(f) => submitForm(form.skillId, f)}
                onCancel={() => setForm(null)}
              />
            )}

            {toolProgress && sending && (
              <div className="glass inline-flex items-center gap-2.5 px-4 py-3 text-sm text-water-700">
                <span className="inline-block h-4 w-4 animate-[spin_1.2s_linear_infinite] rounded-full border-[3px] border-water-200 border-t-water-500" />
                {toolProgress}
              </div>
            )}
            {!toolProgress && sending && (
              <div className="glass inline-flex items-center gap-2.5 px-4 py-3 text-sm text-ink-500">
                <span className="inline-block h-4 w-4 animate-[spin_1.2s_linear_infinite] rounded-full border-[3px] border-water-200 border-t-water-500" />
                正在思考…
              </div>
            )}

            {failure && !sending && (
              <div className="flex flex-wrap items-center gap-3 rounded-xl bg-accent-coral/10 px-4 py-3 text-sm text-accent-coral">
                <span className="min-w-0 flex-1">{failure.error}</span>
                <button
                  onClick={() => send(failure.text, failure.atts)}
                  className="shrink-0 rounded-lg bg-white/80 px-3 py-1 text-xs font-semibold text-accent-coral transition-colors hover:bg-white"
                >
                  重试
                </button>
              </div>
            )}
          </div>
        </div>

        {showJump && !bodyOverride && (
          <button
            onClick={jumpToBottom}
            className="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full border border-water-200 bg-white/95 px-3.5 py-1.5 text-xs font-medium text-water-700 shadow-md transition-colors hover:bg-white"
          >
            ↓ 回到底部
          </button>
        )}
      </div>

      {bodyOverride && <div className="min-h-0 flex-1 overflow-y-auto bg-white/30 px-4 py-4">{bodyOverride}</div>}

      {/* 底部输入框 */}
      <div className={compact ? 'px-3 pb-3 pt-2' : 'px-4 pb-4 pt-2'}>
        {composerActions && <div className={`${width} mb-1.5 flex flex-wrap gap-1.5 px-1`}>{composerActions}</div>}
        <div
          className={`glass-deep ${width} p-2 transition-all ${dragOver ? 'ring-2 ring-water-400' : ''}`}
          style={{ boxShadow: 'var(--shadow-water-glow)' }}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => { e.preventDefault(); setDragOver(false); addFiles(Array.from(e.dataTransfer.files ?? [])) }}
        >
          {atts.length > 0 && (
            <div className="flex flex-wrap gap-2 px-2 pb-1 pt-1">
              {atts.map((a) => (
                <div
                  key={a.key}
                  className={`flex max-w-[16rem] items-center gap-2 rounded-xl border px-2.5 py-1.5 text-xs ${
                    a.error ? 'border-accent-coral/40 bg-accent-coral/10' : 'border-water-200 bg-white/80'
                  }`}
                >
                  <span aria-hidden>{a.error ? '⚠️' : a.id ? '📄' : '⏳'}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium text-ink-800">{a.name}</span>
                    <span className={`block truncate ${a.error ? 'text-accent-coral' : 'text-ink-400'}`}>
                      {a.error ?? (a.id ? '已读取' : `上传中 ${a.progress}%`)}
                    </span>
                  </span>
                  <button onClick={() => removeAtt(a)} aria-label="移除" className="shrink-0 text-base leading-none text-ink-300 hover:text-accent-coral">×</button>
                </div>
              ))}
            </div>
          )}
          <input
            ref={fileRef}
            type="file"
            multiple
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            className="hidden"
            onChange={(e) => { addFiles(Array.from(e.target.files ?? [])); e.target.value = '' }}
          />
          <div className="flex items-end gap-2">
            <button
              onClick={() => (user ? fileRef.current?.click() : openAuth())}
              disabled={sending || atts.length >= MAX_ATTACH}
              title="上传 PDF / Word（10MB 以内）"
              aria-label="添加附件"
              className="mb-1 ml-1 grid h-10 w-10 shrink-0 place-items-center rounded-full text-lg text-ink-400 transition-colors hover:bg-water-100 hover:text-water-700 disabled:opacity-40"
            >
              📎
            </button>
            <textarea
              ref={taRef}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              maxLength={20000}
              data-workspace-composer
              placeholder={empty ? placeholder : '继续说…'}
              className="max-h-[200px] min-h-[44px] flex-1 resize-none bg-transparent px-4 py-2.5 text-[15px] leading-relaxed text-ink-900 outline-none placeholder:text-ink-300"
            />
            {sending ? (
              <button onClick={stop} className={`btn-water mb-1 mr-1 flex shrink-0 items-center gap-2 ${compact ? 'px-4 py-2.5' : 'px-6 py-3'}`}>
                <span className="inline-block h-3 w-3 rounded-sm bg-white" />
                停止
              </button>
            ) : (
              <button
                onClick={submit}
                disabled={(!q.trim() && !readyIds.length) || loading || uploading}
                className={`btn-water mb-1 mr-1 shrink-0 ${compact ? 'px-4 py-2.5' : 'px-6 py-3'}`}
              >
                发送
              </button>
            )}
          </div>
        </div>
        <div className={`${width} mt-1.5 flex flex-wrap items-center justify-center gap-2 px-2 text-[11px] text-ink-300`}>
          <span>上传的文件仅用于本次对话中的分析，保存 7 天后自动删除，你也可以随时移除。</span>
        </div>
      </div>

      <SaveToWorkspace art={saveArt} onClose={() => setSaveArt(null)} />
    </div>
  )
}
