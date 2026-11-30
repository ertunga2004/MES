const form = document.querySelector('#workspace-entry');
const feedback = document.querySelector('#workspace-error');

form.addEventListener('submit', async event => {
  event.preventDefault();
  const button = form.querySelector('button');
  button.disabled = true;
  feedback.textContent = '';
  try {
    const response = await fetch('/api/workspace/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Giriş bilgilerini kontrol edin.');
    const designer = new URLSearchParams(location.search).get('alan') === 'designer';
    location.replace(designer ? '/atolye-onizleme' : result.path);
  } catch (error) {
    feedback.textContent = error.message;
    button.disabled = false;
  }
});
