// Initialize the theme from non-sensitive local preferences.
(() => {
  try {
    const prefs = JSON.parse(localStorage.getItem('observador:prefs') || '{}');
    let theme = prefs.theme || 'system';
    if (theme === 'system') {
      theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }
    document.documentElement.dataset.theme = theme;
  } catch {
    // Keep the HTML safe default if local preferences cannot be read.
  }
})();
