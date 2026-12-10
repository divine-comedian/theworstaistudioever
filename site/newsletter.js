(() => {
  const origin = document.currentScript.dataset.origin;
  const dismissed = 'studio.weekly.dismissed';
  const subscribed = 'studio.weekly.subscribed';
  try {
    if (window.sessionStorage.getItem(dismissed) || window.localStorage.getItem(subscribed)) return;
  } catch { /* Private browsing can disable storage. */ }

  const gallery = location.pathname === '/' || location.pathname === '/index.html';
  const rail = gallery && document.querySelector('.dots');
  const listeners = new AbortController();
  const observer = new MutationObserver(checkProgress);

  function checkProgress() {
    if (rail) {
      const dots = Array.from(rail.querySelectorAll('button'));
      const index = dots.findIndex(dot => dot.matches('.active, [aria-current="true"]'));
      if (dots.length < 2 || index < (dots.length - 1) / 2) return;
    } else {
      const distance = document.documentElement.scrollHeight - window.innerHeight;
      if (distance <= 0 || window.scrollY < distance / 2) return;
    }
    observer.disconnect();
    listeners.abort();
    showSignup();
  }

  if (rail) observer.observe(rail, {subtree: true, attributes: true, attributeFilter: ['aria-current', 'class']});
  else window.addEventListener('scroll', checkProgress, {passive: true, signal: listeners.signal});
  checkProgress();

  function showSignup() {
    const host = document.createElement('studio-weekly');
    const root = host.attachShadow({mode: 'open'});
    root.innerHTML = `
      <style>
        :host { all: initial; position: fixed; z-index: 2147483646;
          right: max(16px, env(safe-area-inset-right)); bottom: calc(var(--weekly-bottom, 16px) + env(safe-area-inset-bottom));
          width: min(344px, calc(100vw - 32px)); color-scheme: light; }
        * { box-sizing: border-box; }
        section { position: relative; background: #fffcf6; color: #201d19; padding: 22px;
          border: 1px solid #312a25; border-top: 3px solid #e74a32; border-radius: 6px;
          box-shadow: 0 8px 32px #211b1729; font: 15px/1.45 Arial, sans-serif;
          max-height: 75dvh; overflow: auto; animation: appear 300ms cubic-bezier(.2,.7,.2,1) both; }
        @keyframes appear { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: translateY(0); } }
        @media (prefers-reduced-motion: reduce) { section { animation: none; } }
        h2 { margin: 0 28px 7px 0; font: italic 29px/1.1 Georgia, serif; }
        p { margin: 0 0 14px; }
        .close { position: absolute; top: 6px; right: 6px; width: 36px; height: 36px; border: 0;
          background: transparent; color: #51483e; font: 24px/1 Arial; cursor: pointer; }
        form { display: flex; gap: 6px; flex-wrap: wrap; }
        input, .submit { min-height: 42px; border: 1px solid #827b70; border-radius: 3px; }
        input { width: 0; flex: 1 1 135px; padding: 8px; background: white; color: #201d19; font: 16px Arial; }
        .submit { padding: 8px 13px; background: #231f1c; border-color: #231f1c; color: #fff; cursor: pointer; font: 600 14px Arial; }
        .restart { border: 0; background: transparent; text-decoration: underline; cursor: pointer; padding: 8px 0; color: #51483e; }
        .submit:disabled { opacity: .65; }
        :focus-visible { outline: 3px solid #115bad; outline-offset: 2px; }
        [hidden] { display: none; }
        [role=status]:not(:empty) { margin: 10px 0 0; font-size: 14px; }
      </style>
      <section role="dialog" aria-labelledby="weekly-title" aria-describedby="weekly-copy">
        <button type="button" class="close" aria-label="Close weekly signup">×</button>
        <h2 id="weekly-title">The weekly builds</h2>
        <p id="weekly-copy">Every Monday, get last week’s builds from The Worst AI Studio Ever in one email.</p>
        <form>
          <input name="email" type="email" autocomplete="email" aria-label="Email address" placeholder="Email address" maxlength="254" required>
          <input name="code" type="text" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{8}" maxlength="8" aria-label="Confirmation code" placeholder="8-digit code" disabled hidden>
          <button class="submit">Subscribe</button>
        </form>
        <button type="button" class="restart" hidden>Use another email or request a new code</button>
        <p role="status" aria-live="polite"></p>
      </section>`;
    if (gallery) host.style.setProperty('--weekly-bottom', '66px');
    document.body.append(host);

    const form = root.querySelector('form');
    const {email, code} = form.elements;
    const submit = root.querySelector('.submit');
    const close = root.querySelector('.close');
    const restart = root.querySelector('.restart');
    const copy = root.querySelector('#weekly-copy');
    const intro = copy.textContent;
    const status = root.querySelector('[role=status]');
    const previousFocus = document.activeElement;
    function dismiss() {
      const restoreFocus = document.activeElement === host;
      try { sessionStorage.setItem(dismissed, '1'); } catch {}
      document.removeEventListener('keydown', escape);
      host.remove();
      if (restoreFocus && previousFocus?.isConnected) previousFocus.focus({preventScroll: true});
    }
    function escape(event) {
      if (event.key === 'Escape') dismiss();
    }
    close.onclick = dismiss;
    document.addEventListener('keydown', escape);
    root.addEventListener('keydown', event => {
      if (event.key !== 'Escape') event.stopPropagation();
    });
    restart.onclick = () => {
      if (submit.disabled) return;
      restart.hidden = true;
      email.disabled = email.hidden = false;
      code.disabled = code.hidden = true;
      code.value = '';
      copy.textContent = intro;
      status.textContent = '';
      submit.textContent = 'Subscribe';
      email.focus();
    };
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      email.readOnly = code.readOnly = true;
      const confirming = !code.disabled;
      status.textContent = confirming ? 'Checking your code…' : 'Sending your code…';
      try {
        const response = await fetch(origin + (confirming ? '/confirm' : '/subscribe'), {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({email: email.value.trim(), ...(confirming && {code: code.value})}),
          signal: AbortSignal.timeout(15000)
        });
        if (response.status === 429) {
          status.textContent = 'Too many attempts. Try again in a minute.';
        } else if (confirming && response.status === 422) {
          status.textContent = 'Check the code and try again, or request a new one.';
        } else if (!response.ok) {
          throw new Error('Signup unavailable');
        } else if (!confirming) {
          email.disabled = email.hidden = true;
          code.disabled = code.hidden = false;
          code.required = true;
          submit.textContent = 'Confirm';
          copy.textContent = 'Enter the code we emailed to ' + email.value.trim() + '.';
          status.textContent = '';
          code.focus();
          restart.hidden = false;
        } else {
          const {subscribed: active} = await response.json();
          if (active) {
            try { localStorage.setItem(subscribed, '1'); } catch {}
          }
          restart.hidden = true;
          form.hidden = true;
          copy.textContent = '';
          status.textContent = active ? 'You’re on the list. Look for the next roundup on Monday.'
            : 'This address is unsubscribed. You can manage your preferences from a previous studio email.';
          close.focus();
        }
      } catch {
        status.textContent = 'We couldn’t reach the mailing list. Please try again.';
      } finally {
        submit.disabled = false;
        email.readOnly = code.readOnly = false;
      }
    });
  }
})();
