/** @type {import('../api').PanelRender} */
function render({ document: d, locale }) {
  const names = {
    'zh-CN': ['宽高比', '总像素', '历史版本'],
    ja: ['縦横比', '画素数', '履歴'],
    ko: ['가로세로 비율', '픽셀 수', '기록']
  }[locale] || ['Aspect ratio', 'Pixels', 'History']
  const gcd = (a, b) => b ? gcd(b, a % b) : a
  const unit = gcd(d.width, d.height)
  return { rows: [
    { label: names[0], value: d.width / unit + ' ∶ ' + d.height / unit },
    { label: names[1], value: (d.width * d.height).toLocaleString(locale) },
    { label: names[2], value: d.version + ' / ' + d.versions }
  ] }
}
