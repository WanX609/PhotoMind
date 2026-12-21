const el = id => document.getElementById(id)
const ramp = (t,a,b) => Math.min(1,Math.max(0,(t-a)/(b-a)))
const ease = (t,a,b) => {
  let x = ramp(t,a,b)
  return x*x*x*(10+x*(-15+6*x))
}
const out = (t,a,b) => 1-(1-ramp(t,a,b))**4
function sendIcon(id) {
  el(id).innerHTML = '<svg viewBox="0 0 24 24"><path d="M12 21V3M4 11L12 3L20 11"/></svg>'
}
const imagesReady = () => Promise.all([...document.images].map(img => img.decode()))
