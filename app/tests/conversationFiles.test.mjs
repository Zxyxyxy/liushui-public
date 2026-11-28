import test from 'node:test'
import assert from 'node:assert/strict'
import { conversationFiles, emptyFilePanel, syncFilePanel } from '../src/lib/conversationFiles.ts'

const artifact = (id, output = '## 合成结果\n\n正文') => ({ skill_id: 'resume-fix', name: '简历修改', credits: 0, output, output_id: id })
const messages = (...artifacts) => [{ role: 'assistant', content: '', artifacts }]

test('ordinary replies, uploads and blank results do not become files', () => {
  assert.deepEqual(conversationFiles([
    { role: 'assistant', content: '普通回复', artifacts: [artifact('empty', '  ')] },
    { role: 'user', content: '', attachments: [{ id: 'upload', name: '原件.pdf' }], artifacts: [artifact('ignored')] },
  ]), [])
})
test('replayed results deduplicate by saved ID and retain chronological numbering', () => {
  const files = conversationFiles(messages(artifact('one'), artifact('two'), artifact('one', '更新后的内容')))
  assert.deepEqual(files.map(({ key, ordinal, output }) => [key, ordinal, output]), [['one', 1, '更新后的内容'], ['two', 2, '## 合成结果\n\n正文']])
})
test('unsaved results in different messages remain separate', () => {
  const files = conversationFiles([...messages(artifact(undefined)), ...messages(artifact(undefined))])
  assert.equal(files.length, 2)
  assert.notEqual(files[0].key, files[1].key)
})
test('loading history selects the latest file without opening the panel', () => {
  const state = syncFilePanel(emptyFilePanel(), conversationFiles(messages(artifact('old'))), true)
  assert.equal(state.selected, 'old')
  assert.equal(state.open, false)
})
test('a newly generated desktop result opens and selects the new file', () => {
  const initial = syncFilePanel(emptyFilePanel(), [], true)
  const state = syncFilePanel(initial, conversationFiles(messages(artifact('new'))), true)
  assert.equal(state.open, true)
  assert.equal(state.selected, 'new')
})
test('closing stays closed on ordinary replies and on same-file updates', () => {
  let state = syncFilePanel(emptyFilePanel(), conversationFiles(messages(artifact('old'))), true)
  state = syncFilePanel({ ...state, open: false }, conversationFiles(messages(artifact('old', '更新正文'))), true)
  assert.equal(state.open, false)
  assert.equal(state.selected, 'old')
})
test('mobile new results do not hide the conversation automatically', () => {
  const initial = syncFilePanel(emptyFilePanel(), [], false)
  const state = syncFilePanel(initial, conversationFiles(messages(artifact('new'))), false)
  assert.equal(state.open, false)
  assert.equal(state.selected, 'new')
})
test('choosing an older file survives ordinary replies; a new result follows automatically', () => {
  const files = conversationFiles(messages(artifact('one'), artifact('two')))
  const state = { ...syncFilePanel(emptyFilePanel(), files, true), selected: 'one', open: true }
  assert.equal(syncFilePanel(state, files, true).selected, 'one')
  assert.equal(syncFilePanel(state, conversationFiles(messages(artifact('one'), artifact('two'), artifact('three'))), true).selected, 'three')
})
test('removing all results closes the panel and removes the selection', () => {
  const state = { ...syncFilePanel(emptyFilePanel(), conversationFiles(messages(artifact('one'))), true), open: true }
  const next = syncFilePanel(state, [], true)
  assert.equal(next.open, false)
  assert.equal(next.selected, '')
})
