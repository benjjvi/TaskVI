(async () => {
  const panel = document.getElementById('pushPanel');
  const toggle = document.getElementById('pushToggle');
  const test = document.getElementById('pushTest');
  const message = document.getElementById('pushMessage');
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  if (!window.isSecureContext) {
    message.textContent = 'Open the HTTPS version of Task VI to enable notifications.';
    return;
  }
  if (ios && !navigator.standalone && !matchMedia('(display-mode: standalone)').matches) {
    message.textContent = 'Add Task VI to your Home Screen in Safari, then open it from its icon.';
    return;
  }
  if (!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window)) {
    message.textContent = 'This browser does not support push notifications. Use the installed app on iOS 16.4+ or Chrome on Android.';
    return;
  }

  const key = Uint8Array.from(atob(panel.dataset.key.replace(/-/g, '+').replace(/_/g, '/') + '='),
    char => char.charCodeAt(0));
  let enabled = false;
  let subscription;
  let manager;

  async function request(action) {
    const body = new URLSearchParams({
      csrf: panel.dataset.csrf, subscription: JSON.stringify(subscription)
    });
    const response = await fetch('/push/' + action, {method:'POST', body});
    if (!response.ok || response.redirected) throw new Error('Push settings unavailable');
    return response.json();
  }

  function display(active) {
    enabled = active;
    test.hidden = !enabled;
    toggle.hidden = false;
    toggle.textContent = enabled ? 'Turn off notifications' : 'Enable notifications';
    message.textContent = enabled ? 'Notifications are on for this device.' :
      'Get task alerts, review requests, confirmed scores and occasional reminders on this device.';
    if (Notification.permission === 'denied') {
      message.textContent = 'Allow notifications for Task VI in your device or browser settings, then reopen the app.';
    }
  }

  async function update(action) {
    toggle.disabled = test.disabled = true;
    try {
      await action();
    } catch {
      message.textContent = 'Could not update notifications. Check your connection and permissions, then try again.';
    } finally {
      toggle.disabled = test.disabled = false;
    }
  }

  toggle.onclick = () => update(async () => {
    if (enabled) {
      await request('unsubscribe');
      display(false);
      await subscription.unsubscribe();
      subscription = null;
      return;
    }
    // iOS requires the permission request to run directly from a user gesture.
    const permission = await Notification.requestPermission();
    if (permission !== 'granted') {
      display(false);
      return;
    }
    const previous = subscription?.options.applicationServerKey;
    if (previous && !key.every((byte,i) => new Uint8Array(previous)[i] === byte)) {
      await subscription.unsubscribe();
      subscription = null;
    }
    subscription = subscription || await manager.subscribe({userVisibleOnly:true, applicationServerKey:key});
    display((await request('subscribe')).enabled);
  });

  test.onclick = () => update(async () => {
    const result = await request('test');
    display(result.enabled);
    message.textContent = result.sent ? 'Test accepted by the push service. Check your notifications.' :
      result.enabled ? 'Test failed. Check the server’s access to the push service.' :
      'This subscription expired. Enable notifications again.';
  });

  await update(async () => {
    const registration = await navigator.serviceWorker.register('/sw.js');
    await navigator.serviceWorker.ready;
    manager = registration.pushManager;
    subscription = await manager.getSubscription();
    const active = subscription && (await request('status')).enabled;
    if (active && Notification.permission !== 'granted') await request('unsubscribe');
    display(Boolean(active && Notification.permission === 'granted'));
  });
})();
