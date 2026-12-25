// Run with de-DE as the host language, independently of state.locale.
function render() {
  function expect(actual, expected) {
    if (actual !== expected) throw Error(JSON.stringify({ actual, expected }))
  }
  function rejects(type, call) {
    try { call() } catch (error) {
      if (error instanceof type) return
      throw error
    }
    throw Error('Expected ' + type.name)
  }

  expect((12345).toLocaleString(), '12.345')
  expect((-12345.6785).toLocaleString(undefined), '-12.345,679')
  for (const locale of ['zh-CN', 'en', 'ja', 'ko']) {
    expect((16000000).toLocaleString(locale), '16,000,000')
    expect((1234.5625).toLocaleString(locale), '1,234.563')
    expect((-0).toLocaleString(locale), '-0')
  }
  expect((12345678).toLocaleString('en-IN'), '1,23,45,678')
  expect((12345.6).toLocaleString('fr-FR'), '12\u202f345,6')
  expect((1234).toLocaleString('es-ES'), '1234')
  expect((12345).toLocaleString('zz-ZZ'), '12.345')
  const boxed = new Number(12345)
  boxed.valueOf = () => { throw Error('Unexpected coercion') }
  expect(boxed.toLocaleString('en', undefined), '12,345')
  expect((12345).toLocaleString(), '12.345')
  expect((Infinity).toLocaleString('en'), '\u221e')
  expect((NaN).toLocaleString('en'), 'NaN')

  for (const tag of ['', 'en_US', 'en\0-US', 'en-', 'en-u-nu-arab', 'en'.repeat(1024)])
    rejects(RangeError, () => (1).toLocaleString(tag))
  rejects(TypeError, () => (1).toLocaleString(['en']))
  rejects(TypeError, () => (1).toLocaleString('en', { style: 'percent' }))
  rejects(TypeError, () => Number.prototype.toLocaleString.call({ valueOf: () => 1 }))
  return { text: 'ok' }
}
