try {
  if (localStorage.getItem("autosuite_theme") === "dark") {
    document.documentElement.dataset.theme = "dark";
  }
} catch (_) {}
