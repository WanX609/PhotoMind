// Each call sees a read-only snapshot of the foreground watch tab.
// A rendered action is a suggestion. Only a user gesture can invoke it.
function render(state) {
  const { live, frame, behind, more, paused } = state
  const showStop = live.connected && live.writable && live.saved && !live.stopped
  const ready = live.saved && (!live.connected || live.stopped) &&
    !paused && !behind && frame.current && frame.saved && !live.failed
  const recover = live.saved && !live.connected && !ready && !paused &&
    (!behind || !more || live.failed || !frame.visible)
  const actions = []
  if (live.saved && !recover) {
    actions.push({ command: 'project.copy', label: '从上次保存创建独立副本', icon: 'copy', compact: true })
  }
  if (showStop) {
    actions.push({ command: 'live.stop', label: live.stopping ? '正在停止…' : '停止绘画',
      title: '请求当前 Agent 交回最近的保存版', disabled: live.stopping, icon: 'stop' })
  }
  if (ready) {
    actions.push({ command: 'project.open', label: '接手编辑', primary: true, replace: true })
  } else if (recover) {
    actions.push({ command: 'project.copy', label: '恢复保存版', primary: true })
  }

  const layers = frame.layers || []
  const rows = layers.length ? layers : frame.layer ?
    [{name: frame.layer, active: true, visible: true}] : []
  return {
    layout: 'editor',
    transport: false,
    badge: ready ? '' : '已锁定',
    hint: behind ? '正在同步笔触，追上保存进度后可以接手' :
      live.connected ? 'Agent 仍在绘画。可以缩放、平移或从最近保存的版本创建副本' :
      recover ? '连接已中断，可以从最近保存的版本恢复副本' : '等待同步保存版',
    actions,
    panel: {
      title: '图层',
      rows: rows.map(layer => ({
        text: layer.name, selected: !!layer.active, muted: !layer.visible,
        depth: layer.depth || 0, icon: layer.visible ? 'eye' : 'off',
        group: !!layer.group, lock: !!layer.locked,
        detail: layer.count == null ? '' : layer.count.toLocaleString()
      })),
      footer: !layers.length ? '当前图层' : layers.length === 256 ? '前 256 个图层' : layers.length + ' 个图层'
    }
  }
}
