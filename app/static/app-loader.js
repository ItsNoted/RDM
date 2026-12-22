/* Keep the shared legacy controls in the classic script's global scope. */
(() => {
 if (document.documentElement.dataset.comics === 'true') return;
 const script = document.createElement('script');
 script.src = '/static/app.js?v=live-magazine-download-progress-1';
 script.addEventListener('error', () => {
  const content = document.querySelector('#content');
  if (content) content.textContent = 'RDM did not finish loading. Refresh to try again.';
 });
 document.body.append(script);
})();
