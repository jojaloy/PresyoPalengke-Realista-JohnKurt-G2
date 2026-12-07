(function () {
  var toggle = document.querySelector('[data-nav-toggle]');
  var menu = document.querySelector('[data-nav-menu]');
  if (toggle && menu) {
    toggle.addEventListener('click', function () {
      var expanded = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', expanded ? 'false' : 'true');
      menu.classList.toggle('is-open');
    });
  }

  document.querySelectorAll('[data-dismiss-msg]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var box = btn.closest('.msg');
      if (box) box.remove();
    });
  });

  document.querySelectorAll('input[type="password"]').forEach(function (input) {
    if (!input.parentElement || input.parentElement.classList.contains('input-wrap')) return;
    var wrap = document.createElement('div');
    wrap.className = 'input-wrap has-toggle';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);

    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'pw-toggle';
    btn.textContent = 'Show';
    btn.setAttribute('aria-label', 'Show password');
    btn.addEventListener('click', function () {
      var isHidden = input.type === 'password';
      input.type = isHidden ? 'text' : 'password';
      btn.textContent = isHidden ? 'Hide' : 'Show';
      btn.setAttribute('aria-label', isHidden ? 'Hide password' : 'Show password');
    });
    wrap.appendChild(btn);
  });
})();
