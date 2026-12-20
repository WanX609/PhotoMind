let start
/** @type {import('../api').Render} */
function render({ frame }) {
  if (!frame.visible) return { text: '等待落笔' }
  if (start === undefined || start > frame.count) start = frame.count
  return { text: '新增 ' + (frame.count - start).toLocaleString() + ' 笔' }
}
