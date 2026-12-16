(() => {
  const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  const panel = document.getElementById('installPanel');
  const action = document.getElementById('installApp');
  let promptEvent;

  if (window.isSecureContext && 'serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(error => console.warn('Task VI offline setup failed', error));
  }
  if (installed) {
    panel.hidden = true;
    return;
  }
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const help = document.getElementById('installHelp');
  if (!window.isSecureContext) {
    help.textContent = 'Open the trusted HTTPS link printed by run.py --https to install Task VI.';
    return;
  }
  help.textContent = ios
    ? 'In Safari, tap Share → Add to Home Screen. Enable Open as Web App if shown, then tap Add.'
    : 'Open the browser menu and choose Install app or Add to Home screen.';
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    promptEvent = event;
    action.hidden = false;
    help.hidden = true;
    panel.open = true;
  });
  action.onclick = async () => {
    if (!promptEvent) return;
    const event = promptEvent;
    promptEvent = null;
    action.hidden = true;
    help.hidden = false;
    await event.prompt();
  };
  window.addEventListener('appinstalled', () => { panel.hidden = true; });
})();
