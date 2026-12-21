/** @type {import('../api').EditorRender} */
function render({ document: { width, height, ppi } }) {
  if (!(ppi > 0)) return { text: '' }
  const cm = px => (px * 2.54 / ppi).toFixed(1)
  return { text: cm(width) + ' × ' + cm(height) + ' cm' }
}
