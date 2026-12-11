async (action) => {
  const invoke = (command, args) => window.__TAURI_INTERNALS__.invoke(command, args)
  const normalize = (text) => text?.trim().replace(/\s+/g, ' ')
  const buttons = [...document.querySelectorAll('button')]
    .filter((element) => element.getClientRects().length > 0)
  const label = (element) => {
    const visibleLabel = element.querySelector('.nav-name,.settings-label')
    return element.getAttribute('aria-label') || normalize((visibleLabel ?? element).innerText)
  }
  const click = (pattern) => {
    const target = buttons.find((element) => pattern.test(label(element)))
    if (!target || target.disabled) throw new Error('No enabled button for ' + pattern)
    target.click()
  }
  try {
    if (action === 'settings') click(/^Settings$/)
    if (action === 'general') click(/^General$/)
    if (action === 'logs') click(/^Logs$/)
    if (action === 'check') {
      const check = buttons.find((element) => label(element) === 'Check for updates')
      if (!check) throw new Error('Check for updates button is missing')
      check.click()
      if (check.disabled) await invoke('check_for_update')
    }
    if (action === 'install') click(/^(Install update|Update and restart…?|Try again)$/i)
    const update = await invoke('get_update_state')
    const { entries } = await invoke('get_logs')
    const runtime = await invoke('get_runtime_state')
    await invoke('s6_observe', { observation: {
      action, update, runtime,
      general: normalize(document.querySelector('.update-status')?.innerText),
      checkDisabled: buttons.find(e => label(e) === 'Check for updates')?.disabled,
      logs: entries?.filter((entry) => entry.scope === 'updater' ||
        /cache|Collected /.test(entry.message)),
      buttons: buttons.map(label),
      viewErrors: [...document.querySelectorAll('[role=alert]')].map(e => normalize(e.innerText)),
      text: normalize(document.body.innerText).slice(0, 10000)
    } })
  } catch (error) {
    await invoke('s6_observe', { observation: { action, error: String(error), buttons: buttons.map(label) } })
  }
}
